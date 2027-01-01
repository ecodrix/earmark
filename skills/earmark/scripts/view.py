"""The editor view of earmark: one page that shows a reading the way video editing software shows a film. Picture, voice and music lie on
tracks, every fault is a flag on the second where it sits, and a click plays it. The page needs nothing else: no network, no program.

earmark.py calls make(). The page itself is view.html, this file fills it: a small copy of the film, a strip of pictures, two waves, the faults."""
import base64, json, os, re, sys
from concurrent.futures import ThreadPoolExecutor
import numpy as np

HERE = os.path.dirname(os.path.realpath(__file__))
SR, HOP, NW = 16000, 320, 640                         # 50 steps a second: one pixel or finer at every useful zoom
INSIDE = 40e6                                         # a small copy up to this size travels inside the page
ROWS = {"dead_air": "vm", "late_start": "vm", "silent_end": "vm", "music_loud": "vm", "music_lost": "m", "line_level": "v", "two_levels": "v", "cut_off": "v", "hum": "v", "noise": "v",
        "black": "p", "still": "p", "missed_moment": "pb", "off_beat": "pb", "bass_moment": "m", "join": "m"}              # the tracks that a fault is about: picture, voice, music, beat
SMALL_WORDS = {"LUFS", "RMS", "TV", "ACX", "II"}


def calm(text):
    """DEAD AIR 2.5 s at 0:10.1 -> Dead air 2.5 s. On the page the flag shows when, and capitals only shout."""
    text = re.sub(r",? at \d+:\d\d\.\d(?:, \d+:\d\d\.\d)*(?: \.\.\.)?", "", text)
    text = re.sub(r"\b[A-Z][A-Z']+\b", lambda m: m.group() if m.group() in SMALL_WORDS else m.group().lower(), text)
    text = re.sub(r"(?<=\d) (?=(?:s|ms|dB|dBTP|LUFS|Hz|bars?|times|lines)\b)", "\u00a0", text)       # a number keeps its unit beside it
    return re.sub(r"\bA\b(?= [a-z])", "a", text[:1].upper() + text[1:])


def where(q, R):
    """From when to when a fault lasts, once per place. Empty when it is about the whole file."""
    dur, ends = R["dur"], {a: b for a, b in (R.get("voice") or {}).get("phrases", [])}
    if q.get("spots"):
        return [[a, b if b is not None else ends.get(a, min(dur, a + 1.5))] for a, b in q["spots"]]
    at = q.get("at")
    if q["id"] == "late_start":
        return [[0.0, q.get("cut_s", .5)]]
    if at is None:
        return []
    if q["id"] in ("silent_end", "cut_off"):
        return [[max(0, at - (.6 if q["id"] == "cut_off" else 0)), dur]]
    if q["id"] in ("missed_moment", "bass_moment"):
        return [[at, min(dur, at + max(.25, abs(q.get("move_s") or 0)))]]
    return [[at, ends.get(at, min(dur, at + 1.5))]]


