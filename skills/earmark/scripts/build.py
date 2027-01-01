"""Making: the finished sound from a voice, its music and its effects, and the times of the shots that go with them. Loaded by earmark.py, which hands itself
over as E. Nothing here knows more than a review does: the voice is where the review heard it, the beat is where the review found it."""
import os

import numpy as np

UNDER, UP = 17.0, 8.0                                 # dB that the voice stands over the music while somebody speaks, and that the music comes up where nobody does
LEAD, DOWN, HOLD, RISE = .05, .35, .25, .7            # the music is down this long before a word and takes this long to get there. After the last word it waits, then takes this long to come back
PAUSE = 1.8                                           # a pause has to be this long before the music comes up in it. In shorter ones it would pump
SPARE = 2.0                                           # a sentence may stand this much closer to the music than asked before the music dips for it alone
TAIL = dict(short=1.5, video=3, podcast=5, tv=3)      # seconds of music after the last word, where nothing else says how long the piece is
N, HOP = 2048, 1024                                   # the levels are read as Bed.levels() in repair.py reads them, so that the check afterwards measures what was set
LONGEST = dict(short=3.5, video=6, tv=6)              # a shot longer than this is split, seconds
SHORTEST = .6                                         # and one shorter than this goes into its neighbour


def heard(blocks, sr):
    """Power between 120 and 9000 Hz, frame by frame, all channels together: where a voice and its music get in each other's way. Frame i begins at sample i * HOP."""
    fq, w, rest, out = np.fft.rfftfreq(N, 1 / sr), np.hanning(N).astype(np.float32), None, []
    ear = (fq > 120) & (fq < 9000)
    for x in blocks:
        x = x if rest is None else np.concatenate([rest, x])
        k = (len(x) - N) // HOP + 1 if len(x) >= N else 0
        if k > 0:
            F = np.lib.stride_tricks.sliding_window_view(x, N, axis=0)[::HOP][:k]                  # frame, channel, sample
            out.append((np.abs(np.fft.rfft(F * w, axis=2))[:, :, ear] ** 2).sum((1, 2)))
        rest = x[k * HOP:]
    return np.concatenate(out) if out else np.zeros(0)


