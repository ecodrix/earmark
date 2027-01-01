#!/usr/bin/env python3
"""Repairs what can be repaired in a finished file. plan() turns the faults into edits with seconds and dB, which an editing program can carry out on
its own tracks. run() carries them out on the file itself: picture, sound and captions are cut together, and the original stays as it is.

earmark.py calls both. With the music as a file of its own, Bed finds it under the finished mix and can turn only the music up or down."""
import json, os, re, subprocess, sys, tempfile
import numpy as np

BLOCK, FADE = 1 << 18, .02                            # samples at a time, and how long one side of a cut melts into the other, seconds
PRESS = 8                                             # dB that the limiter may take off the peaks that come again and again. A single knock may lose more: nobody hears that
REST = dict(short=.32, take=.45, video=.8, podcast=.9, audiobook=1.4, tv=.9)                     # what stays of a silence that is too long
RATES = (10, 12, 12.5, 15, 20, 24000 / 1001, 24, 25, 30000 / 1001, 30, 48, 50, 60000 / 1001, 60, 90, 100, 120, 240)                # frames a second that somebody means
SOUND, FILM = ("mp3", "m4a", "wav", "flac", "ogg", "oga", "opus", "aiff", "aif"), ("mp4", "mov", "m4v", "mkv", "webm")                    # what it writes. Anything else becomes m4a or mp4
ALONE, UNDER = "only the music may change, and in a finished file it is mixed with the voice. ", "music plays under it and would go up and down with the voice. "
WHY = dict(
    no_sound="there is no sound to work on. Export it again", quiet="there is too little in it to raise. Record or export it again", cut_off="the rest of the word is not in the file",
    length="what to leave out is a decision", frame="another shape needs a new export", black="something plays there, so a picture has to go in", still="it needs another picture or movement",
    bass_moment="it needs another sound there", music_loud=ALONE + "Add --music FILE, or do it in the project", music_lost=ALONE + "Add --music FILE, or do it in the project",
    line_level=UNDER + "Add --music FILE, or do it in the project", two_levels=UNDER + "Add --music FILE, or do it in the project", missed_moment=ALONE + "Do it in the project", off_beat=ALONE + "Do it in the project",
    noise="most of it comes and goes with the voice, like the echo of a room, and only a steady noise can be taken away. Record closer to the microphone")


def rate_of(E, f, p):
    """Frames a second as they are meant: a phone says 29.87 and means 30. A film that leaves frames out says 21 and means the 30 of its clock."""
    fps, clock, near = p.get("fps") or 30, streams(E, f)["clock"], lambda q: min(RATES, key=lambda r: abs(r - q))
    fits = lambda a, b: abs(a - b) < .012 * b
    if fits(near(clock), clock + 1e-9) and (fits(fps, clock) or not fits(near(fps), fps) and fps < clock <= 60):
        return near(clock)
    return near(fps) if fits(near(fps), fps) else next((r for r in (24, 25, 30, 50, 60) if r >= fps), round(fps))


def plan(E, f, R, music=None):
    """The edits for this reading, and what is left with the reason. Every edit: do, for (the faults it is about), from and to in seconds of the file as it
    is now. cut takes picture and sound out. gain has db and a track: voice or music. needs says what it takes that a finished file does not have:
    music, the music as a file of its own, or project, the tracks."""
    N, dur, v, p = R["need"], R["dur"], R.get("voice") or {}, E.probe(f)
    kind, fps, edits, left, V = N["for"], rate_of(E, f, p) if p["video"] else None, [], [], E.part("view")
    snap = lambda t, up=False: round(float(min(dur, max(0, (np.ceil if up else np.floor)(t * fps + (-1e-6 if up else 1e-6)) / fps if fps else t))), 4)
    spots, why = {}, {}
    for q in R["fix"]:
        spots.setdefault(q["id"], []).extend(V.where(q, R))
    black, plays = [w for w in spots.get("black", [])], R.get("plays") or ([R.get("part") or [0, dur]] if R.get("music") else [])
    beat = R["pulse"]["period"] if R.get("music") and (R.get("pulse") or {}).get("steady") else None
    holes, rest, up = [], REST.get(kind, REST.get({"tv-us": "tv"}.get(kind), .5)), next((q["gain_db"] for q in R["fix"] if q["id"] == "loudness"), 0)

    def cut(a, b, *ids):
        if b - a > .03:
            edits.append({"do": "cut", "from": a, "to": b, "for": list(ids)})
    for q in R["fix"]:
        id = q["id"]
        if id == "late_start":
            cut(0, snap(q["cut_s"] - dict(short=.08, loop=0, sound=.004, audiobook=.75).get(kind, .25)), id)
        elif id == "silent_end":
            cut(snap(q["at"] + dict(short=.6, loop=0, sound=.1, audiobook=2).get(kind, 1), True), round(dur, 4), id)
        elif id == "dead_air":
            for a, b in q["spots"]:
                x, y = a + rest / 2, b - rest / 2
                within = [w for w in black if w[0] >= a - .1 and w[1] <= b + .1]
                if beat and any(c < a - 1 and d > a - 2.5 for c, d in plays) and any(c < b + 2.5 and d > b + 1 for c, d in plays):     # music on both sides, and where it plays is known to two seconds: whole beats go, so that it stays in step
                    n = [k for k in range(1, int((b - a) / beat) + 1) if b - a - k * beat >= .05]
                    if n:
                        gone = beat * min(n, key=lambda k: abs(b - a - k * beat - rest))
                        x, y = (a + b - gone) / 2, (a + b + gone) / 2
                for w in within:
                    x, y = max(a + .02, min(x, w[0])), min(b - .02, max(y, w[1]))
                holes += within
                cut(snap(x), snap(y), id, *(["black"] if within else []))
        elif id == "black":
            if not all(w in holes or any(w[0] >= a - .1 and w[1] <= b + .1 for a, b in spots.get("dead_air", [])) for w in V.where(q, R)):
                left.append(id)
        elif id in ("two_levels", "line_level"):
            if id not in [q for e in edits for q in e["for"]]:
                edits += evened(E, f, R, [q for q in R["fix"] if q["id"] == id])
        elif id in ("music_loud", "music_lost"):
            if q.get("gain_db") is None:
                left.append(id)
            elif id == "music_loud" and v.get("over"):                                           # known for every sentence: each gets what it needs
                edits += ducked([[a, b, o - 15] for a, b, o in v["over"] if o < N["over"][0]])
                if any(not any(a == o[0] for o in v["over"]) for a, _ in q.get("spots") or []):
                    left.append(id)
            else:
                edits += [{"do": "gain", "track": "music", "db": q["gain_db"], "from": a, "to": b, "for": [id], "needs": "music"} for a, b in (q.get("spots") or plays or [[0, dur]])]
        elif id == "hum":
            edits.append({"do": "dehum", "hz": hums(E, f, R, q["hz"]), "from": 0, "to": dur, "for": [id]})
        elif id == "noise":
            q, u = noise_of(E, f, R, 24000), (v.get("room") or v.get("under") or {}).get("under_db")
            floor = N["floor"] is not None and R["sound"].get("floor_db") is not None and R["sound"]["floor_db"] - N["floor"] + max(0, up)
            there, rest = 0 if q is None else 10 ** (-q[2] / 10), 0 if u is None or q is None else max(0, 10 ** (-u / 10) - 10 ** (-q[2] / 10))             # the steady part, and what comes and goes
            if q is not None and (floor or there > .3 * (there + rest)):
                edits.append({"do": "denoise", "db": round(float(np.clip(floor + 3, 12, 20)), 1) if floor else 12, "from": 0, "to": dur, "for": [id]})
            if q is None or not floor and there / 14 + rest > 10 ** (-(N["noise"] - .5) / 10):
                left.append(id)
        elif id == "one_side":
            edits.append({"do": "copy_side", "side": "left" if "left" in str(R["one_side"]).lower() else "right", "for": [id]})
        elif id == "cancels":
            edits.append({"do": "flip_side", "side": "right", "for": [id]})
        elif id in ("missed_moment", "off_beat") and q.get("move_s"):
            edits.append(dict({"do": "move", "track": "music", "by": q["move_s"], "for": [id]}, **({"needs": "project"} if v else {})))
        elif id == "join":
            if q.get("cut_to_s"):
                cut(q["cut_to_s"], round(dur, 4), id)
            else:
                edits.append({"do": "melt", "s": .05, "for": [id]})
        elif id in ("missed_moment", "off_beat"):
            left.append(id)
            why[id] = "it needs another cut in the picture"
        elif id not in ("loudness", "peak", "odd_one"):
            left.append(id)
    u, near, lv = v.get("room") or v.get("under") or {}, 0, [(q, 10 ** (q / 10)) for _, q in v.get("levels") or []]
    if lv and any(e["do"] == "gain" and e["track"] == "voice" for e in edits):                   # when all lines are as loud as the quiet ones, the noise is as close as it was there
        near = 10 * np.log10(sum(p for _, p in lv) / len(lv)) - min(lv)[0]
    if edits and u.get("kind") == "noise" and N["noise"] is not None and "noise" not in spots and "noise" not in N["leave"] and u.get("under_db", 99) - near < N["noise"] + 2:
        edits.append({"do": "denoise", "db": 12, "from": 0, "to": dur, "for": ["noise"]})
    if edits and N["floor"] is not None and up > 0 and "noise" not in spots and R["sound"].get("floor_db") is not None and R["sound"]["floor_db"] + up > N["floor"] - 1:
        edits.append({"do": "denoise", "db": round(float(np.clip(R["sound"]["floor_db"] + up - N["floor"] + 3, 6, 20)), 1), "from": 0, "to": dur, "for": ["noise"]})
    aim = {q["id"]: q for q in R["fix"] if q["id"] in ("loudness", "peak", "odd_one")}
    if aim:
        to = {"rms_db": sum(N["rms"]) / 2} if N["rms"] else {"lufs": N["loudness"][1]} if N["loudness"] else {"lufs": round(R["sound"]["lufs"] + aim["odd_one"]["gain_db"], 1)} if "odd_one" in aim else {}
        edits.append(dict({"do": "level", "peak_db": -1.5 if N["peak"] is None else N["peak"] - .5, "for": list(aim)}, **to))
    if sum(e["to"] - e["from"] for e in edits if e["do"] == "cut") > .6 * dur:
        raise E.Stop("more than half of this file would go. Listen to it first, and name what may stay with --ignore")
    return edits, [dict(id=id, why=why.get(id) or reason(id, music)) for id in dict.fromkeys(left)]