def waves(listen, f, R, opt):
    """Two waves from one mix: what speaks and what plays. They are told apart, not separated: under speech the music is what stays when the
    voice pauses, frequency by frequency. Good enough to see a level, not good enough to listen to. Returns rate, scale and four rows of bytes."""
    dur, v, music = R["dur"], R.get("voice") or {}, bool(R.get("music") or R.get("unread"))
    every = 1 if dur <= 1500 else 3                   # long files: coarser steps, the page stays light
    said, rows, step = v.get("phrases") or [], [], 60.0
    f0 = np.fft.rfftfreq(NW, 1 / SR)
    low, t = f0 > 60, 0.0
    while t < dur:
        x = listen.decode(f, SR, 1, float(opt.get("ss") or 0) + t, min(step, dur - t))[:, 0]
        if not len(x):
            break
        S = listen.stft(x, NW, HOP)[:, low] ** 2
        n = len(x) // HOP + 1
        S, peak = S[:n], np.abs(np.pad(x, (0, n * HOP - len(x)))).reshape(n, HOP).max(1)
        talk, whole = np.zeros(n, bool), S.sum(1) + 1e-9
        for a, b in said:
            talk[max(0, int((a - t) * SR / HOP)):max(0, int(np.ceil((b - t) * SR / HOP)))] = True
        if not music:
            share = np.ones(n) if said or v else np.zeros(n)
        elif not talk.any():
            share = np.zeros(n)
        else:
            k = 25                                    # half a second: every sentence has a gap between two sounds in there
            m = int(np.ceil(n / k))
            P = np.pad(S, ((0, m * k - n), (0, 0)), mode="edge").reshape(m, k, -1)
            B = np.sort(P, 1)[:, k // 5]              # what is there even in the quiet fifth
            quiet = np.pad(talk, (0, m * k - n)).reshape(m, k).mean(1) < .2
            B[quiet] = P.mean(1)[quiet]               # nobody talks: all of it is music
            at, mid = np.arange(n), np.arange(m) * k + k / 2
            i = np.clip(np.searchsorted(mid, at) - 1, 0, max(0, m - 2))
            w = np.clip((at - mid[i]) / k, 0, 1)[:, None] if m > 1 else np.zeros((n, 1))
            stays = B[i] * (1 - w) + B[np.minimum(i + 1, m - 1)] * w
            share = np.where(talk, 1 - np.minimum(S, 1.6 * stays).sum(1) / whole, 0)
        share = np.clip(share, 0, 1)
        r = np.sqrt(whole / (.375 * NW * NW / 2))     # Hann window: back to the size of the samples
        rows.append(np.stack([r * np.sqrt(share), peak * np.sqrt(share), r * np.sqrt(1 - share), peak * np.sqrt(1 - share)]))
        t += step
    if not rows:
        return None
    M = np.concatenate(rows, 1)
    if every > 1:
        M = M[:, :M.shape[1] // every * every].reshape(4, -1, every).max(2)
    top = max(float(np.percentile(M[[1, 3]].max(0), 99.7)), 1e-3)
    q = np.round(255 * np.sqrt(np.clip(M / top, 0, 1))).astype(np.uint8)                            # root: small levels keep their steps
    has = [bool(said) or not music and bool(v), music or not v]
    return dict(rate=round(SR / HOP / every, 3), top_db=round(20 * np.log10(top), 1), rows=[base64.b64encode(z.tobytes()).decode() if has[i // 2] else None for i, z in enumerate(q)])


def close(E, f, R, out, opt=None, most=5):
    """For an agent: a row per fault, with the frames before, in and after it, and the voice and the music around it. It shows at a glance whether a
    black picture is a planned one and which sentence the music covers. Returns the path, or None when no fault has a place."""
    listen, p, dur, ss = E.part("listen"), E.probe(f), R["dur"], float((opt or {}).get("ss") or 0)
    rows = [(i + 1, q, where(q, R)[0]) for i, q in enumerate(R["fix"]) if where(q, R)][:most]
    if not rows:
        return None
    W, FH, ink, red = 1400, 118, (14, 18, 51), np.array([255, 90, 108])
    w, h = (p["h"], p["w"]) if p.get("turned") else (p.get("w", 1), p.get("h", 1))
    fw = min(210, max(40, int(FH * w / h) // 2 * 2)) if p["video"] else 0
    x0, tall = 12 + (4 * (fw + 6) + 16 if fw else 0), FH + 64
    I = np.empty((tall * len(rows) + 6, W, 3), np.uint8)
    I[:] = ink

    def frame(t):
        rc, raw, _ = E.run(["ffmpeg", "-v", "error", "-ss", "%.3f" % (ss + min(max(0, t), dur - .05)), "-i", f, "-frames:v", "1", "-vf", "scale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d" % (fw, FH, fw, FH), "-pix_fmt", "rgb24", "-f", "rawvideo", "-"])
        return np.frombuffer(raw, np.uint8).reshape(FH, fw, 3) if len(raw) == FH * fw * 3 else np.zeros((FH, fw, 3), np.uint8)
    times = [[a - .45, a + .12, (a + b) / 2, b + .25] for _, _, (a, b) in rows]
    with ThreadPoolExecutor(4) as some:
        film = list(some.map(frame, [t for q in times for t in q])) if fw else []
    for k, (n, q, (a, b)) in enumerate(rows):
        y = k * tall + 8
        I[y:y + 20, 12:36] = red
        listen.letters(I, 18, y + 3, str(n), (20, 8, 20), 2)
        listen.letters(I, 44, y + 3, q["what"].upper(), (245, 245, 255), 2)
        said = q["said"] if q.get("said") else "  ".join("%s: %s" % z for z in zip(("AFTER", "BEFORE"), q["between"]) if z[1]) if q.get("between") else ""
        if sum(c.upper() in listen.GLYPH for c in said.translate(listen.PLAIN)) > .8 * len(said):                  # the small letters are Latin ones. Words in another script stand in the text
            listen.letters(I, 44, y + 26, said.upper(), (171, 179, 232))
        y += 38
        for i, t in enumerate(times[k] if fw else ()):
            x = 12 + i * (fw + 6)
            if a <= t <= b:
                I[y - 3:y + FH + 3, x - 3:x + fw + 3] = red
            I[y:y + FH, x:x + fw] = film[4 * k + i]
            listen.letters(I, x, y + FH + 6, listen.clock(max(0, t)), (171, 179, 232))
        pad = max(1.2, .4 * (b - a))
        t0, t1 = max(0, a - pad), min(dur, b + pad)
        part = dict(dur=t1 - t0, music=R.get("music"), unread=R.get("unread"), voice=dict(phrases=[[c - t0, d - t0] for c, d in (R.get("voice") or {}).get("phrases", []) if d > t0 and c < t1]) if R.get("voice") else None)
        V = waves(listen, f, part, dict(ss=ss + t0)) if p["audio"] else None
        cols = np.arange(x0, W - 12)
        at = (cols - x0) / (len(cols) - 1) * (t1 - t0)
        half = FH // 2 - 3
        for j, color in ((0, (255, 216, 74)), (1, (142, 156, 255))):
            top = y + j * (half + 6)
            I[top:top + half, x0:W - 12] = (23, 29, 79)
            if V and V["rows"][2 * j + 1]:
                z = np.frombuffer(base64.b64decode(V["rows"][2 * j + 1]), np.uint8) / 255
                u = np.maximum(1, z[np.minimum((at * V["rate"]).astype(int), len(z) - 1)] * (half / 2 - 2))
                I[top:top + half, x0:W - 12][np.abs(np.arange(half)[:, None] - half / 2) <= u[None]] = color
        bad = (at + t0 >= a) & (at + t0 <= b)
        I[y:y + FH, x0:W - 12][:, bad] = (I[y:y + FH, x0:W - 12][:, bad] * .68 + red * .32).astype(np.uint8)
        for t in np.arange(np.ceil(t0), t1, next(s for s in (1, 2, 5, 10, 30, 60, 600, 9999) if (t1 - t0) / s <= 14)):
            x = int(x0 + (t - t0) / (t1 - t0) * (len(cols) - 1))
            I[y + FH:y + FH + 4, x] = (171, 179, 232)
            if x + 3 + 6 * len(listen.clock(t)[:-2]) <= W - 12:
                listen.letters(I, x + 3, y + FH + 6, listen.clock(t)[:-2], (171, 179, 232))
    return out if listen.saved(I, out) else None


def encoder(E):
    """A picture encoder that this ffmpeg has and every browser can play."""
    have = E.run(["ffmpeg", "-hide_banner", "-encoders"])[1].decode("utf-8", "replace")
    for name, args, sound, kind in (("libx264", ["-preset", "veryfast", "-crf", "27", "-g", "30", "-bf", "0"], "aac", "mp4"), ("libopenh264", ["-b:v", "1500k", "-g", "30"], "aac", "mp4"), ("h264_videotoolbox", ["-b:v", "1500k", "-g", "30"], "aac", "mp4"),
                                    ("h264_mf", ["-b:v", "1500k", "-g", "30"], "aac", "mp4"), ("libvpx", ["-b:v", "1500k", "-deadline", "realtime", "-cpu-used", "5", "-g", "30"], "libvorbis", "webm")):
        if re.search(r"\b%s\b" % name, have):
            return ["-c:v", name, *args], sound, kind
    return None, "aac", "mp4"


def copies(E, f, R, p, folder, opt):
    """A small copy of the film or the sound, and the strip of pictures, both in one pass. Returns (file of the copy or None, strip or None)."""
    dur, ss = R["dur"], float(opt.get("ss") or 0)
    src = (["-ss", str(ss)] if ss else []) + (["-t", str(dur)] if ss or opt.get("t") else []) + ["-i", f]
    rate = ["-b:a", "112k" if dur < 600 else "64k" if dur < 3600 else "40k"] + (["-ac", "1"] if dur >= 3600 else ["-ac", "2"])
    if not p["video"]:
        out = os.path.join(folder, "copy.m4a")
        rc, _, err = E.run(["ffmpeg", "-y", "-v", "error", *src, "-vn", "-map_metadata", "-1", "-c:a", "aac", *rate, "-movflags", "+faststart", out])
        if rc:
            raise E.Stop("ffmpeg could not make the small copy for the view: " + err.strip()[-160:])
        return out, None
    w, h = (p["h"], p["w"]) if p["turned"] else (p["w"], p["h"])
    n = int(min(96, max(8, round(dur * 4))))          # one picture every quarter of a second at most, 96 at most
    th, cols = 72, 12
    tw = max(16, int(round(th * w / max(h, 1) / 2)) * 2)
    if tw > 180:
        tw, th = 180, max(16, int(round(180 * h / w / 2)) * 2)
    grid = os.path.join(folder, "strip.jpg")
    strip = dict(n=n, cols=cols, w=tw, h=th, file=grid)
    tile = "fps=%.6f:start_time=0,scale=%d:%d:flags=area,setsar=1,tile=%dx%d:nb_frames=%d" % (n / dur, tw, th, cols, -(-n // cols), n)
    enc, sound, kind = encoder(E)
    long = dur > 900 or w * h * (p["fps"] or 30) * dur > 1e11                                        # an hour of film would make a page nobody can send
    if long or not enc:
        E.run(["ffmpeg", "-y", "-v", "error", "-skip_frame", "nokey", *src, "-an", "-vf", tile, "-frames:v", "1", "-q:v", "4", grid])
        return None, strip if os.path.isfile(grid) else None
    if w * h * (p["fps"] or 30) * dur > 1.2e10:
        sys.stderr.write("Making a small copy of the film for the view. That can take a minute or two.\n")
    side = 1280 if dur <= 45 else 960 if dur <= 120 else 640
    out = os.path.join(folder, "copy." + kind)
    fit = "scale='trunc(iw*min(1,%d/max(iw,ih))/2)*2':'trunc(ih*min(1,%d/max(iw,ih))/2)*2':flags=area,setsar=1,format=yuv420p" % (side, side)
    rc, _, err = E.run(["ffmpeg", "-y", "-v", "error", *src, "-filter_complex", "[0:v]split[a][b];[a]%s%s[v];[b]%s[s]" % ("fps=30," if (p["fps"] or 0) > 31 else "", fit, tile),
                        "-map", "[v]", "-map", "0:a:0?", "-map_metadata", "-1", *enc, "-c:a", sound, *rate, *(["-movflags", "+faststart"] if kind == "mp4" else []), out, "-map", "[s]", "-frames:v", "1", "-q:v", "4", grid])
    if rc:
        raise E.Stop("ffmpeg could not make the small copy for the view: " + err.strip()[-200:])
    return out, strip if os.path.isfile(grid) else None


def beat_times(R):
    """Beats, and which of them begin a bar. Only where music plays."""
    p, dur = R.get("pulse") or {}, R["dur"]
    if not R.get("music") or not p.get("bpm"):
        return [], []
    spans = R.get("plays") or [R.get("part") or [0, dur]]
    if p.get("beats"):
        b = [float(t) for t in p["beats"]]
        one = int(np.argmin([abs(t - p["one"]) for t in b])) if p.get("one") is not None and b else 0
    else:
        step = p["period"]
        b = [p["first"] + i * step for i in range(int(max(0, dur - p["first"]) / step) + 1)]
        one = int(round((p["one"] - p["first"]) / step)) if p.get("one") is not None else 0
    m = p.get("meter") or 4
    keep = [(i, t) for i, t in enumerate(b) if any(a - .05 <= t <= z + .05 for a, z in spans)][:6000]
    return [round(t, 3) for _, t in keep], [round(t, 3) for i, t in keep if (i - one) % m == 0]


def take(E, f, R, name, folder, opt, beside):
    """Everything the page has to know about one version of the file."""
    p, listen, dur = E.probe(f), E.part("listen"), R["dur"]
    copy, strip = copies(E, f, R, p, folder, opt)
    W = waves(listen, f, R, opt) if p["audio"] else None
    v, pic, s, need = R.get("voice") or {}, R.get("picture") or {}, R.get("sound") or {}, R["need"]
    beats, bars = beat_times(R)
    size = os.path.getsize(copy) if copy else None

    def put(path, kind):
        if beside:                                    # files of their own, for a website
            to = os.path.join(beside, "%s%s" % (name, os.path.splitext(path)[1]))
            os.replace(path, to)
            return os.path.basename(to)
        with open(path, "rb") as fh:
            return "data:%s;base64,%s" % (kind, base64.b64encode(fh.read()).decode())
    kinds = {".m4a": "audio/mp4", ".mp4": "video/mp4", ".webm": "video/webm"}
    if copy and (beside or size <= INSIDE):
        media = put(copy, kinds[os.path.splitext(copy)[1]])
    else:
        media = "file://" + ("/" if os.name == "nt" else "") + os.path.abspath(f).replace(os.sep, "/").replace("%", "%25").replace("#", "%23").replace("?", "%3F")
    if strip:
        strip = dict({k: q for k, q in strip.items() if k != "file"}, src=put(strip["file"], "image/jpeg"))
    lines = {a: q for a, q in v.get("levels") or []}
    say = lambda a, b: " ".join(q for s0, s1, q in R.get("_words") or [] if a - .12 <= (s0 + s1) / 2 <= b + .12)
    parts, plays = [[q["t0"], q["t1"], q["role"]] for q in R.get("sections") or []], R.get("plays") or [R.get("part") or [0, dur]]
    if sum(b - a for a, b in plays) < 20 and not any(m["kind"] in ("drop", "lift") for m in R.get("moments") or []):
        parts = []                                    # so little music has no parts worth a name
    tunes = sorted(parts + [[a, b, "music"] for a, b in plays if not any(x < b - .5 and y > a + .5 for x, y, _ in parts)]) if R.get("music") or R.get("unread") else [] if v.get("phrases") or not W else [[0, dur, "sound"]]
    if need["for"] == "sound":                       # a hit or a beep is no music
        tunes = [[a, b, "sound"] for a, b in plays]
    first, last = R.get("edges") or [0, dur]
    for x, y in [[0, first]] + [q for q in s.get("silences") or [] if q[1] - q[0] >= .5] + [[last, dur]]:       # where nothing sounds there is no clip either
        tunes = [q for a, b, n in tunes for q in ([a, min(b, x), n], [max(a, y), b, n]) if q[1] - q[0] > .25]
    faults = [dict(id=q["id"], title=calm(q["what"]), do=calm(q["do"]), spots=where(q, R), rows=ROWS.get(q["id"], "pvmb"), said=q.get("said"), between=q.get("between")) for q in R["fix"]]
    loud = None if s.get("lufs") is None else "%.1f LUFS" % s["lufs"] + (", wants %g" % s["target"] if s.get("target") is not None else "")
    if need.get("rms") and s.get("rms_db") is not None:
        loud = "%.1f dB RMS, wants %g to %g" % (s["rms_db"], *need["rms"])
    song = []
    if R.get("music") and (R.get("pulse") or {}).get("bpm"):
        song.append("%g bpm" % round(R["pulse"]["bpm"], 1))
    if R.get("music") and (R.get("key") or {}).get("clear"):
        song.append(R["key"]["name"])
    return dict(name=name, file=R["file"], dur=dur, media=media, video=p["video"], ratio=round(((p["h"] / p["w"]) if p["turned"] else (p["w"] / p["h"])), 4) if p["video"] else None, strip=strip, wave=W,
                shots=sorted(pic.get("at") or []), black=pic.get("black") or [], said=[[a, b, say(a, b), lines.get(a)] for a, b in v.get("phrases") or []],
                tunes=tunes, chords=[q for q in (R.get("chords") or {}).get("runs") or [] if q[1] != "-"][:600] if R.get("music") else [],
                moments=[[m["t"], m["kind"]] for m in R.get("moments") or []], beats=beats, bars=bars,
                faults=faults, ear=R["your_ear"], facts=dict(kind=need["for"], guessed=need["guessed"], loud=loud, song=", ".join(song) or None, note=R.get("note")))


def make(E, takes, to, opt=None):
    """takes: [(file, reading)], the older version first. to: the page to write, or a folder ending in a slash for page, film and pictures
    as files of their own. Returns the path of the page."""
    opt = opt or {}
    beside = to if to.endswith(("/", os.sep)) else None
    folder = os.path.dirname(os.path.abspath(to if not beside else os.path.join(to, "x")))
    os.makedirs(folder, exist_ok=True)
    names = ["before", "now"] if len(takes) == 2 else ["film"]
    D = dict(version=E.VERSION, takes=[take(E, f, R, n, folder, opt if i == len(takes) - 1 else {}, beside) for i, ((f, R), n) in enumerate(zip(takes, names))])
    with open(os.path.join(HERE, "view.html"), encoding="utf-8") as fh:
        page = fh.read()
    data = json.dumps(D, separators=(",", ":"), ensure_ascii=False, default=float).replace("</", "<\\/").replace("<!--", "<\\!--")
    title = takes[-1][1]["file"].replace("&", "&amp;").replace("<", "&lt;")
    page = page.replace("{{title}}", title).replace("{{data}}", data)
    out = os.path.join(to, "index.html") if beside else to
    E.save(out, page)
    for q in ("copy.m4a", "copy.mp4", "copy.webm", "strip.jpg"):
        if os.path.isfile(os.path.join(folder, q)):
            os.remove(os.path.join(folder, q))
    return out