class Tape:
    """The music as it plays in the mix: from its second `start`, and from the top again when it is to loop. Only one round of it is held, however long the mix."""

    def __init__(self, E, music, sr, ch, need, start=0.0, loop=False):
        m, long = E.part("listen"), E.probe(music)["dur"]
        if start >= long:
            raise E.Stop("the music is %.1f s long, it cannot start at %.1f" % (long, start))
        x = m.decode(music, sr, ch, None, min(long, 3600) if loop else min(long, need + start + 1))
        loud = np.flatnonzero(np.abs(x).max(1) > 1e-3)
        if not len(loud):
            raise E.Stop("no music in " + os.path.basename(music))
        self.x, self.first, self.sr = x[:loud[-1] + int(.05 * sr)], int(round(start * sr)), sr           # the silence some programs leave at the end is no music
        self.times, self.step, self.melt, most = 1, len(self.x), 0, int(round(need * sr))
        if loop and len(self.x) - self.first < most:
            seam = E.review(music, {"for": "loop"}).get("seam") or {}
            whole = seam.get("whole_s") if seam.get("bars") else None                           # the length of its whole bars: then the beat goes on without a stumble
            self.melt = 0 if whole else min(int(.3 * sr), len(self.x) // 4)
            self.step = min(int(round(whole * sr)), len(self.x)) if whole else len(self.x) - self.melt
            self.times = int(np.ceil((most + self.first - len(self.x)) / self.step)) + 1
        self.ramp = np.sqrt(np.linspace(0, 1, max(1, self.melt), dtype=np.float32))[:, None]
        self.n = min(most, self.step * (self.times - 1) + len(self.x) - self.first)
        self.more = self.step * (self.times - 1) + len(self.x) - self.first > most + sr // 4    # it would go on after the mix is over

    def __len__(self):
        return self.n

    def cut(self, lo, hi):
        """Samples lo to hi of it."""
        lo, hi, L = max(0, lo), min(hi, self.n), len(self.x)
        y = np.zeros((max(0, hi - lo), self.x.shape[1]), np.float32)
        a, b = lo + self.first, hi + self.first
        for i in range(max(0, -((L - a) // self.step)), min(self.times - 1, (b - 1) // self.step) + 1 if hi > lo else 0):      # every round that sounds in there
            u, v = max(a, i * self.step), min(b, i * self.step + L)
            if v <= u:
                continue
            one, k = self.x[u - i * self.step:v - i * self.step], u - i * self.step
            if self.melt and (i and k < self.melt or i < self.times - 1 and k + len(one) > L - self.melt):                # without a beat to go by, the end melts into the next start
                g, t = np.ones((len(one), 1), np.float32), k + np.arange(len(one))
                if i:
                    g[t < self.melt] = self.ramp[t[t < self.melt]]
                if i < self.times - 1:
                    g[t >= L - self.melt] = self.ramp[::-1][t[t >= L - self.melt] - (L - self.melt)]
                one = one * g
            y[u - a:v - a] += one
        return y

    def blocks(self, n=1 << 18):
        return (self.cut(i, i + n) for i in range(0, self.n, n))


def pieces(x, n=1 << 18):
    return (x[i:i + n] for i in range(0, len(x), n))


def curve_of(talk, gains, up, total, stop, fade, at=0.0, soft=False):
    """The gain of the music as one line of (second, dB): down before a word, up again where nobody speaks for long enough, and out at the end.
    talk are the sentences, gains the dB under each, up the dB where nobody speaks."""
    t, g, i = [], [], 0
    while i < len(talk):
        j = i
        while j + 1 < len(talk) and talk[j + 1][0] - talk[j][1] < PAUSE:                           # the sentences that belong together: no room to come up between them
            j += 1
        a, first = talk[i][0] - LEAD, not t
        if first and a - DOWN < .5:                   # no room before the first word: it starts down
            t, g = [0.0], [gains[i]]
        else:
            t, g = t + [a - DOWN, a], g + [up, gains[i]]
        for k in range(i, j + 1):
            t, g = t + [talk[k][0] - LEAD, talk[k][1] + HOLD], g + [gains[k], gains[k]]
        if total - (talk[j][1] + HOLD) > RISE + .3:    # and up again, when something is left of the piece
            t, g = t + [talk[j][1] + HOLD + RISE], g + [up]
        i = j + 1
    if not t:
        t, g = [0.0], [up]
    t = list(np.maximum.accumulate(np.array(t)))
    if soft:                                          # it begins in the middle of the music: without a click
        t, g = [at, at + .03] + [max(q, at + .03) for q in t], [g[0] - 50, g[0]] + g
    if not fade and t[-1] > stop:                     # the music is over before the line is
        end = float(np.interp(stop, t, g))
        keep = [k for k, q in enumerate(t) if q < stop]
        t, g = [t[k] for k in keep] + [stop], [g[k] for k in keep] + [end]
    if fade:                                          # slowly at first, then faster: a fade as a hand does it
        last = float(np.interp(stop - fade, t, g))
        keep = [k for k, q in enumerate(t) if q < stop - fade]
        t, g = [t[k] for k in keep] + [stop - fade, stop - .35 * fade, stop], [g[k] for k in keep] + [last, last - 9, last - 50]
    line = [[round(float(a), 3), round(float(b), 1)] for a, b in zip(t, g)]
    return [q for k, q in enumerate(line) if not (0 < k < len(line) - 1 and line[k - 1][1] == q[1] == line[k + 1][1])]        # a point between two of its own height says nothing


def plan(E, voice, music=None, sfx=(), settings=None, under=None, up=None, start=0.0, at=0.0, loop=False):
    """Everything a mix takes, and nothing written: how long it is, the music as numbers, the line of its gain, the effects, and what was decided, in words
    an editing program can go by."""
    rp, needs, m = E.part("repair"), E.part("needs"), E.part("listen")
    m.FFMPEG, p, name = E.ffmpeg(), E.probe(voice), os.path.basename(voice)
    for f in [music] + [q[0] for q in sfx]:
        if f and not E.probe(f)["audio"]:
            raise E.Stop("no sound in " + os.path.basename(f))
    if not p["audio"] and not music:
        raise E.Stop("no sound in %s, and no music to lay under it" % name)
    own = settings if isinstance(settings, dict) and "_from" in settings else needs.settings(voice, settings)
    R = E.review(voice, {"for": "take"}) if p["audio"] else {}
    talk = [q for q in (R.get("voice") or {}).get("phrases") or []]
    if music and talk and R.get("music") and (R["voice"].get("under") or {}).get("kind") == "music":
        raise E.Stop("%s has music in it already. A mix wants the voice alone. For the music inside a finished file: earmark %s --repair --music %s" % (name, name, os.path.basename(music)))
    under, up = UNDER if under is None else float(under), UP if up is None else float(up)
    if not 6 <= under <= 40 or not 0 <= up <= under:
        raise E.Stop("--under wants 6 to 40 dB and --up 0 to as much as --under, not %g and %g" % (under, up))
    q, mq = rp.streams(E, voice) if p["audio"] else None, rp.streams(E, music) if music else None
    sr = q["sr"] if q and q["sr"] >= 44100 else mq["sr"] if mq and mq["sr"] >= 44100 else 48000 if p["video"] or music else q["sr"]
    ch = 1 if not p["video"] and (p.get("channels") or 1) == 1 and (not music or E.probe(music).get("channels") == 1) else 2
    last = talk[-1][1] if talk else 0.0
    kind = own.get("for") or needs.guess(dict(dur=max(p["dur"], last), voice=bool(talk) or None, music=bool(music), **({"picture": {}} if p["video"] else {})))
    total = p["dur"] if p["video"] or not music else max(p["dur"] if p["audio"] else 0.0, last + TAIL.get(kind, 2))
    done, bed, curve, rows, note = [], None, [], [], None
    voice_in = lambda: rp.Source(E, voice, sr, ch, [], None, [])

    def spoken():
        src = voice_in()
        try:
            while True:
                x = src.take(rp.BLOCK)
                if not len(x):
                    return
                yield x
        finally:
            src.close()
    V = heard(spoken(), sr) if talk else np.zeros(0)
    fr, said = lambda t: max(0, int(t * sr / HOP)), []
    for a, b in talk:                                 # how loud every sentence is, its quiet edges left out
        v = V[fr(a):fr(b) + 1]
        said.append(float(v[v > v.max() * .003].mean()) if len(v) and v.max() > 0 else 0.0)
    usual = float(np.median([q for q in said if q > 0])) if any(said) else 0.0
    if music:
        bed = Tape(E, music, sr, ch, total - at, start, loop)
        times, more = bed.times, bed.more
        stop = min(total, at + len(bed) / sr)
        if not p["video"] and stop < total:            # the music is over: then so is the piece, unless the voice goes on
            total = max(p["dur"] if p["audio"] else 0.0, stop)
        M = heard(bed.blocks(), sr)
        for (a, b), v in zip(talk, said):
            mm = M[fr(a - at) if a > at else 0:fr(b - at) + 1 if b > at else 0]
            if v > 0 and len(mm) >= 4 and mm.max() > 0 and min(b, stop) - max(a, at) > .7 * (b - a):
                n = max(1, round((b - a) / 2.5)) if b - a > 4 else 1                              # a long sentence in pieces: the music may swell in the middle of it
                rows.append([a, b, float(10 * np.log10(v / max(float(z.mean()) for z in np.array_split(mm, n))))])
        if rows:
            g0 = float(np.median([d for *_, d in rows])) - under
        elif usual and len(M) and M.max() > 0:        # the music never plays under a word: then it goes by the voice as a whole
            g0 = float(10 * np.log10(usual / M[M > M.max() * .003].mean())) - under
        else:
            g0 = 0.0
        apart = {(a, b): d - g0 for a, b, d in rows}
        dip = {k: under - v for k, v in apart.items() if v < under - SPARE}
        gains = [g0 - dip.get((a, b), 0.0) for a, b in talk]
        high = g0 + up if talk else g0
        fade = float(np.clip(total - (last + HOLD), .5, 3)) if more else 0.0                     # the music would go on: then it leaves by a fade
        curve = curve_of([q for q in talk if q[1] > at and q[0] < stop], [g for q, g in zip(talk, gains) if q[1] > at and q[0] < stop], high, total, stop, fade, at, start > 0)
        rows = [[a, b, round(d - g0 + dip.get((a, b), 0.0), 1)] for a, b, d in rows]              # how far every sentence stands over the music now
        done.append(dict(do="bed", track="music", db=round(g0, 1), under=under, lines=len(rows), most=max([d for *_, d in rows], default=under), **{"from": round(at, 2), "to": round(stop, 2)}))
        done += [dict(do="dip", track="music", db=-round(v, 1), **{"from": a, "to": b}) for (a, b), v in sorted(dip.items())]
        line = [[at, curve[0][1]]] + curve + ([[stop, curve[-1][1]]] if not fade else [])         # before its first point and after its last the line stays where it is
        ups = [[a, b] for (a, ga), (b, gb) in zip(line, line[1:]) if ga >= high - .05 and gb >= high - .05 and b - a > .2] if talk and up else []
        if ups:
            done.append(dict(do="lift", track="music", db=round(up, 1), where=[[round(a, 2), round(b, 2)] for a, b in ups]))
        if fade:
            done.append(dict(do="fade", track="music", **{"from": round(stop - fade, 2), "to": round(stop, 2)}))
        if times > 1:
            done.append(dict(do="loop", track="music", times=times))
        if stop < total - .5:
            note = "The music ends at %s, %.1f s before the end%s" % (needs.clock(stop), total - stop, "" if loop else ". --loop plays it again from the top")
    effects = []
    for f, t, db in sfx:
        x = m.decode(f, sr, ch, None, 120)
        if not len(x) or t >= total:
            raise E.Stop("%s: %s" % (os.path.basename(f), "no sound in it" if not len(x) else "it is set at %.1f s, after the end at %.1f" % (t, total)))
        if db is None:                                # as loud as a word: its loudest moment 3 dB under the voice
            P = heard(pieces(np.concatenate([x, np.zeros((max(0, 20 * HOP - len(x)), ch), np.float32)])), sr)
            top = float(np.convolve(P, np.ones(min(len(P), 18)) / min(len(P), 18), "valid").max())
            db = float(np.clip(10 * np.log10(usual / top) - 3, -40, 24)) if usual and top > 0 else 0.0
        effects.append((int(round(t * sr)), x * np.float32(10 ** (db / 20))))
        done.append(dict(do="effect", file=os.path.basename(f), at=round(t, 2), db=round(db, 1)))
    return dict(voice=voice, music=music, own=own, kind=kind, sr=sr, ch=ch, total=total, at=at, bed=bed, curve=curve, effects=effects, done=done, note=note, lines=rows,
                video=p["video"], sound=p["audio"], probe=p, q=q or mq, voice_in=voice_in)


def mixed(E, P):
    """The sound of the mix, block by block: the voice as it is, the music on its line, the effects at their seconds."""
    rp, sr, ch, n = E.part("repair"), P["sr"], P["ch"], int(round(P["total"] * P["sr"]))
    t, g = (np.array([q[0] for q in P["curve"]]), np.array([q[1] for q in P["curve"]])) if P["curve"] else (None, None)
    first, src, at = int(round(P["at"] * sr)), P["voice_in"]() if P["sound"] else None, 0
    try:
        while at < n:
            k = min(rp.BLOCK, n - at)
            y = np.zeros((k, ch), np.float32)
            if src:
                x = src.take(k)
                y[:len(x)] = x
            if P["bed"] is not None:
                lo, hi = max(at, first), min(at + k, first + len(P["bed"]))
                if hi > lo:
                    y[lo - at:hi - at] += P["bed"].cut(lo - first, hi - first) * (10 ** (np.interp(np.arange(lo, hi) / sr, t, g) / 20)).astype(np.float32)[:, None]
            for i, s in P["effects"]:
                lo, hi = max(at, i), min(at + k, i + len(s))
                if hi > lo:
                    y[lo - at:hi - at] += s[lo - i:hi - i]
            at += k
            yield y
    finally:
        if src:
            src.close()


def mix(E, voice, music=None, sfx=(), to=None, settings=None, write=True, **how):
    """Lays the music under the voice by one rule, sets the loudness for the purpose, writes the file and reads it. Nothing is written over. With write=False
    only the plan comes back. Returns a dict: file, done, curve (the gain of the music as [second, dB]), and now, the reading of the new file."""
    rp, needs = E.part("repair"), E.part("needs")
    P = plan(E, voice, music, sfx, settings, **how)
    sr, ch, total, own = P["sr"], P["ch"], P["total"], P["own"]
    N = needs.need_for(dict(dur=total, voice=True, music=bool(music), sound=dict(channels=ch), **({"picture": {}} if P["video"] else {})), dict(own, **{"for": P["kind"]}))
    hear = lambda: mixed(E, P)
    is_ = rp.level_of(E, hear(), sr, ch)
    lim, got = -1.5 if N["peak"] is None else N["peak"] - .5, "rms" if N["rms"] else "lufs"
    want = sum(N["rms"]) / 2 if N["rms"] else N["loudness"][1] if N["loudness"] else None
    if is_[got] < -70:
        raise E.Stop("there is nothing to hear in what was given")
    tail, short = rp.pressed(E, hear, sr, ch, is_, want, got, lim, lim)
    level = dict({"do": "level", "peak_db": lim, "for": ["loudness"]}, **({} if want is None else {"rms_db": want} if got == "rms" else {"lufs": want}), **({"short_db": round(short, 1)} if short else {}))
    out = dict(file=None, done=P["done"] + [level], curve=P["curve"], over=P["lines"], need=dict(N, under=how.get("under") or UNDER), **({"note": P["note"]} if P["note"] else {}),
               length=round(total, 2), **{"for": P["kind"]})
    if not write:
        return out
    path, mine, note = rp.target(E, voice, P["video"], to, "mixed")
    ext, q = os.path.splitext(path)[1].lower().lstrip("."), dict(P["q"])
    a = [E.ffmpeg(), "-y", "-v", "error", "-f", "f32le", "-ar", str(sr), "-ac", str(ch), "-i", "-", "-i", voice, "-map", "0:a"]
    if P["video"]:
        same = ext == os.path.splitext(voice)[1].lower().lstrip(".")
        fits = ext == "mkv" or ext == "webm" and q.get("vcodec") in ("vp8", "vp9", "av1") or ext in ("mp4", "m4v", "mov") and (q.get("vcodec") in ("h264", "hevc", "mpeg4", "av1", "vp9") or same)
        a += ["-map", "1:v:0"] + (["-c:v", "copy"] if fits else rp.picture_codec(E, ext, rp.streams(E, voice)))
    a += (["-af", ",".join(tail)] if tail else []) + rp.sound_codec(ext, dict(q, akb=max(q.get("akb") or 0, 256 if ch == 2 else 128)), ch) + ["-map_metadata", "1"] + (["-movflags", "+faststart"] if ext in ("mp4", "m4a", "mov", "m4v") else []) + ["-t", "%.4f" % total]
    rp.written(E, a + ["%s.%d.part.%s" % (os.path.splitext(path)[0], os.getpid(), ext)], hear, "%s.%d.part.%s" % (os.path.splitext(path)[0], os.getpid(), ext), path, "mixed")
    note([path])
    out["file"], check = path, dict(own, **{"for": P["kind"]})
    try:                                              # with the music file the check measures what was set. In a long piece that takes longer than the mix
        out["now"] = E.review(path, check, music=music) if music and total <= 600 else E.review(path, check)
    except E.Stop:                                    # a bed this soft is sometimes not found again
        out["now"] = E.review(path, check)
    return out


def told(e, clock):
    """One thing a mix did, in words."""
    span = "%s to %s" % (clock(e.get("from", 0)), clock(e.get("to", 0)))
    return {"bed": lambda: "Music %s, %s%s%s" % ("under the voice" if e["lines"] else "laid in", span, ", turned %s %.0f dB" % ("down" if e["db"] < 0 else "up", abs(e["db"])) if abs(e["db"]) >= .5 else "", ": the voice stands %g dB over it%s" % (e["under"], ", and up to %d where the music is quiet by itself" % round(e["most"]) if e["most"] > e["under"] + 5 else "") if e["lines"] else ": nobody speaks over it"),
            "dip": lambda: "Music %.0f dB further down, %s: it swells under that sentence" % (-e["db"], span),
            "lift": lambda: "Music %g dB up where nobody speaks: %s" % (e["db"], ", ".join("%s to %s" % (clock(a), clock(b)) for a, b in e["where"][:4]) + (" and %d more" % (len(e["where"]) - 4) if len(e["where"]) > 4 else "")),
            "fade": lambda: "Music fades out, " + span, "loop": lambda: "Music played %d times, one after the other" % e["times"],
            "effect": lambda: "%s at %s, %s" % (e["file"], clock(e["at"]), "as it is" if abs(e["db"]) < .5 else "%.0f dB %s" % (abs(e["db"]), "up" if e["db"] > 0 else "down"))}[e["do"]]()


def report(E, q):
    """What mix() returns, as text."""
    rp, clock = E.part("repair"), E.part("needs").clock
    dips, rest = [e for e in q["done"] if e["do"] == "dip"], [e for e in q["done"] if e["do"] not in ("dip", "level")]
    lines = [told(e, clock) for e in rest[:1]]
    if len(dips) > 3:
        lines.append("Music %d to %d dB further down under %d sentences where it swells, first at %s" % (min(-e["db"] for e in dips), max(-e["db"] for e in dips), len(dips), clock(dips[0]["from"])))
    else:
        lines += [told(e, clock) for e in dips]
    lines += [told(e, clock) for e in rest[1:]] + [rp.told(e, clock) for e in q["done"] if e["do"] == "level"]
    if not q["file"]:
        return "\n".join(["MIX PLAN %s long, for %s, nothing is written" % (clock(q["length"]), q["for"])] + ["- " + x for x in lines] + (["NOTE " + q["note"]] if q.get("note") else []) +
                         ["MUSIC GAIN " + "  ".join("%s %+g" % (clock(a), b) for a, b in q["curve"][:40]) + (" ..." if len(q["curve"]) > 40 else "")] * bool(q["curve"]))
    return "\n".join(["MIXED " + q["file"], "The files you gave are as they were. Done:"] + ["- " + x for x in lines] + (["NOTE " + q["note"]] if q.get("note") else []) + [E.report(q["now"])])


def shots(E, f, music=None, words=None, settings=None, longest=None, fps=None, start=0.0, at=0.0):
    """Where the cuts of a film go that is not made yet, from its voice and its music: a new shot where a sentence begins, on the beat when one is near, on the
    big moment of the music, and none longer than a viewer stays with. f is the voice, a finished sound, or the music alone. Returns a dict: shots, each with
    from, to, why and what is said in it, and how many cuts sit on a beat."""
    needs, m = E.part("needs"), E.part("listen")
    m.FFMPEG = E.ffmpeg()
    own = settings if isinstance(settings, dict) and "_from" in settings else needs.settings(f, settings)
    R = E.review(f, dict(own) if own.get("for") else None, words=words)
    T = R if music is None else E.review(music, {"for": "song"})
    talk, total = [q for q in (R.get("voice") or {}).get("phrases") or []], R["dur"]
    if music is not None:
        if R.get("music") and talk:
            raise E.Stop("%s has music in it already. Give it alone: its beat is read from it" % os.path.basename(f))
        total = max(total, (talk[-1][1] if talk else 0) + TAIL.get(own.get("for") or "short", 2)) if not E.probe(f)["video"] else total
        total = min(total, max(R["dur"], at + T["dur"] - start))
    kind = own.get("for") or ("short" if total <= 180 else "video")
    longest = float(longest) if longest else LONGEST.get(kind, 5)
    if longest < 2 * SHORTEST:
        raise E.Stop("--shot wants at least %.1f seconds" % (2 * SHORTEST))
    move = lambda t: t - start + at if music is not None else t                                # a second of the music, as a second of the film
    pulse = T.get("pulse") if T.get("music") and not T.get("unread") else None
    beats = bars = np.zeros(0)
    if pulse and pulse.get("bpm") and pulse.get("period"):
        beats = move(pulse["first"] + pulse["period"] * np.arange(-2, int((T["dur"] - pulse["first"]) / pulse["period"]) + 1))
        bars = move((pulse.get("one") or pulse["first"]) + pulse["period"] * (pulse.get("meter") or 4) * np.arange(-1, int(T["dur"] / pulse["period"] / (pulse.get("meter") or 4)) + 1))
        beats, bars = beats[(beats > .2) & (beats < total - .2)], bars[(bars > .2) & (bars < total - .2)]
    near = lambda grid, t, lo, hi: next((float(b) for b in sorted(grid, key=lambda b: abs(b - t)) if lo <= b - t <= hi), None)
    cuts = {}                                         # second: [how much it counts, why, on a beat]

    def cut(t, rank, why, on=None):
        if SHORTEST / 2 < t < total - SHORTEST / 2 and (t not in cuts or cuts[t][0] < rank):
            cuts[t] = [rank, why, on]
    for i, (a, b) in enumerate(talk):
        if a < SHORTEST:
            continue
        t = near(beats, a, -min(.6, max(.1, a - (talk[i - 1][1] if i else 0))), .05)            # a beat in the pause before the word: the cut sits there. Otherwise three frames before the word
        cut(t if t is not None else a - .1, 2, "sentence %d begins" % (i + 1), t is not None if len(beats) else None)
    for q in (T.get("moments") or []) + ([T["big"]] if T.get("big") else []):
        if q.get("kind") in ("drop", "lift", "hit", "stop"):
            cut(move(q["t"]), 3 if q["kind"] in ("drop", "lift") else 1.5, {"drop": "the drop of the music", "lift": "the music lifts", "hit": "a hit in the music", "stop": "the music stops"}[q["kind"]], True)
    turns = [move(s["t0"]) for s in (T.get("sections") or [])[1:]] if T.get("music") else []
    for _ in range(3):                                # long shots are split, and a split may leave another long one
        edge = sorted(cuts) + [total]
        for a, b in zip([0.0] + edge, edge):
            n = int(np.ceil((b - a) / longest - 1e-6))
            for j in range(1, n):
                x, room = a + j * (b - a) / n, .4 * (b - a) / n
                for grid, rank, why in ((turns, 1.4, "the music changes"), (bars, 1.2, "the bar begins"), (beats, 1, "on the beat")):
                    t = near(grid, x, -room, room)
                    if t is not None:
                        cut(t, rank, why, True)
                        break
                else:
                    cut(x, .5, "so that no shot is longer than %g s" % longest, False if len(beats) else None)
    while True:                                       # two cuts too close: the one that counts less goes
        edge = sorted(cuts)
        pair = next(((a, b) for a, b in zip(edge, edge[1:]) if b - a < SHORTEST), None)
        if not pair:
            break
        del cuts[pair[0] if cuts[pair[0]][0] < cuts[pair[1]][0] else pair[1]]
    snap = (lambda t: round(round(t * fps) / fps, 6)) if fps else (lambda t: round(t, 2))      # with a frame rate every cut sits on a frame
    edge, rows, text = [0.0] + sorted(cuts) + [total], [], R.get("_words") or []
    for i, (a, b) in enumerate(zip(edge, edge[1:])):
        why, on = (cuts[a][1], cuts[a][2]) if a in cuts else ("the first shot", None)
        says = " ".join(w for c, d, w in text if a <= (c + d) / 2 < b)
        rows.append(dict({"n": i + 1, "from": snap(a), "to": snap(b), "s": round(snap(b) - snap(a), 2), "why": why}, **({"on_beat": on} if on is not None else {}), **({"says": says} if says else {}),
                         **({"frames": [int(round(a * fps)), int(round(b * fps))]} if fps else {})))
    on = [q["on_beat"] for q in rows[1:] if "on_beat" in q]
    return dict(file=R["file"], music=os.path.basename(music) if music else None, dur=round(total, 2), shots=rows, mean_s=round(total / len(rows), 2), longest_s=longest,
                bpm=pulse["bpm"] if len(beats) else None, on_beat=[sum(on), len(on)] if on else None, sentences=len(talk), **{"for": kind})


def shot_list(E, q):
    """What shots() returns, as text."""
    clock = E.part("needs").clock
    head = "SHOTS %s%s  %s  %d shots, %.1f s on average" % (q["file"], " + " + q["music"] if q["music"] else "", clock(q["dur"]), len(q["shots"]), q["mean_s"])
    head += ", %d of %d cuts on a beat (%.0f BPM)" % (q["on_beat"][0], q["on_beat"][1], q["bpm"]) if q["on_beat"] else "" if q["bpm"] else ", no steady beat to cut on"
    rows = ["%3d  %s to %s  %4.1f s  %s%s" % (s["n"], clock(s["from"]), clock(s["to"]), s["s"], s["why"], ': "%s"' % (s["says"] if len(s["says"]) < 70 else s["says"][:67] + "...") if s.get("says") else "") for s in q["shots"]]
    return "\n".join([head] + rows)