def reason(id, music=None):
    return "something else plays there than in %s" % os.path.basename(music) if music and id in ("music_loud", "music_lost") else WHY.get(id, "it needs a person")


def ducked(low):
    """The music down under these sentences. Between two that are close it stays down: up and down in half a second sounds like breathing."""
    out = []
    for a, b, db in low:
        db = round(max(-24, db), 1)
        if out and a - out[-1]["to"] < 1:
            if abs(out[-1]["db"] - db) < 4:
                out[-1].update(to=b, db=min(db, out[-1]["db"]))
                continue
            out[-1]["to"] = a
        out.append({"do": "gain", "track": "music", "db": db, "from": a, "to": b, "for": ["music_loud"], "needs": "music"})
    return out


def evened(E, f, R, faults):
    """Quiet lines up to the level of the others, loud ones down. All of them, not only those that were far enough off to be a fault: with those repaired the
    next ones would stand out. Lines too short to be judged are measured here, and have to be further off."""
    ph, lv = R["voice"]["phrases"], dict(R["voice"]["levels"])
    x = loudness_of(E, f, ph)
    known = [(lv[a], y) for (a, _), y in zip(ph, x) if a in lv and y is not None]
    if len(known) < 3:
        return []
    off = np.median([y - q for q, y in known])        # the two ways of measuring differ by a fixed step
    marked = {round(t, 2) for q in faults for t in ([w[0] for w in q["spots"]] if q.get("spots") else [q["at"]])}
    good = sorted(q for t, q in lv.items() if round(t, 2) not in marked)
    aim, out = good[len(good) // 2], []
    for (a, b), y in zip(ph, x):
        q = lv.get(a, None if y is None else y - off)
        if q is None or abs(aim - q) < (3.5 if a in lv else 5):
            continue
        db = float(np.clip(aim - q, -14, 14))
        under = R.get("music") and any(c < b and d > a for c, d in R.get("plays") or [[0, R["dur"]]])                      # music under it would go up or down with it
        if out and a - out[-1]["to"] < .7 and abs(out[-1]["db"] - db) < 2.5 and bool(under) == ("needs" in out[-1]):
            out[-1]["to"] = b
        else:
            out.append(dict({"do": "gain", "track": "voice", "db": round(db, 1), "from": a, "to": b, "for": [faults[0]["id"]]}, **({"needs": "music"} if under else {})))
    return out


def loudness_of(E, f, spans):
    """How loud each stretch is where somebody really talks, in dB. None for a stretch without a sound."""
    out, listen = [], E.part("listen")
    for i in range(0, len(spans), 40):                # a few minutes at a time, so that an hour does not fill the memory
        some = spans[i:i + 40]
        t0, x = some[0][0], None
        x = listen.decode(f, 8000, 1, t0 or None, some[-1][1] - t0 + .1)[:, 0]
        for a, b in some:
            y = x[int((a - t0) * 8000):int((b - t0) * 8000)]
            y = y[:len(y) // 160 * 160].reshape(-1, 160)
            e = (y ** 2).mean(1) if len(y) else np.zeros(0)
            e = e[e > max(1e-9, e.max(initial=0) * 10 ** -2.5)]
            out.append(float(10 * np.log10(e.mean())) if len(e) else None)
    return out


def quiet_parts(R, most=40):
    """Where nobody talks and nothing plays: there one hears what hums and hisses."""
    ph, plays, out = R["voice"]["phrases"], R.get("plays") or ([[0, R["dur"]]] if R.get("music") else []), []
    there = (R["voice"].get("room") or R["voice"].get("under") or {}).get("where") or [[0, R["dur"]]]                     # a long file is read in pieces, and only some may have it
    for a, b in zip([0] + [q[1] for q in ph], [q[0] for q in ph] + [R["dur"]]):
        if b - a > .35 and not any(c < b and d > a for c, d in plays) and any(c <= a and d >= b for c, d in there):
            out.append([a + .08, min(b - .05, a + 4)])
    return sorted(sorted(out, key=lambda q: q[0] - q[1])[:most])


def hums(E, f, R, hz):
    """The tone of the mains and those of its overtones that are really there, each as it is: a grid that says 50 Hz runs at 49.9 or 50.1."""
    n, some = 8000, [E.part("listen").decode(f, 4000, 1, a or None, b - a)[:8000, 0] for a, b in quiet_parts(R)]
    some = sorted([(float((x ** 2).mean()), x) for x in some if len(x) > 1200], key=lambda q: q[0])
    some = [x for p, x in some if p < 2 * some[len(some) // 4][0]]                               # in a loud one somebody talks after all
    if not some:
        return [hz * k for k in (1, 2, 3)]
    L, out = 10 * np.log10(sum(np.abs(np.fft.rfft(x * np.hanning(len(x)), n)) ** 2 / len(x) for x in some) + 1e-20), []
    for k in range(1, 16):
        i = int(hz * k * n / 4000)
        if i + 30 < len(L):
            i += int(np.argmax(L[i - 2:i + 3])) - 2
            if L[i] > np.median(np.r_[L[max(0, i - 30):i - 6], L[i + 7:i + 30]]) + 9 and L[i] > L[60:2000].max() - 35:
                out.append(round(float(i + .5 * (L[i - 1] - L[i + 1]) / (L[i - 1] - 2 * L[i] + L[i + 1] - 1e-9)) * 4000 / n, 2))
    return out or [hz]


def tone_of(E, f, R, hz, ch):
    """The hum itself, as a function of first sample, number and rate, to be taken off the sound. A filter would cut into the voice. This takes away only what
    the pauses say is there: one clock for all overtones, for they come from one grid and wander together, and a size and a phase for each. Where the hum
    stops, as in a hole that a program has cut, and where music covers it, nothing is taken off. None when the pauses are too few to learn from."""
    sr, size, base = 4000, 400, min((50, 60), key=lambda b: sum(abs(q / b - round(q / b)) for q in hz))                   # blocks of 0.1 s: the overtones do not disturb each other in there
    ks = [round(q / base) for q in hz]
    f0, src, Y, loud, n = sum(k * q for k, q in zip(ks, hz)) / sum(k * k for k in ks), Source(E, f, sr, ch, [], None, None), [], [], 0
    while True:
        x = src.take(600 * size)
        m = len(x) // size
        if not m:
            break
        loud.append((x[:m * size] ** 2).reshape(m, -1).mean(1))
        turn = np.exp(-2j * np.pi * f0 * (n + np.arange(m * size)) / sr)
        Y.append(np.stack([(x[:m * size] * (turn ** k)[:, None]).reshape(m, size, ch).mean(1) for k in ks]))
        n += m * size
    src.close()
    Y = np.concatenate(Y, 1) if Y else np.zeros((len(ks), 0, ch))                                # overtone, block, channel
    m = Y.shape[1]
    at, soft = (np.arange(m) + .5) * size / sr, lambda q: np.convolve(np.pad(q, 3, mode="edge"), np.hanning(9)[1:-1] / 4, "valid")
    within = lambda spans, room=0.0: np.array([any(a - room <= z - .05 and z + .05 <= b + room for a, b in spans) for z in at], bool)
    music = within((R.get("plays") or [[0, R["dur"]]]) if R.get("music") else [], .3)
    loud = np.concatenate(loud) if loud else np.zeros(0)
    dead, quiet = loud < 1e-9, within(quiet_parts(R, 400))
    quiet &= ~dead
    quiet &= loud < 2 * np.quantile(loud[quiet], .3) if quiet.any() else False                   # where it is louder, somebody talks after all
    if quiet.sum() < 8:
        return None
    live = np.flatnonzero(~dead & ~music)
    near = live[np.clip(np.searchsorted(live, np.arange(m)), 0, len(live) - 1)]                  # in a hole counts what was before or after it, whichever is nearer
    back = live[np.clip(np.searchsorted(live, np.arange(m), "right") - 1, 0, len(live) - 1)]
    near = np.where(np.abs(back - np.arange(m)) <= np.abs(near - np.arange(m)), back, near)
    calm = lambda q: np.median(E.win_view(np.pad(q.real, 1, mode="edge"), 3), 1) + 1j * np.median(E.win_view(np.pad(q.imag, 1, mode="edge"), 3), 1)
    lead = min(range(min(4, len(ks))), key=lambda i: np.std(np.abs(Y[i, live].mean(1))) / (np.median(np.abs(Y[i, live].mean(1))) + 1e-12))           # the overtone that no voice disturbs
    clock = np.unwrap(np.angle(soft(calm(Y[lead, near].mean(1))))) / ks[lead]
    Y = Y * np.exp(-1j * np.array(ks)[:, None] * clock)[:, :, None]
    add = np.cumsum(np.concatenate([np.zeros((len(ks), 1, ch)), Y * quiet[None, :, None]], 1), 1)
    num = np.r_[0, np.cumsum(quiet)]
    a, b = np.maximum(0, np.arange(m) - 300), np.minimum(m, np.arange(m) + 301)                  # learned in the pauses of the half minute around
    few = num[b] - num[a] < 8
    C = np.where(few[None, :, None], add[:, -1:] / num[-1], (add[:, b] - add[:, a]) / np.maximum(1, num[b] - num[a])[None, :, None])
    now, whole = soft(calm(Y[lead, near].mean(1))), C[lead].mean(1)
    there = np.clip((now * whole.conj()).real / (np.abs(whole) ** 2 + 1e-20), 0, 1.1)
    C = C * (soft(np.where(music, 0, there)) if music.any() else there)[None, :, None]

    def tone(first, count, rate):
        t, out = (first + np.arange(count)) / rate, np.zeros((count, ch), np.float32)
        turn = np.exp(1j * (2 * np.pi * f0 * t + np.interp(t, at, clock)))
        for k, c in zip(ks, C):
            up = turn ** k
            for j in range(ch):
                out[:, j] += (2 * np.interp(t, at, c[:, j]) * up).real
        return out
    return tone


def noise_of(E, f, R, sr):
    """What the steady noise sounds like: its strength at every pitch, about every four seconds. Read off what no pitch ever falls under, for between two words
    only the noise is left. Where music plays it cannot be read: there the noise of the seconds around counts. Returns times, a row for each, and how far
    the voice stands over it in dB."""
    listen, n, hop, at, rows, said = E.part("listen"), Calm.N, Calm.HOP, [], [], []
    kw, talk = listen.loudness_weight(np.maximum(np.fft.rfftfreq(n, 1 / sr), 20)), (R.get("voice") or {}).get("phrases", [])
    plays = R.get("plays") or ([[0, R["dur"]]] if R.get("music") else [])
    for t in np.arange(0, max(R["dur"] - 4, .1), 32):
        x = listen.decode(f, sr, 1, float(t) or None, 36)[:, 0]
        if len(x) < n:
            continue
        P = np.abs(np.fft.rfft(E.win_view(np.pad(x, n // 2), n)[::hop] * Calm.W, axis=1)) ** 2
        when, loud = t + np.arange(len(P)) * hop / sr, P @ kw
        said.append(loud[np.array([any(a <= q <= b for a, b in talk) for q in when]) & (loud > loud.max() * .003)])
        P = smooth(P, 3)
        level, long, step = P.sum(1), int(8 * sr / hop), int(4 * sr / hop)
        for i in range(0, min(max(1, len(P) - step), 8 * step), step):                           # eight of them, the ninth is the first of the next round
            a, some = float(t) + i * hop / sr, P[i:i + long][level[i:i + long] > level.max() * 1e-8]                      # not the holes that a program has cut into it
            b = min(a + 8, R["dur"])
            if len(some) > 30 and not any(c < b and d > a for c, d in plays):
                at.append((a + b) / 2)
                rows.append(1.7 * np.quantile(some, .1, axis=0))
    if not at:
        return None
    said = np.concatenate(said)
    return np.array(at), np.array(rows), 10 * np.log10((said.mean() + 1e-20) / (np.median(np.array(rows) @ kw) + 1e-20)) if len(said) else 0.0


class Calm:
    """Takes a steady noise down and leaves the voice: every pitch that hardly stands over the noise gets quieter, by db at most. Takes sound in, gives as much out."""
    N, HOP, EDGE = 2048, 512, 16 * 512
    W = np.sqrt(np.hanning(2049)[:2048]).astype(np.float32)

    def __init__(self, read, sr, ch, noise, db):
        self.read, self.sr, self.noise, self.least = read, sr, noise, 10 ** (-db / 20)
        self.x, self.ready, self.at, self.over = np.zeros((self.EDGE, ch), np.float32), np.zeros((0, ch), np.float32), 0, False

    def take(self, n):
        while len(self.ready) < n and not self.over:
            new = self.read(BLOCK)
            self.over = len(new) < BLOCK
            self.x = np.concatenate([self.x, new] + [np.zeros((self.EDGE + self.N, self.x.shape[1]), np.float32)] * self.over)
            m = len(self.x) - 2 * self.EDGE - (self.N if self.over else 0)                       # so many have enough on both sides
            m = m if self.over else m // self.HOP * self.HOP
            self.ready = np.concatenate([self.ready, self.clean(self.x)[self.EDGE:self.EDGE + m]])
            self.x, self.at = self.x[m:], self.at + m
        out, self.ready = self.ready[:n], self.ready[n:]
        return out

    def clean(self, x):
        n, h, (t, rows) = self.N, self.HOP, self.noise
        k = (len(x) - n) // h + 1
        S = np.fft.rfft(np.stack([x[i * h:i * h + n] for i in range(k)]) * self.W[:, None], axis=1)
        when = (self.at - self.EDGE + np.arange(k) * h + n / 2) / self.sr
        i = np.clip(np.searchsorted(t, when) - 1, 0, max(0, len(t) - 2))
        w = np.clip((when - t[i]) / (t[i + 1] - t[i]), 0, 1)[:, None] if len(t) > 1 else np.zeros((k, 1))
        noise = smooth((rows[i] * (1 - w) + rows[np.minimum(i + 1, len(t) - 1)] * w).T, 2).T
        P = smooth(smooth((np.abs(S) ** 2).mean(2), 1).T, 1).T
        g = np.maximum(self.least, np.sqrt(np.maximum(0, 1 - 2 * noise / (P + 1e-20))))
        for j in range(1, k):                         # it closes slowly, so that words keep their ends
            g[j] = np.maximum(g[j], .6 * g[j - 1])
        y, out = np.fft.irfft(S * smooth(g.T, 1).T[:, :, None], n, axis=1) * self.W[:, None], np.zeros_like(x)
        for j in range(k):
            out[j * h:j * h + n] += y[j].astype(np.float32) / 2
        return out


def told(e, clock):
    """One edit in words."""
    span, why = "%s to %s" % (clock(e.get("from", 0)), clock(e.get("to", 0))), dict(
        late_start="nothing to hear yet", silent_end="nothing to hear any more", dead_air="dead air", black="black picture", join="for the loop to join", two_levels="the quieter voice", line_level="a line that stands out",
        music_loud="it crowds the voice", music_lost="a phone would lose it", missed_moment="for the picture to answer the music", off_beat="for the cuts to sit on the beat", odd_one="like the other files")
    for_ = ", ".join(why.get(q, q.replace("_", " ")) for q in e["for"])
    return {"cut": lambda: "Cut %.1f s, %s: %s" % (e["to"] - e["from"], span, for_),
            "gain": lambda: "%s %.0f dB %s, %s: %s" % (e["track"].capitalize(), abs(e["db"]), "up" if e["db"] > 0 else "down", span, for_),
            "dehum": lambda: "Hum out, at %s Hz" % ", ".join("%.0f" % q for q in e["hz"]), "denoise": lambda: "Noise behind the voice down, %.0f dB at most" % e["db"],
            "copy_side": lambda: "The %s side on both sides" % e["side"], "flip_side": lambda: "Phase of the %s side turned" % e["side"],
            "move": lambda: "Music %.2f s %s: %s" % (abs(e["by"]), "later" if e["by"] > 0 else "earlier", for_), "melt": lambda: "End melted into the start over %.0f ms, for the loop to join" % (1000 * e["s"]),
            "level": lambda: "%sPeaks at most %g dBTP" % (("Loudness to %g %s%s. " % (e.get("lufs", e.get("rms_db")), "LUFS" if "lufs" in e else "dB RMS", ", and %.0f dB short of it: the peaks stand too high for more" % e["short_db"] if e.get("short_db") else ""))
                                                           if "lufs" in e or "rms_db" in e else "", e["peak_db"])}[e["do"]]()


def short(edits, clock, have=(), most=4):
    """The edits as lines to read. More than a few of one kind become one line: an hour of talk can have a hundred quiet sentences. have: what is at hand
    of the things an edit may need, so that it is not asked for."""
    out, seen = [], {}
    for e in edits:
        seen.setdefault((e["do"], e.get("track"), e.get("db", 0) > 0, e.get("needs"), e["for"][0]), []).append(e)
    for (do, track, up, needs, id), some in seen.items():
        takes = "" if needs in have else {"music": " (takes the music as a file: --music FILE)", "project": " (only in the project)"}.get(needs, "")
        if len(some) <= most or do not in ("cut", "gain"):
            out += ["- " + told(e, clock) + takes for e in some]
            continue
        size = [abs(e["db"]) if do == "gain" else e["to"] - e["from"] for e in some]
        where = ", ".join(clock(e["from"]) for e in some[:6]) + (" ..." if len(some) > 6 else "")
        out.append("- " + ("%s %.0f to %.0f dB %s" % (track.capitalize(), min(size), max(size), "up" if up else "down") if do == "gain" else "Cut %.1f s in all" % sum(size)) + " in %d places: %s. At %s%s" % (len(some), told(some[0], clock).split(": ")[-1], where, takes))
    return out


# ---------------------------------------------------------------- carrying it out
def streams(E, f):
    """What ffmpeg says about the file: codecs, rates, colours. Works without ffprobe."""
    err = E.run(["ffmpeg", "-hide_banner", "-i", f])[2]
    lines = [q for q in err.splitlines() if re.match(r"\s*Stream #", q)]
    a, v = next((q for q in lines if ": Audio:" in q), ""), next((q for q in lines if ": Video:" in q and "attached pic" not in q), "")
    get = lambda p, t, d=None: (re.search(p, t) or [0, d])[1]
    return dict(acodec=get(r"Audio: (\w+)", a), sr=int(get(r"(\d+) Hz", a, 48000)), akb=int(get(r"(\d+) kb/s", a, 0)), deep=bool(re.search(r"pcm_(s24|s32|f32|f64)|24 bit|s32p?\b", a)),
                vcodec=get(r"Video: (\w+)", v), pix=get(r"Video: [^,]+(?:\([^)]*\))?, (\w+)", v, "yuv420p"), vkb=int(get(r"(\d+) kb/s", v, 0)), cover="attached pic" in err,
                tracks=sum(": Audio:" in q for q in lines), colors=re.search(r"\((?:(tv|pc), )?([\w-]+)/([\w-]+)/([\w-]+)", v), cc=sum(": Subtitle:" in q for q in lines), clock=float(get(r"([\d.]+) tbr", v, 0)))


def first_frame(E, f):
    """When the first picture shows, if that is not at once. Half a second and more stays as it is: there the picture waits for the sound on purpose."""
    t = re.search(r"pts_time:\s*(-?[\d.]+)", E.run(["ffmpeg", "-hide_banner", "-i", f, "-map", "0:v:0", "-frames:v", "1", "-vf", "showinfo", "-f", "null", "-"])[2])
    return float(t.group(1)) if t and 0 < float(t.group(1)) < .5 else 0.0


class Source:
    """The sound of the file as numbers, from the first sample to the last, with the gains already on it."""

    def __init__(self, E, f, sr, ch, filters, curve, extra, noise=None, tone=None):
        self.sr, self.ch, self.at, self.curve, self.extra, self.tone, self.got = sr, ch, 0, curve, extra, tone, 0
        a = [E.ffmpeg(), "-nostdin", "-v", "error", "-i", f, "-vn", "-af", ",".join(["aresample=async=1:first_pts=0"] + filters), "-ac", str(ch), "-ar", str(sr), "-f", "f32le", "-"]
        self.p = subprocess.Popen(a, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **({"creationflags": 0x08000000} if E.WIN else {}))

        self.calm = noise and Calm(self.read, sr, ch, *noise)

    def read(self, n):
        raw = self.p.stdout.read(n * 4 * self.ch)
        x = np.nan_to_num(np.frombuffer(raw[:len(raw) // (4 * self.ch) * 4 * self.ch], np.float32).reshape(-1, self.ch))
        if self.tone and len(x):
            h, k = self.tone(self.got, len(x), self.sr), len(x) // 64 * 64
            h[:k].reshape(-1, 64, self.ch)[np.abs(x[:k]).reshape(-1, 64 * self.ch).max(1) < 1e-4] = 0                     # a hole stays a hole
            x = x - h
        self.got += len(x)
        return x

    def take(self, n):
        x = self.calm.take(n) if self.calm else self.read(n)
        a, self.at = self.at, self.at + len(x)
        if self.extra:
            x = x.copy()
            for i, y in self.extra:                   # what the music gives or takes, laid over it
                lo, hi = max(a, i), min(self.at, i + len(y))
                if hi > lo:
                    x[lo - a:hi - a] += y[lo - i:hi - i]
        if self.curve is not None and len(x):
            t = (a + np.arange(len(x))) / self.sr
            if t[-1] >= self.curve[0][0] and t[0] <= self.curve[0][-1]:
                x = x * (10 ** (np.interp(t, *self.curve) / 20)).astype(np.float32)[:, None]
        return x

    def skip(self, n):
        while n > 0:
            x = (self.calm.take if self.calm else self.read)(min(n, BLOCK))
            if not len(x):
                return
            n, self.at = n - len(x), self.at + len(x)

    def close(self):
        self.p.stdout.close()
        self.p.kill()
        self.p.wait()


def joined(src, keep):
    """The stretches to keep, one after the other. At every join both sides melt into each other, and not a sample is lost, so sound and picture stay together."""
    h, tail = int(FADE / 2 * src.sr), None
    up = np.sin(np.linspace(0, np.pi / 2, 2 * h, dtype=np.float32))[:, None]
    for i, (a, b) in enumerate(keep):
        start, stop = a - h if i else a, b - h if i < len(keep) - 1 else b
        src.skip(start - src.at)
        if i:
            head = src.take(2 * h)
            if tail is not None and len(tail) == len(head) == 2 * h:
                yield tail * up[::-1] + head * up
            elif len(head):
                yield head
        first = i == 0 and a > 0
        while stop is None or src.at < stop:
            x = src.take(BLOCK if stop is None else min(BLOCK, stop - src.at))
            if not len(x):
                break
            if first:                                 # no click where the file now begins
                x, first = x.copy(), False
                k = min(len(x), int(.006 * src.sr))
                x[:k] *= np.linspace(0, 1, k, dtype=np.float32)[:, None]
            if stop is not None and i == len(keep) - 1 and src.at >= stop:                       # nor where it now ends
                x, k = x.copy(), min(len(x), int(.03 * src.sr))
                x[len(x) - k:] *= np.linspace(1, 0, k, dtype=np.float32)[:, None]
            yield x
        tail = src.take(2 * h) if i < len(keep) - 1 else None


def curve_of(gains, ramp=.05):
    """The gains as one line of (seconds, dB) that rises and falls without a click."""
    t, g, last = [], [], None
    for e in sorted(gains, key=lambda e: e["from"]):
        a, b = e["from"] - .03, max(e["from"], e["to"] + .05)
        if last is not None and a - ramp < last + ramp:                                          # no room to come back: straight from one to the other
            mid = (last + a) / 2
            t[-2:], g[-2:] = [mid - ramp / 2, mid + ramp / 2], [g[-2], e["db"]]
        else:
            t, g = t + [a - ramp, a], g + [0, e["db"]]
        t, g, last = t + [b, b + ramp], g + [e["db"], 0], b
    return (np.maximum.accumulate(np.array(t)), np.array(g)) if t else None


def level_of(E, sound, sr, ch, filters=()):
    """LUFS, true peak and dB RMS of a sound that only exists in passing. And high: the peak that only one twentieth of a second in two hundred goes over."""
    with tempfile.TemporaryFile() as err:
        p = subprocess.Popen([E.ffmpeg(), "-hide_banner", "-nostats", "-f", "f32le", "-ar", str(sr), "-ac", str(ch), "-i", "-", "-af", ",".join([*filters, "volumedetect", "ebur128=peak=true"]), "-f", "null", "-"],
                             stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=err, **({"creationflags": 0x08000000} if E.WIN else {}))
        tops, n = [], max(1, sr // 20)
        for x in sound:
            p.stdin.write(x.astype("<f4").tobytes())
            if len(x) >= n:
                tops.append(np.abs(x[:len(x) // n * n]).reshape(len(x) // n, -1).max(1))
        p.stdin.close()
        p.wait()
        err.seek(0)
        t = err.read().decode("utf-8", "replace")
    get = lambda w, t: float((re.search(w, t) or [0, "-99"])[1].replace("-inf", "-99"))
    end = t[t.rfind("Summary:"):]
    high = float(20 * np.log10(np.quantile(np.concatenate(tops), .995) + 1e-9)) if tops else -99.0
    return dict(lufs=get(r"I:\s+(-?[\d.]+|-inf) LUFS", end), peak=get(r"Peak:\s+(-?[\d.]+|-inf) dBFS", end), rms=get(r"mean_volume: (-?[\d.]+|-inf) dB", t), high=high)


def pressed(E, hear, sr, ch, is_, want, got, lim, roof):
    """The last gain, and a limiter when the peaks would pass roof: the filters for ffmpeg, and the dB that are missing when the peaks stand too high for all
    of it. is_ is what level_of() says of the sound, want the loudness asked for, counted as got says ("lufs" or "rms"), or None."""
    G, short = want - is_[got] if want is not None else 0.0, 0.0
    last = lambda g: ["volume=%.2fdB" % g] if abs(g) > .05 else []
    tail = last(G)
    if is_["peak"] + G > roof:
        hard = lambda g: last(g) + ["aresample=%d" % (sr * 4), "alimiter=limit=%.4f:attack=3:release=60:level=0" % 10 ** ((lim - .2) / 20), "aresample=%d" % sr]
        most = max(0.0, lim - is_["high"] + PRESS)    # a limiter that has to hold more flattens the sound: then the file stays quieter than asked
        G = min(G, most) if G > 0 else G
        for _ in range(6):                            # what the limiter takes off is given back
            tail = hard(G)
            miss = want - level_of(E, hear(), sr, ch, tail)[got] if want is not None else 0
            if abs(miss) < .25 or G >= most and miss > 0:
                break
            G = min(most, G + 1.2 * miss)
        short = miss if want is not None and miss > .5 else 0.0
    return tail, short


def written(E, a, hear, part, out, what="repaired"):
    """ffmpeg writes the sound that hear() gives, under a name of its own first: a run that stops leaves no half file under the real one."""
    with tempfile.TemporaryFile() as err:
        w = subprocess.Popen(a, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=err, **({"creationflags": 0x08000000} if E.WIN else {}))
        try:
            for x in hear():
                w.stdin.write(x.astype("<f4").tobytes())
            w.stdin.close()
        except BrokenPipeError:
            pass
        if w.wait():
            err.seek(0)
            if os.path.exists(part):
                os.remove(part)
            raise E.Stop("ffmpeg could not write the %s file: %s" % (what, err.read().decode("utf-8", "replace").strip()[-300:]))
    os.replace(part, out)


def sound_codec(ext, q, ch):
    """Writes the sound as it came: same kind, same rate, never with less than before."""
    wide, was = .5 if ch == 1 else 1 if ch == 2 else 2, q["acodec"] or ""
    kb = lambda least, most: "%dk" % min(most * max(1, wide), max(least * wide, q["akb"] or 0))
    pcm, lame, opus = ["-c:a", "pcm_s24le" if q["deep"] else "pcm_s16le"], ["-c:a", "libmp3lame", "-b:a", kb(192, 320)], ["-c:a", "libopus", "-b:a", kb(128, 320)]
    flac, alac = ["-c:a", "flac"] + ([] if q["deep"] else ["-sample_fmt", "s16"]), ["-c:a", "alac"] + ([] if q["deep"] else ["-sample_fmt", "s16p"])
    whole = {"mkv": {"flac": flac}, "mov": {"alac": alac}, "m4a": {"alac": alac}}.get(ext, {})  # not a word lost before, none now
    if was in whole or "pcm" in was and ext in ("mkv", "mov"):
        return whole.get(was, pcm)
    ogg = opus if was == "opus" else ["-c:a", "libvorbis", "-q:a", "6"]
    return {"wav": pcm, "flac": flac, "mp3": lame, "ogg": ogg, "oga": ogg, "opus": opus, "webm": opus, "aiff": ["-c:a", "pcm_s24be" if q["deep"] else "pcm_s16be"], "aif": ["-c:a", "pcm_s24be" if q["deep"] else "pcm_s16be"]}.get(
        ext, opus if ext == "mkv" and was == "opus" else ["-c:a", "aac", "-b:a", kb(192, 320)])


def picture_codec(E, ext, q, much=False):
    """Good enough that nobody sees the second pass. much: a long film, where the time to write it counts more than the size of the file."""
    has = E.run(["ffmpeg", "-hide_banner", "-encoders"])[1].decode("utf-8", "replace")
    got, c = lambda name: re.search(r"\s%s\s" % re.escape(name), has), q["colors"]
    colors = [x for k, v in zip(("-color_range", "-colorspace", "-color_primaries", "-color_trc"), c.groups()) if v and v != "unknown" for x in (k, v)] if c else []
    if ext == "webm":
        return ["-c:v", "libvpx-vp9", "-crf", "24", "-b:v", "0", "-deadline", "good", "-cpu-used", "5" if much else "4", "-row-mt", "1", "-pix_fmt", "yuv420p"] + colors
    if (q["vcodec"] or "").startswith("prores") and got("prores_ks"):
        return ["-c:v", "prores_ks", "-profile:v", "3", "-pix_fmt", "yuv422p10le"] + colors
    if "10" in (q["pix"] or ""):
        if not got("libx265"):
            raise E.Stop("this film has 10 bit colour, and the ffmpeg here cannot write that (no libx265). Cut it in the editing program: --plan says where")
        return ["-c:v", "libx265", "-preset", "fast" if much else "medium", "-crf", "18", "-pix_fmt", "yuv420p10le", "-tag:v", "hvc1", "-x265-params", "log-level=error"] + colors
    if got("libx264"):
        return ["-c:v", "libx264", "-preset", "veryfast" if much else "medium", "-crf", "17", "-pix_fmt", "yuv420p"] + colors
    kb = "%dk" % max(6000, int(1.3 * q["vkb"]))
    return next((["-c:v", n, "-b:v", kb, "-pix_fmt", "yuv420p"] for n in ("h264_videotoolbox", "h264_mf", "libopenh264") if got(n)), ["-c:v", "mpeg4", "-q:v", "3"]) + colors


def moved(t, cuts):
    """Where a second of the old file is in the new one."""
    return t - sum(min(t, b) - a for a, b in cuts if t > a)


def captions(path, to, cuts):
    """SRT or VTT with the times of the new file. A line that stood in a cut goes."""
    with open(path, encoding="utf-8-sig", errors="replace", newline="") as fh:
        text = fh.read()
    nl = "\r\n" if "\r\n" in text else "\n"
    stamp, out, n = r"((?:\d+:)?\d{1,2}:\d{2}[.,]\d{1,3})", [], 0
    sec = lambda q: sum(float(z.replace(",", ".")) * 60 ** i for i, z in enumerate(reversed(q.split(":"))))

    def say(t, like):
        ms, h = int(round(t * 1000)), like.count(":") == 2
        return ("%0*d:" % (len(like.split(":")[0]), ms // 3600000) if h else "") + "%02d:%02d%s%03d" % (ms // 60000 % 60 if h else ms // 60000, ms // 1000 % 60, "," if "," in like else ".", ms % 1000)
    for block in re.split(r"\r?\n[ \t]*\r?\n", text):
        m = re.search(stamp + r"[ \t]+-->[ \t]+" + stamp, block)
        if m:
            a, b = moved(sec(m.group(1)), cuts), moved(sec(m.group(2)), cuts)
            if b - a < .08:
                continue
            n += 1
            block = block[:m.start()] + say(a, m.group(1)) + " --> " + say(b, m.group(2)) + block[m.end():]
            block = re.sub(r"^(\s*)\d+(\s*\n)", lambda q: q.group(1) + str(n) + q.group(2), block) if path.lower().endswith(".srt") else block
        out.append(block)
    with open(to, "w", encoding="utf-8", newline="") as fh:
        fh.write((nl + nl).join(out))
    return to


def free(path):
    """A name nobody has yet: what lies there is never written over."""
    stem, ext = os.path.splitext(path)
    return next(q for q in [path] + ["%s-%d%s" % (stem, i, ext) for i in range(2, 10000)] if not os.path.exists(q))


def target(E, f, video, to=None, tag="repaired"):
    """Where the repaired file goes: next to the old one, or where it is wanted. What lies there stays, unless an earlier run wrote it from the same file.
    Returns the path, a question whether a file is such a one, and a way to remember those written now."""
    ours = os.path.join(E.outdir(tag, f), "last.json")
    stamp = lambda q: "%s|%d|%d" % (os.path.abspath(q), os.stat(q).st_size, os.stat(q).st_mtime_ns)

    def mine(q):
        if not os.path.isfile(ours):
            return False
        with open(ours, encoding="utf-8") as fh:
            return stamp(q) in json.load(fh)
    name, ext = os.path.splitext(os.path.basename(f))
    ext = ext.lower().lstrip(".")
    auto = "%s-%s.%s" % (name, tag, ext if ext in (FILM if video else SOUND + FILM) else "mp4" if video else "m4a")
    if to and not (to.endswith(("/", os.sep)) or os.path.isdir(to)):
        ext = os.path.splitext(to)[1].lower().lstrip(".")
        if ext not in (FILM if video else SOUND + FILM):
            raise E.Stop("a %s %s can be written as %s, not as %s" % (tag, "film" if video else "sound file", ", ".join("." + q for q in (FILM if video else SOUND)), "." + ext if ext else os.path.basename(to)))
        if os.path.exists(to) and not mine(to):
            raise E.Stop("%s is there already, and nothing is written over. Take another name" % to)
        path = to
    else:
        path = os.path.join(to or os.path.dirname(f), auto)                                      # named as the old file was: with its folder, or without
        path = path if os.path.exists(path) and mine(path) else free(path)
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    if not os.access(folder, os.W_OK):
        raise E.Stop("nothing can be written into %s. Say where the %s file goes: %s" % (folder, tag, "--repair=FOLDER/" if tag == "repaired" else "--to FOLDER/"))
    return path, mine, lambda paths: E.save(ours, json.dumps([stamp(q) for q in paths]))


def run(E, f, R, to=None, music=None, words=None):
    """The whole way: plans, writes the file, and says what was done and what was not. file is None when there was nothing it could do."""
    edits, left = plan(E, f, R, music)
    can = [e for e in edits if "needs" not in e or e["needs"] == "music" and music]
    left += [dict(id=id, why=reason(id)) for id in dict.fromkeys(q for e in edits if e not in can for q in e["for"]) if id not in [q["id"] for q in left]]
    for q in left:
        q["what"] = next(x["what"] for x in R["fix"] if x["id"] == q["id"])
    out = dict(file=None, done=[], left=left, captions=[], joins=[])
    if can:
        path, mine, note = target(E, f, E.probe(f)["video"], to)
        done, subs, joins = make(E, f, R, path, can, music, mine, beside(f) + [q for q in [words] if q and q.lower().endswith((".srt", ".vtt")) and os.path.abspath(q) not in map(os.path.abspath, beside(f))])
        note([path] + subs)
        out.update(file=path, done=[dict(e, say=told(e, E.part("needs").clock)) for e in done], captions=subs, joins=joins)
        if streams(E, f)["tracks"] > 1:
            out["note"] = "The old file has %d sound tracks. The new one holds only the one that was checked" % streams(E, f)["tracks"]
    return out


def make(E, f, R, out, edits, music=None, mine=lambda q: False, texts=()):
    """Writes the repaired file. mine says which files it may write over, texts are captions to move along. Returns the edits that were done, in seconds of the
    old file, the captions written, and where the new file has joins."""
    p, q, ext = E.probe(f), streams(E, f), os.path.splitext(out)[1].lower().lstrip(".")
    if not p["audio"]:
        raise E.Stop("there is no sound in this file to repair")
    N, sr, ch, dur = R["need"], q["sr"], p.get("channels") or 2, R["dur"]
    fps = rate_of(E, f, p) if p["video"] else None
    can = [e for e in edits if "needs" not in e or e["needs"] == "music" and music]
    cuts = sorted([e["from"], e["to"]] for e in can if e["do"] == "cut")
    melt, move = next((e for e in can if e["do"] == "melt"), None), next((e for e in can if e["do"] == "move"), None)
    if move and cuts:                                 # one after the other: the cuts change what sits on the beat
        can, move = [e for e in can if e is not move], None
    filters, extra, noise, tone = [], [], None, None
    for e in can:
        if e["do"] == "copy_side" and ch == 2:
            k = 0 if e["side"] == "left" else 1
            filters.append("pan=stereo|c0=c%d|c1=c%d" % (k, k))
        elif e["do"] == "flip_side" and ch == 2:
            filters.append("pan=stereo|c0=c0|c1=-1*c1")
        elif e["do"] == "dehum":
            tone = tone_of(E, f, R, e["hz"], ch)
            if tone is None:                          # nobody pauses: then filters, narrow ones, for the voice passes through there too
                filters += ["bandreject=f=%g:width_type=h:w=%.1f" % (h, 4 + h / 100) for h in e["hz"]]
        elif e["do"] == "denoise":
            noise = noise_of(E, f, R, sr)
            noise = noise and (noise[:2], e["db"])
        elif e["do"] == "move":
            filters.append("adelay=%s,atrim=0:%.4f" % ("|".join(["%d" % round(1000 * e["by"])] * ch), dur) if e["by"] > 0 else "atrim=start=%.4f,asetpts=PTS-STARTPTS,apad,atrim=0:%.4f" % (-e["by"], dur))
    curve = curve_of([e for e in can if e["do"] == "gain" and e["track"] == "voice"])
    if music:                                         # where the voice comes up, the music under it stays where it was
        down = [] if curve is None or not R.get("music") else [(curve[0], -curve[1])]
        ducks = curve_of([e for e in can if e["do"] == "gain" and e["track"] == "music"], .3)
        lines = down + ([ducks] if ducks else [])
        extra = Bed(E, f, R, music, sr, ch, R["voice"].get("_places")).changes(lines) if lines else []
    v0 = first_frame(E, f) if p["video"] and cuts else 0.0                                       # some films begin with a few thousandths of sound before the first picture
    K = lambda t: max(0, int(round((t - v0) * fps))) if fps else None
    S = (lambda t: int(round((K(t) / fps + v0) * sr))) if fps and cuts else (lambda t: int(round(t * sr)))
    keep, at = [], int(round(v0 * sr))
    for a, b in cuts:
        if S(a) > at + int(.03 * sr):
            keep.append((at, S(a)))
        at = max(at, S(b))
    if not cuts or cuts[-1][1] < dur - .02:
        keep.append((at, None))

    def sound():
        src = Source(E, f, sr, ch, filters, curve, extra, noise, tone)
        try:
            yield from joined(src, keep)
        finally:
            src.close()
    hear = (lambda: melted(sound(), int(melt["s"] * sr))) if melt else sound
    # loudness: measured after everything else, for cuts and gains change it
    goal = next((e for e in can if e["do"] == "level"), None)
    was, is_ = R.get("sound") or {}, level_of(E, hear(), sr, ch)
    lim, want, got = (goal or {}).get("peak_db", -1.5 if N["peak"] is None else N["peak"] - .5), None, "rms" if N["rms"] else "lufs"
    if goal and {"loudness", "odd_one"} & set(goal["for"]):
        want = goal.get("rms_db", goal.get("lufs"))
    elif N["rms"]:
        want = sum(N["rms"]) / 2 if not N["rms"][0] + .3 <= is_["rms"] <= N["rms"][1] - .3 else None
    elif N["loudness"]:
        want = N["loudness"][1] if not N["loudness"][0] + .3 <= is_["lufs"] <= N["loudness"][2] - .3 else None
    elif was.get("lufs") is not None and is_["lufs"] > -90 and abs(is_["lufs"] - was["lufs"]) > 1 and any(e["do"] in ("copy_side", "flip_side", "gain") for e in can):
        want = was["lufs"]                            # no rule for it: then as loud as it was
    tail, short = pressed(E, hear, sr, ch, is_, want, got, lim, lim if goal or want is not None else max(lim, min(0, (was.get("true_peak_db") or -1) + .3)))
    frames = []
    if p["video"] and cuts:
        gone = "+".join("between(n,%d,%d)" % (K(a), K(b) - 1) for a, b in cuts)
        much = p["w"] * p["h"] * fps * dur > 1.2e10
        if much:
            sys.stderr.write("Writing %d minutes of picture again. That takes a while.\n" % (dur / 60 + 1))
        frames = ["-vf", "%sfps=%r:start_time=0,select='not(%s)',setpts=N/(%r*TB)" % ("setpts=PTS-STARTPTS," if v0 else "", fps, gone, fps), "-r", "%r" % fps, *picture_codec(E, ext, q, much)]
    part = "%s.%d.part.%s" % (os.path.splitext(out)[0], os.getpid(), ext)
    a = [E.ffmpeg(), "-y", "-v", "error", "-f", "f32le", "-ar", str(sr), "-ac", str(ch), "-i", "-", "-i", f, "-map", "0:a"]
    if p["video"]:
        fits = ext == "mkv" or ext == "webm" and q["vcodec"] in ("vp8", "vp9", "av1") or ext in ("mp4", "m4v", "mov") and (q["vcodec"] in ("h264", "hevc", "mpeg4", "av1", "vp9") or ext == os.path.splitext(f)[1].lower().lstrip("."))
        a += ["-map", "1:v:0"] + (frames or (["-c:v", "copy"] if fits else picture_codec(E, ext, q)))
    elif q["cover"] and ext in ("mp3", "m4a", "flac"):
        a += ["-map", "1:v:0", "-c:v", "copy", "-disposition:v:0", "attached_pic"]
    if q["cc"] and not cuts and ext == os.path.splitext(f)[1].lower().lstrip("."):
        a += ["-map", "1:s?", "-c:s", "copy"]
    a += (["-af", ",".join(tail)] if tail else []) + sound_codec(ext, q, ch) + ["-map_metadata", "1", "-map_metadata:s:a:0", "1:s:a:0", "-map_chapters", "-1" if cuts else "1"] + (["-movflags", "+faststart"] if ext in ("mp4", "m4a", "mov", "m4v") else []) + [part]
    written(E, a, hear, part, out)
    if want is not None and not goal:                 # nobody asked for it, but the other repairs had moved it out of its limits
        can = can + [dict({"do": "level", "peak_db": lim, "for": ["loudness"]}, **({"rms_db": want} if got == "rms" else {"lufs": want}))]
    if short:                                         # told, so that nobody looks for the missing dB
        can = [dict(e, short_db=round(short, 1)) if e["do"] == "level" else e for e in can]
    subs = []
    if cuts:
        for c in texts:
            to = os.path.splitext(out)[0] + os.path.splitext(c)[1]
            subs.append(captions(c, to if os.path.exists(to) and mine(to) else free(to), cuts))
    return can, subs, [round(moved(a, cuts), 2) for a, b in cuts if .05 < moved(a, cuts) < moved(dur, cuts) - .05]


def spectra(x, n, hop):
    pad = np.pad(x, ((n, n), (0, 0)))
    w = np.hanning(n + 1)[:n].astype(np.float32)[:, None]
    return np.stack([np.fft.rfft(pad[i:i + n] * w, axis=0) for i in range(0, len(pad) - n + 1, hop)]), w


def back(S, n, hop, length, w):
    y, k = np.zeros((length + 2 * n, S.shape[2]), np.float32), np.zeros((length + 2 * n, 1), np.float32)
    for i, s in enumerate(S):
        q = np.fft.irfft(s, n, axis=0) * w
        y[i * hop:i * hop + n] += q[:len(y) - i * hop]
        k[i * hop:i * hop + n] += (w ** 2)[:len(y) - i * hop]
    return (y / np.maximum(k, 1e-3))[n:n + length]


def smooth(x, k):
    """A running mean along the first axis."""
    c = np.cumsum(np.concatenate([np.zeros((1,) + x.shape[1:], x.dtype), x]), axis=0)
    i = np.arange(len(x))
    a, b = np.maximum(0, i - k), np.minimum(len(x), i + k + 1)
    return (c[b] - c[a]) / (b - a).reshape((-1,) + (1,) * (x.ndim - 1))


def lags(x, m, sr, most=7):
    """Where in the music the stretch x may begin, the likeliest places first: roughly at 8 kHz, then to the sample. A voice on top does not disturb it."""
    k = max(1, sr // 8000)

    def match(a, b):                                  # every pitch counts the same, not only the loud bass
        n = 1 << int(np.ceil(np.log2(len(a) + len(b))))
        A, B = np.fft.rfft(a, n), np.fft.rfft(b, n)
        return np.fft.irfft(A * np.conj(B) / (np.abs(B) + 1e-3 * np.abs(B).max()), n), n
    lo = lambda q: q[:len(q) // k * k].mean(1).reshape(-1, k).mean(1).astype(np.float64)
    c, n = match(lo(x), lo(m))
    first, out = len(x) // k, []
    for _ in range(most):
        d = int(np.argmax(c))
        out.append(-(d if d < first else d - n) * k)  # x[0] is m[that]
        c[max(0, d - 80):d + 81] = -9e9
    one, pad, fine = x.mean(1).astype(np.float64), 4 * k, []
    for at in out:
        i, j = max(0, at - pad), min(len(m), at + len(x) + pad)
        if j - i > sr // 2:
            c, n = match(one, m[i:j].mean(1).astype(np.float64))
            fine.append(max(range(at - pad, at + pad + 1), key=lambda q: c[(i - q) % n]))
    return fine


class Bed:
    """The music inside a finished mix. The music file is laid under the mix to the sample, and what the mix did to it, its level, its tone and its fades, is read
    off where it can be heard. Then one knows how loud it is under every sentence, and can take just as much of it away."""
    N, HOP = 4096, 1024
    GOOD, POOR, SEEN = .12, .3, .6                    # how much of the sound may stay unexplained: surely told apart, just so, and seen at a glance. A wrong song leaves .7 and more, mostly .99

    def __init__(self, E, f, R, music, sr, ch, places=None):
        self.listen = E.part("listen")
        long = E.probe(music)["dur"]
        if long > 1500:
            raise E.Stop("%s is %d minutes long. --music wants the piece that plays in this film" % (os.path.basename(music), long / 60))
        self.E, self.f, self.R, self.sr, self.ch, self.name, self.places = E, f, R, sr, ch, os.path.basename(music), []
        self.m = self.listen.decode(music, sr, ch)
        if len(self.m) < sr:
            raise E.Stop("no music in " + self.name)
        self.talk = (R.get("voice") or {}).get("phrases", [])
        self.plays = R.get("plays") or [R.get("part") or [0, R["dur"]]]
        self.walls, self.misses = [q for q in (R.get("sound") or {}).get("silences") or [] if q[1] - q[0] > .4], 0         # behind a hole the music may go on somewhere else
        one = lambda: np.repeat(self.m.mean(1, keepdims=True), 2, 1)
        if places:                                    # known from an earlier look
            self.places, self.flat = [round(t * sr) for t in places[0]], places[1]
            self.m = one() if self.flat else self.m
            return
        self.flat = False
        self.seek()
        if not self.places and ch == 2 and np.abs(self.m[:, 0] - self.m[:, 1]).max() > .01:      # some programs lay music in as one channel
            self.m, self.flat = one(), True
            self.seek()
        if not self.places:
            raise E.Stop("%s is not the music in this film, or it runs there at another speed or pitch" % self.name)

    def film(self, a, b):
        return self.listen.decode(self.f, self.sr, self.ch, a or None, b - a)

    def seek(self, most=8):
        """Where in the music the film is, looked up in a few stretches all over it: in the first seconds music is often too soft to be found."""
        some, votes = [], {}
        for a, b in self.plays:
            for p, q in [(a, a)] + [w for w in self.walls if w[1] > a and w[0] < b] + [(b, b)]:                          # never across a hole
                if p - a > 1:
                    n = int(np.ceil((p - a) / 10))
                    some += [(a + (p - a) * k / n, a + (p - a) * (k + 1) / n) for k in range(n)]
                a = max(a, q)
        some = [some[int(k)] for k in np.linspace(0, len(some) - 1, min(most, len(some)))]
        for c, d in some:
            x = self.film(c, d)
            if len(x) < self.sr:
                continue
            i = int(round(c * self.sr))
            for at in lags(x, self.m, self.sr, 5):
                rest = self.fit(x, at, c, 2048, 2048, 2)[4]
                if rest < self.SEEN:
                    near = next((q for q in votes if abs(q - at + i) < 3), at - i)
                    votes[near] = votes.get(near, 0) + 1 - rest
        self.places = sorted(votes, key=votes.get, reverse=True)[:4]

    def under(self, x, at):
        y = np.zeros_like(x)
        s, t = max(0, -at), min(len(x), len(self.m) - at)
        if t > s:
            y[s:t] = self.m[s + at:t + at]
        return y

    def fit(self, x, at, c, n=N, hop=HOP, rounds=4):
        """The part of x that is the music, as spectra, and which share of the sound it leaves unexplained where nobody talks."""
        X, w = spectra(x, n, hop)
        Y, _ = spectra(self.under(x, at), n, hop)
        W, power = np.ones(X.shape, np.float32), np.abs(Y) ** 2
        for _ in range(rounds):                       # where the voice stands over the music says nothing about the music
            H = smooth((W * X * np.conj(Y)).sum(0), 3) / (smooth((W * power).sum(0), 3) + 1e-9)
            bed = H[None] * Y
            g = (W * (X * np.conj(bed)).real).sum((1, 2)) / ((W * np.abs(bed) ** 2).sum((1, 2)) + 1e-9)
            bed = bed * np.clip(smooth(g, max(1, 6144 // hop)), 0, 6)[:, None, None]
            W = np.abs(bed) ** 2 / (np.abs(bed) ** 2 + 3 * np.abs(X - bed) ** 2 + 1e-9)
        when, e = c + (np.arange(len(X)) * hop - n / 2) / self.sr, (np.abs(X) ** 2).sum((1, 2))
        alone = np.array([not any(p - .1 < z < q + .1 for p, q in self.talk) for z in when]) & (e > e.max() * 1e-6)
        rest = (np.abs(X - bed) ** 2)[alone].sum() / (e[alone].sum() + 1e-9) if alone.sum() * hop > .18 * self.sr else 1 - W.mean() ** .5
        return X, bed, w, when, float(rest)

    def around(self, a, b, search=True):
        """The music from a to b, read with enough around it to tell how it sits in the mix. None where it cannot be told."""
        lo, hi = max([0] + [q for p, q in self.walls if q <= a + .1]), min([self.R["dur"]] + [p for p, q in self.walls if p >= b - .1])
        best = None
        for room in (4, 1.5, .5):                     # a cut in the music nearby spoils the long look, not the short one
            c, d = max(lo, a - room), min(hi, b + room)
            x = self.film(c, d)
            if len(x) < self.sr // 2:
                continue
            i = int(round(c * self.sr))
            for k, at in enumerate([q + i for q in self.places] + [None]):
                if at is None:                        # none of the places known so far: then it was cut in here from somewhere else
                    if best[0][4] < self.POOR or not search or self.misses > 5:
                        break
                    more = lags(x, self.m, self.sr)
                    if not more:
                        break
                    at = min(more, key=lambda q: self.fit(x, q, c, 2048, 2048, 2)[4])
                good = self.fit(x, at, c)
                if best is None or good[4] < best[0][4] - .01:
                    best = (good, i, len(x), at - i)
                if good[4] < self.GOOD:
                    break
            if best[0][4] < self.GOOD or best[0][4] > .9 and (not search or self.misses > 5):    # told apart, or not a trace of it
                break
        if best is None or best[0][4] > self.POOR:
            self.misses += search
            return None
        self.places = ([best[3]] + [q for q in self.places if q != best[3]])[:6]                 # most often it simply goes on
        return best

    def levels(self):
        """How far every sentence stands over the music, in dB: [[from, to, dB], ...]. A long one in pieces of two or three seconds, for music can swell in the
        middle of it. Sentences without music, or where it cannot be told, are left out."""
        fq, out, groups = np.fft.rfftfreq(self.N, 1 / self.sr), [], []
        ear = (fq > 120) & (fq < 9000)
        for p in self.talk:
            if p[1] - p[0] < .5 or not any(c < p[1] and d > p[0] for c, d in self.plays):
                continue
            if groups and p[1] - groups[-1][0][0] < 14 and p[0] - groups[-1][-1][1] < 3 and not any(c < p[0] and d > groups[-1][-1][1] for c, d in self.walls):
                groups[-1].append(p)
            else:
                groups.append([p])
        while groups:
            g = groups.pop(0)
            got = self.around(g[0][0], g[-1][1], len(g) == 1)
            if len(g) > 1 and (got is None or got[0][4] > self.GOOD):                            # something changes in there: then one by one
                groups = [[p] for p in g] + groups
                continue
            for a, b in g if got else ():
                X, bed, _, when, _ = got[0]
                on, n = (when > a) & (when < b), max(1, round((b - a) / 2.5)) if b - a > 4 else 1
                v, m, when = (np.abs(X - bed)[on][:, ear] ** 2).sum((1, 2)), (np.abs(bed)[on][:, ear] ** 2).sum((1, 2)), when[on]
                if not len(v):
                    continue
                power = lambda q: float(q[q > v.max() * .003].mean()) if (q > v.max() * .003).any() else 0.0
                for k in range(n):
                    c, d = a + (b - a) * k / n, a + (b - a) * (k + 1) / n
                    i = (when >= c) & (when <= d)
                    if i.any() and m[i].mean() > 1e-6 * v.mean():
                        out.append([round(c, 2), round(d, 2), round(float(10 * np.log10((max(power(v[i]), .5 * power(v)) + 1e-12) / (m[i].mean() + 1e-12))), 1)])
        return out

    def changes(self, lines):
        """What to add to the mix so that the music gets louder or softer: [(first sample, numbers)]. Each line is (seconds, dB), and they add up."""
        spans, out = [], []
        for t, g in lines:
            for k in range(len(t) - 1):
                if g[k] or g[k + 1]:
                    spans.append([float(t[k]), float(t[k + 1])])
        merged = []
        for a, b in sorted(spans):
            if merged and a <= merged[-1][1] + .05:
                merged[-1][1] = max(b, merged[-1][1])
            else:
                merged.append([a, b])
        for a, b in merged:
            a, b = max(0.0, a), min(b, self.R["dur"])
            n = max(1, int(np.ceil((b - a) / 20)))
            for k in range(n):                        # long ones in pieces that melt into each other
                p, q = a + (b - a) * k / n, a + (b - a) * (k + 1) / n
                got = self.around(p, q)
                if got is None:
                    continue
                (_, bed, w, _, _), i, size, _ = got
                when = (i + np.arange(size)) / self.sr
                db, r = sum(np.interp(when, t, g, 0, 0) for t, g in lines), .25
                y = back(bed, self.N, self.HOP, size, w) * (10 ** (db / 20) - 1).astype(np.float32)[:, None]
                y *= np.interp(when, [p - r, p + r, q - r, q + r] if n > 1 else [p - .02, p, q, q + .02], [float(k == 0), 1, 1, float(k == n - 1)]).astype(np.float32)[:, None] if n > 1 else 1
                y[(when < a) | (when > b)] = 0
                use = np.flatnonzero(np.abs(y).max(1) > 0)
                if len(use):
                    out.append((i + use[0], y[use[0]:use[-1] + 1]))
        return out


def melted(sound, k):
    """A loop: its last stretch melts into its start."""
    x = np.concatenate(list(sound))
    up = np.sin(np.linspace(0, np.pi / 2, k, dtype=np.float32))[:, None]
    y = x[:-k].copy()
    y[:k] = y[:k] * up + x[-k:] * up[::-1]
    yield y


def beside(f):
    """Captions that lie next to the film under its name."""
    stem = os.path.splitext(f)[0]
    return [stem + q for q in (".srt", ".vtt") if os.path.isfile(stem + q)]
