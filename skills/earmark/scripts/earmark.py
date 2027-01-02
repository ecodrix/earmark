#!/usr/bin/env python3
"""earmark: ears and eyes for an agent, a script or an app that has neither. Turns audio and video into a short report with times.

  earmark.py FILE                   one review: what to repair first, then what is in it
  earmark.py FILE --for podcast     with the rules for that purpose: short, video, podcast, audiobook, tv, tv-us, song, take, loop, sound, study
  earmark.py NEW --since OLD        what a repair did
  earmark.py FILE --view            the same as a page that looks and works like video editing software
  earmark.py FILE --repair          writes a repaired copy next to it and checks that one too. --plan only says what it would do
  earmark.py FOLDER or FILES        one line per file, and which one stands out
  earmark.py check | ab | captions | beats ...     single measurements as one line of JSON
  earmark.py selftest | setup | bundle DIR

From Python: r = earmark.review("x.mp4", {"for": "short"}); print(earmark.report(r))

Needs ffmpeg and numpy. Works without network, nothing leaves the machine. Next to this file: listen.py is the ear, needs.py holds the rules,
view.py draws, repair.py repairs."""
import sys, os, re, glob, json, time, types, shutil, subprocess, hashlib, tempfile, threading, importlib.util
from concurrent.futures import ThreadPoolExecutor

VERSION = "3.4"
HERE, WIN = os.path.dirname(os.path.realpath(__file__)), os.name == "nt"


class Stop(Exception):
    """It cannot go on, and why, in words for the person who asked."""


def home():
    """Where results and the private Python live. Where that cannot be written, as in many containers, a folder of this user in the temp folder serves."""
    me = os.getuid() if hasattr(os, "getuid") else None
    for h in (os.path.expanduser(os.environ.get("EARMARK_DIR") or os.environ.get("SENSES_DIR") or "~/.cache/earmark"), os.path.join(tempfile.gettempdir(), "earmark-%s" % me)):
        try:
            os.makedirs(h, mode=0o700, exist_ok=True)
            if os.access(h, os.W_OK) and me in (None, 0, os.stat(h).st_uid):                  # never a folder that somebody else put there
                return h
        except OSError:
            continue
    return tempfile.mkdtemp(prefix="earmark-")


HOME = home()


def pythons():
    """Every Python on this machine that could have numpy, the likely ones first."""
    h, note, exe = os.path.expanduser("~"), os.path.join(HOME, "python.txt"), (("Scripts", "python.exe"), ("python.exe",)) if WIN else (("bin", "python"),)
    yield os.environ.get("EARMARK_PYTHON")
    yield open(note).read().strip() if os.path.isfile(note) else None
    for d in [os.path.join(HOME, "venv"), os.environ.get("VIRTUAL_ENV"), os.environ.get("CONDA_PREFIX")]:
        for e in exe:
            yield d and os.path.join(d, *e)
    for v in range(15, 7, -1):
        yield shutil.which("python3.%d" % v)
    for p in ("python3", "python", "/usr/bin/python3", "/usr/local/bin/python3", "/opt/homebrew/bin/python3"):
        yield shutil.which(p)
    for d in [os.path.join(h, q) for q in (".venv", "miniconda3", "anaconda3", "miniforge3")] + sorted(glob.glob(os.path.join(h, "*", ".venv")) + glob.glob(os.path.join(h, "*", "venv"))):
        for e in exe:
            yield os.path.join(d, *e)


def with_numpy():
    """The first Python here that has numpy, or None."""
    seen = {sys.executable}
    for p in pythons():
        if p and p not in seen and os.path.isfile(p):
            seen.add(p)
            try:
                if subprocess.run([p, "-I", "-c", "import numpy; numpy.lib.stride_tricks.sliding_window_view"], capture_output=True, timeout=60).returncode == 0:
                    return p
            except (OSError, subprocess.TimeoutExpired):
                continue


def start_again():
    """This Python has no numpy. Start over with one that has, so that `python3 earmark.py` simply works."""
    p = None if os.environ.get("EARMARK_AGAIN") else with_numpy()
    if p:
        with open(os.path.join(HOME, "python.txt"), "w") as fh:
            fh.write(p)
        a, env = [p, "-I", os.path.realpath(__file__)] + sys.argv[1:], dict(os.environ, EARMARK_AGAIN="1")
        if WIN:
            sys.exit(subprocess.call(a, env=env))
        os.execve(p, a, env)
    sys.exit("earmark needs numpy and no Python here has it. Run once: %s %s setup   (a download of about 20 MB, into %s)" % (os.path.basename(sys.executable), os.path.realpath(__file__), os.path.join(HOME, "venv")))


def setup():
    """Gets what this machine lacks, numpy or ffmpeg, into a private Python in HOME. Nothing else on the machine is touched."""
    try:
        import numpy
        have = numpy.lib.stride_tricks.sliding_window_view and sys.executable
    except (ImportError, AttributeError):
        have = with_numpy()
    want = ([] if have else ["numpy"]) + ([] if tool("ffmpeg") else ["imageio-ffmpeg"])
    if want:
        v = os.path.join(HOME, "venv")
        py = os.path.join(v, *(("Scripts", "python.exe") if WIN else ("bin", "python")))
        for a in ([sys.executable, "-m", "venv", v], [py, "-m", "pip", "install", "-q", "--disable-pip-version-check"] + want):
            if subprocess.call(a):
                sys.exit("setup stopped. On Ubuntu, Debian or WSL this does the same: sudo apt install python3-numpy ffmpeg")
        TOOLS.clear()
        if not tool("ffmpeg"):
            sys.exit("numpy is ready, ffmpeg is still missing. " + NO_FFMPEG)
    print("Ready: %s. Now run: %s %s selftest" % (" and ".join("numpy" if q == "numpy" else "ffmpeg" for q in want) + " added" if want else "numpy and ffmpeg were here already", os.path.basename(sys.executable), os.path.realpath(__file__)))
    sys.exit(0)


TOOLS = {}
NO_FFMPEG = "Get it with: brew install ffmpeg (Mac), winget install ffmpeg (Windows), sudo apt install ffmpeg (Linux), or let earmark fetch a private copy: earmark.py setup"


def tool(name):
    """Full path of ffmpeg or ffprobe: from EARMARK_FFMPEG / EARMARK_FFPROBE, next to this file, on the PATH, from setup or the imageio-ffmpeg package,
    or where installers put it. None when it is nowhere. Only ffmpeg is a must."""
    if name not in TOOLS:
        end, own = ".exe" if WIN else "", os.environ.get("EARMARK_" + name.upper())
        near = [os.path.join(HERE, d, name + end) for d in ("", "bin")]
        if name == "ffprobe" and tool("ffmpeg"):      # the one that came with the same ffmpeg
            near.append(os.path.join(os.path.dirname(tool("ffmpeg")), name + end))
        packed = []
        if name == "ffmpeg":
            spec = importlib.util.find_spec("imageio_ffmpeg")
            packed = glob.glob(os.path.join(HOME, "venv", "**", "imageio_ffmpeg", "binaries", "ffmpeg*"), recursive=True) + (glob.glob(os.path.join(os.path.dirname(spec.origin), "binaries", "ffmpeg*")) if spec and spec.origin else [])
        usual = [os.path.join(d, name + end) for d in ("/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/snap/bin", r"C:\ffmpeg\bin", r"C:\Program Files\ffmpeg\bin")]
        TOOLS[name] = next((p for p in dict.fromkeys([own] + near + [shutil.which(name)] + packed + usual) if p and os.path.isfile(p) and runs(p)), None)
    return TOOLS[name]


def runs(p):
    """Is there, and starts: a build for another machine is there too. Asked once per build, a note in HOME keeps the answer."""
    try:
        st = os.stat(p)
        note = os.path.join(HOME, "runs-" + hashlib.sha1(("%s|%d|%d" % (p, st.st_size, st.st_mtime_ns)).encode()).hexdigest()[:12])
        if os.path.isfile(note):
            return True
        ok = subprocess.run([p, "-version"], capture_output=True, timeout=60, **({"creationflags": 0x08000000} if WIN else {})).returncode == 0
        if ok:
            open(note, "w").close()
        return ok
    except (OSError, subprocess.TimeoutExpired):
        return False


if __name__ == "__main__" and sys.argv[1:2] == ["setup"]:
    setup()
try:
    import numpy as np
    win_view = np.lib.stride_tricks.sliding_window_view
except (ImportError, AttributeError):                 # none, or one from before 2021
    if __name__ != "__main__":
        raise
    start_again()


def number(name, default):
    """A setting from the environment, by its new or its old name."""
    try:
        return float(os.environ.get("EARMARK_" + name) or os.environ.get("SENSES_" + name) or default)
    except ValueError:
        return default


SR, N, HOP = 22050, 1024, 512
FPS = SR / HOP                                        # analysis frames per second
LAT = -1.25                                           # a hit shows ~1.25 frames early in the flux (window lead)
PULSE = 0.15                                          # autocorrelation needed before calling it a beat
BEAT_MIN = 2.0                                        # on-beat energy over the average; a beatless bed scores ~1.2
HARD, SOFT = 0.30, 0.08                               # scene score of a hard cut, and of a dissolve or slide change
SMALL = "scale='if(gt(iw,ih),320,-2)':'if(gt(iw,ih),-2,320)':flags=area"                      # the picture as the checks see it: 320 pixels on its long side
EVERY = 6e10                                          # pixels worth reading one by one, about 16 minutes of 1080p. Above it, and above ten minutes, see glance()
TARGET = number("LUFS", -14.0)                        # loudness target of `check`. A review has its own, in needs.py
HOLD = number("HOLD_S", 3.0)                          # `check` lists a held frame shorter than this, and does not flag it
ALIGN = "aresample=async=1:first_pts=0"               # keep audio on the file's own timeline
GUESSED = "Estimating duration from bitrate"           # what ffmpeg says when the length in front is a guess, as for a bare .aac
MEDIA = tuple(".wav .mp3 .m4a .aac .flac .ogg .opus .oga .aif .aiff .wma .amr .caf .mp4 .mov .m4v .mkv .webm .avi .3gp .mpg .mpeg .m2ts .wmv".split())           # .ts and .mts are mostly TypeScript


def ffmpeg():
    if not tool("ffmpeg"):
        raise Stop("ffmpeg is not on this machine. " + NO_FFMPEG)
    return tool("ffmpeg")


def run(a):
    a = [ffmpeg(), "-nostdin"] + a[1:] if a[0] == "ffmpeg" else [tool(a[0])] + a[1:]
    p = subprocess.run(a, capture_output=True, **({"creationflags": 0x08000000} if WIN else {}))   # no black window on Windows
    return p.returncode, p.stdout, p.stderr.decode("utf-8", "replace")


class Beside(threading.Thread):
    """Runs a function while the rest goes on. get() waits for its answer, or for its error."""
    def __init__(self, fn, *a):
        super().__init__(daemon=True)
        self.job, self.out, self.err = (fn, a), None, None
        self.start()

    def run(self):
        try:
            self.out = self.job[0](*self.job[1])
        except BaseException as e:
            self.err = e

    def get(self):
        self.join()
        if self.err:
            raise self.err
        return self.out


def outdir(tag, *files):
    h = hashlib.sha1()
    for f in files:
        st = os.stat(f)
        h.update(f"{os.path.abspath(f)}|{st.st_size}|{st.st_mtime_ns}|".encode())
    stem = os.path.splitext(os.path.basename(files[0]))[0][:40]
    d = os.path.join(HOME, "out", f"{stem}-{tag}-{h.hexdigest()[:8]}")
    os.makedirs(d, exist_ok=True)
    return d


def probe(f):
    """Length, picture size, sound or not. Asks ffprobe, or reads it off ffmpeg itself when only that is there, as in most app bundles."""
    if not tool("ffprobe"):
        return probe_with_ffmpeg(f)
    rc, out, err = run(["ffprobe", "-v", "warning", "-print_format", "json", "-show_format", "-show_streams", f])
    if rc:
        raise Stop("this is not a sound or video file that ffmpeg can read: %s (%s)" % (os.path.basename(f), err.strip().splitlines()[-1][-160:] if err.strip() else "no reason given"))
    j = json.loads(out)
    v = next((s for s in j["streams"] if s["codec_type"] == "video"
              and not s.get("disposition", {}).get("attached_pic")), None)
    a = next((s for s in j["streams"] if s["codec_type"] == "audio"), None)
    d = {"dur": round(float(j["format"].get("duration") or max([float(s.get("duration") or 0) for s in j["streams"]] or [0])), 2), "video": bool(v), "audio": bool(a)}
    if a:
        d["channels"] = int(a.get("channels") or 2)
    if v:
        n, m = (v.get("avg_frame_rate") or "0/1").split("/")
        turn = [q.get("rotation", 0) for q in v.get("side_data_list", [])] + [float(v.get("tags", {}).get("rotate", 0))]
        d.update(codec=v.get("codec_name"), w=v["width"], h=v["height"], fps=round(float(n) / float(m), 2) if float(m) else 0, turned=any(int(q) % 180 for q in turn))
    return d if d["dur"] and GUESSED not in err else dict(d, dur=counted(f))


def probe_with_ffmpeg(f):
    err = run(["ffmpeg", "-hide_banner", "-i", f])[2]
    if "Duration:" not in err:
        raise Stop("this is not a sound or video file that ffmpeg can read: %s (%s)" % (os.path.basename(f), err.strip().splitlines()[-1][-160:] if err.strip() else "no reason given"))
    t, lines = re.search(r"Duration: (\d+):(\d\d):(\d\d\.\d+)", err), [q for q in err.splitlines() if re.match(r"\s*Stream #", q)]
    v, a = next((q for q in lines if ": Video:" in q and "attached pic" not in q), None), next((q for q in lines if ": Audio:" in q), None)
    d = {"dur": round(int(t.group(1)) * 3600 + int(t.group(2)) * 60 + float(t.group(3)), 2) if t and GUESSED not in err else counted(f), "video": bool(v), "audio": bool(a)}
    if a:                                             # "mono", "stereo", "5.1(side)", "1 channels"
        k = (re.search(r" Hz, ([\w.]+)", a) or [0, "stereo"])[1]
        d["channels"] = {"mono": 1, "stereo": 2}.get(k) or sum(int(q) for q in re.findall(r"\d+", k)) or 2
    if v:
        size, fps = re.search(r"[ ,](\d{2,5})x(\d{2,5})[ ,]", v + " "), re.search(r"([\d.]+) fps", v)
        turn = re.findall(r"rotat(?:e\s*:|ion of)\s*(-?[\d.]+)", err)
        d.update(codec=(re.search(r"Video: (\w+)", v) or [0, None])[1], w=int(size.group(1)), h=int(size.group(2)), fps=float(fps.group(1)) if fps else 0, turned=any(int(float(q)) % 180 for q in turn))
    return d


def counted(f):
    """Length of a file that does not say it, as a browser recording: run through it once."""
    t = re.findall(r"time=(\d+):(\d\d):(\d\d\.\d+)", run(["ffmpeg", "-hide_banner", "-i", f, "-map", "0", "-c", "copy", "-f", "null", "-"])[2])
    return round(int(t[-1][0]) * 3600 + int(t[-1][1]) * 60 + float(t[-1][2]), 2) if t else 0.0


def loudness(f, dur, noise=-40, src=None):
    rc, _, err = run(["ffmpeg", "-hide_banner", "-nostats", *(src or ["-i", f]), "-vn", "-af",
                      f"ebur128=peak=true,silencedetect=noise={noise}dB:d=0.35", "-f", "null", "-"])
    s = err[err.rfind("Summary:"):]

    def g(pat):
        m = re.search(pat, s)
        return float(m.group(1)) if m else None
    st = [float(x) for x in re.findall(r"silence_start: (-?[\d.]+)", err)]
    en = [float(x) for x in re.findall(r"silence_end: (-?[\d.]+)", err)] + [dur]
    sil = [(max(a, 0.0), b) for a, b in zip(st, en) if b - a >= 0.35]
    return {"lufs": g(r"I:\s+(-?[\d.]+) LUFS"), "lra": g(r"LRA:\s+(-?[\d.]+) LU"),
            "true_peak_db": g(r"Peak:\s+(-?[\d.]+) dBFS")}, sil


def pcm(f, src=None):
    rc, out, err = run(["ffmpeg", "-v", "error", *(src or ["-i", f]), "-vn", "-af", ALIGN,
                        "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"])
    x = np.frombuffer(out, dtype=np.float32)
    if x.size < SR // 2:
        raise Stop("no usable audio in " + f)
    return x


def feats(x):
    """One chunked STFT pass: onset flux (all bands + low band), frame rms, brightness, band balance."""
    win = np.hanning(N).astype(np.float32)
    fr = win_view(x, N)[::HOP]
    fq = np.fft.rfftfreq(N, 1 / SR)
    edges = [0, 300, 1000, 3000, 6000, SR]
    lb = np.geomspace(40, 10000, 25)                  # 24 log bands, so kicks count as much as hats
    M = ((fq[:, None] >= lb[None, :-1]) & (fq[:, None] < lb[None, 1:])).astype(np.float32)
    flux, low, rms, P, prev = [], [], [], np.zeros(len(fq)), None
    for i in range(0, len(fr), 4096):
        c = fr[i:i + 4096]
        S2 = np.abs(np.fft.rfft(c * win, axis=1)).astype(np.float32) ** 2
        L = np.log1p(S2 @ M)
        up = np.maximum(L - np.vstack([L[:1] if prev is None else prev, L[:-1]]), 0)
        flux.append(up.sum(1))
        low.append(up[:, :8].sum(1))                  # under ~250 Hz
        prev = L[-1:]
        rms.append(np.sqrt((c ** 2).mean(1)))
        P += S2.astype(np.float64).sum(0)
    flux, low = np.concatenate(flux), np.concatenate(low)
    flux /= flux.max() + 1e-9
    low /= low.max() + 1e-9
    tot = P.sum() + 1e-12
    bands = [round(float(10 * np.log10(P[(fq >= a) & (fq < b)].sum() / tot + 1e-12)), 1)
             for a, b in zip(edges, edges[1:])]
    absb = [float(10 * np.log10(P[(fq >= a) & (fq < b)].sum() / len(fr) + 1e-12)) for a, b in zip(edges, edges[1:])]
    return flux, low, np.concatenate(rms), round(float((P * fq).sum() / tot)), bands, absb


def onset_count(flux):
    loc = win_view(np.pad(flux, 21, mode="edge"), 43).mean(1)
    near = win_view(np.pad(flux, 3, mode="edge"), 7).max(1)
    return int(((flux >= near) & (flux > loc * 1.5 + 0.04)).sum())


def tempo(flux):
    k = np.hanning(9)
    f = np.convolve(flux, k / k.sum(), "same")        # widen peaks so off-grid tempos still line up
    f = f - f.mean()
    F = np.fft.rfft(f, 2 * len(f))
    ac = np.fft.irfft(F * np.conj(F))[:len(f)]
    lo, hi = int(FPS * 60 / 180), int(FPS * 60 / 60)  # 180..60 bpm
    if len(ac) <= hi + 2 or ac[0] <= 0:
        return None, 0.0
    seg = ac[lo:hi + 1]
    cand = [i for i in range(1, len(seg) - 1) if seg[i] >= seg[i - 1] and seg[i] >= seg[i + 1]
            and seg[i] >= 0.85 * seg.max()]           # fastest strong pulse wins (avoids half tempo)
    lag = lo + (cand[0] if cand else int(seg.argmax()))
    for mult in (4, 2):                               # sharpen with a longer lag
        c = lag * mult
        if c + 4 < len(ac):
            lag = (c - 4 + int(ac[c - 4:c + 5].argmax())) / mult
            break
    pulse = round(float(ac[int(round(lag))] / ac[0]), 2)
    return (round(60 * FPS / lag, 1) if pulse >= PULSE else None), pulse


def beat_grid(flux, low, bpm):
    """One beat grid for the whole track: seconds between beats, the first beat, and how much more happens on the
    beat than off it. tempo() alone calls a held chord a beat, because a smooth curve repeats at every lag."""
    if not bpm:
        return None
    k = np.hanning(7)
    g = np.convolve(low + 0.5 * flux, k / k.sum(), "same")
    p0, best, scores = FPS * 60 / bpm, (-1.0, 0.0, 0.0), []
    for p in p0 * np.linspace(0.99, 1.01, 81):        # bpm is rounded to 0.1; refit so a minute does not drift
        base = p * np.arange(int(len(g) / p))
        for phi in np.arange(0, p, 0.5):
            i = np.round(base + phi).astype(int)
            sc = float(g[i[i < len(g)]].mean())
            scores.append(sc)
            if sc > best[0]:
                best = (sc, p, phi)
    _, p, phi = best
    period = p / FPS
    return {"period": round(period, 5), "first": round(((phi - LAT) / FPS) % period, 3),
            "strength": round(best[0] / (float(np.mean(scores)) + 1e-9), 2)}


def pitch(x):
    """Median pitch from autocorrelation. Only meaningful on a voice-only track."""
    W = 2048
    fr = win_view(x, W)[::W]
    rms = np.sqrt((fr ** 2).mean(1))
    fr = fr[rms > max(0.005, 0.15 * float(rms.max()))]
    if len(fr) < 8:
        return None
    win = np.hanning(W).astype(np.float32)
    lo, hi = SR // 400, SR // 70                      # 400..70 Hz
    f0 = []
    for i in range(0, len(fr), 512):
        c = fr[i:i + 512]
        c = (c - c.mean(1, keepdims=True)) * win
        ac = np.fft.irfft(np.abs(np.fft.rfft(c, 2 * W, axis=1)) ** 2, axis=1)[:, :hi + 2]
        ac /= ac[:, :1] + 1e-12
        j = ac[:, lo:hi].argmax(1) + lo
        r = np.arange(len(c))
        a, b, d = ac[r, j - 1], ac[r, j], ac[r, j + 1]
        off = np.clip(0.5 * (a - d) / (a - 2 * b + d + 1e-12), -1, 1)
        f0.append((SR / (j + off))[b > 0.45])
    f0 = np.concatenate(f0)
    share = round(len(f0) / len(fr), 2)
    if share < 0.25:
        return {"pitched": share}
    return {"pitched": share, "f0_hz": round(float(np.median(f0)), 1),
            "f0_p10_p90": [round(float(np.percentile(f0, 10))), round(float(np.percentile(f0, 90)))]}


def audio(f, dur):
    L, sil = loudness(f, dur)
    x = pcm(f)
    flux, low, rms, cen, bands, _ = feats(x)
    bpm, pulse = tempo(flux)
    beat = beat_grid(flux, low, bpm)
    if beat and beat["strength"] < BEAT_MIN:          # a pulse in the maths, no beat to cut to
        bpm = None
    step = max(1, int(np.ceil(dur / 90)))             # energy curve, at most 90 points
    n = int(FPS * step)
    en = [int(round(20 * np.log10(float(np.sqrt((rms[i:i + n] ** 2).mean())) + 1e-6)))
          for i in range(0, len(rms), n)]
    d = dict(L, bright_hz=cen, bands_db=bands, bpm=bpm, pulse=pulse,
             onsets_per_s=round(onset_count(flux) / max(dur, 1e-6), 2), energy_step_s=step, energy_db=en,
             peak_at=round(float(np.abs(x).argmax()) / SR, 2),
             silences=[[round(a, 2), round(b, 2)] for a, b in sorted(sil, key=lambda s: s[0] - s[1])[:8]])
    if beat:
        d["beat"] = beat
    p = pitch(x)
    if p:
        d["pitch"] = p
    return d, low + 0.5 * flux


def video(f, dur, more="[y]nullsink", maps=(), src=None):
    """One pass over the video: hard cuts, black, held frames, dissolves, and the picture at 48 x 48 six times a second. Decoding is
    the slow part, so whatever else is wanted is made in the same pass: more reads the 320-pixel picture from [y], maps says where it goes.
    Black means black: one word of white text on a dark design (0.05% of the picture) is enough not to be."""
    fc = (f"[0:v]{SMALL},split=3[x][z][y];[z]fps=6,scale=48:48,format=gray[move];[x]blackdetect=d=0.2:pix_th=0.10:pic_th=0.9995,"
          f"select='gt(scene,{SOFT})+eq(n,0)',metadata=print[cuts];{more}")               # the first frame always passes: since version 7 ffmpeg fails when nothing does
    rc, out, err = run(["ffmpeg", "-hide_banner", "-nostats", "-skip_loop_filter", "noref", *(src or ["-i", f]), "-filter_complex", fc, "-map", "[cuts]", "-f", "null", "-", "-map", "[move]", "-f", "rawvideo", "pipe:1", *maps])
    if rc and maps:                                   # the extra could not be made (no font, say): the cuts still matter
        raise RuntimeError(err.strip()[-200:])
    seen = []                                         # (seconds, scene score) of every frame that changed enough
    for m in re.finditer(r"pts_time:\s*([\d.]+)(.*?)(?=pts_time:|\Z)", err, re.S):
        sc = re.search(r"lavfi\.scene_score=([\d.]+)", m.group(2))
        if sc and float(sc.group(1)) > SOFT:
            seen.append((float(m.group(1)), float(sc.group(1))))
    cuts = [round(t, 2) for t, sc in seen if sc > HARD]
    soft, group = [], []                              # a dissolve is many frames in a row: one change, at its peak
    for t, sc in seen + [(float("inf"), 0.0)]:
        if group and t - group[-1][0] > 0.5:
            top = max(group, key=lambda v: v[1])
            if top[1] <= HARD and all(abs(top[0] - c) > 0.5 for c in cuts):
                soft.append(round(top[0], 2))
            group = []
        group.append((t, sc))
    black = [[round(float(a), 2), round(float(b), 2)]
             for a, b in re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", err)]
    move = np.abs(np.diff(np.frombuffer(out[:len(out) // 2304 * 2304], np.uint8).reshape(-1, 2304).astype(np.float32), axis=0))
    still = np.r_[False, move.max(1) < 5, False] if len(move) else np.zeros(2, bool)             # not one of 2304 cells changes. A talking mouth or a new word is not a frozen picture
    freeze = [[round(float(a) / 6, 2), round(min(dur, float(b + 1) / 6), 2)] for a, b in zip(np.flatnonzero(~still[:-1] & still[1:]), np.flatnonzero(still[:-1] & ~still[1:])) if b - a >= 6]
    return cuts, black, freeze, soft, np.minimum(move.mean(1), 25)


def sync(cuts, grid, bpm):
    """Do hard cuts land on the beat? Fits the beat locally around each cut, so tempo drift is harmless."""
    if not cuts:
        return None
    if not bpm:
        return {"note": "no steady beat found, cut-to-beat check skipped"}
    P = FPS * 60 / bpm                                # beat period in frames
    k = np.hanning(7)
    g = np.convolve(grid, k / k.sum(), "same")
    phis, beats, tol, off = np.arange(0, P, 0.25), np.arange(-4, 5), 0.05, []
    for c in cuts:
        sc = []
        for phi in phis:
            i = np.round(c * FPS + LAT + phi + P * beats).astype(int)
            i = i[(i >= 0) & (i < len(g))]
            sc.append(g[i].mean() if len(i) else 0)
        phi = phis[int(np.argmax(sc))]
        off.append((c, -(phi if phi <= P / 2 else phi - P) / FPS))    # cut minus nearest beat, seconds
    o = np.array([x[1] for x in off])
    half = 30 / bpm
    return {"cuts_on_beat": f"{int((np.abs(o) <= tol).sum())}/{len(cuts)}",
            "cuts_on_half_beat": int((np.abs(np.abs(o) - half) <= tol).sum()),
            "by_chance": f"{round(200 * tol * bpm / 60)}%",
            "median_cut_minus_beat_ms": int(round(float(np.median(o)) * 1000)),
            "off_cuts_ms": [[c, int(round(x * 1000))] for c, x in sorted(off, key=lambda v: -abs(v[1]))
                            if abs(x) > tol and abs(abs(x) - half) > tol][:6]}


def watch(f, p, out):
    """The video's cuts, black, freezes and dissolves, and one image: 12 time-stamped frames over waveform over spectrogram,
    one shared time axis. Both from a single pass. Returns them and whether the image was made."""
    Wd, n = 1536, 12
    stamp = "drawtext=text='%{pts\\:hms}':fontsize=13:fontcolor=white:box=1:boxcolor=black@0.6:x=3:y=3,"
    for use in (stamp, ""):                           # retry without time stamps if no font is available
        fc = f"[y]fps={n / max(p['dur'], 0.1):.5f},scale={Wd // n}:-2,{use}tile={n}x1,format=rgb24[v]"
        if p["audio"]:
            fc += (f";[0:a]{ALIGN},aformat=channel_layouts=mono,asplit[a1][a2];"
                   f"[a1]showwavespic=s={Wd}x140:colors=white,format=rgb24[w];"
                   f"[a2]showspectrumpic=s={Wd}x260:legend=0:stop=10000,format=rgb24[s];"
                   f"[v][w][s]vstack=inputs=3[o]")
        else:
            fc = fc.replace("[v]", "[o]")
        try:
            return video(f, p["dur"], fc, ["-map", "[o]", "-frames:v", "1", "-q:v", "3", "-y", out]), True
        except RuntimeError:
            continue
    return video(f, p["dur"]), False


def strip(f, out):
    """One image of a sound file: spectrogram with time and frequency axes."""
    fc = f"[0:a]{ALIGN},aformat=channel_layouts=mono,showspectrumpic=s=1280x360:legend=1:stop=10000[o]"
    return run(["ffmpeg", "-y", "-v", "error", "-i", f, "-filter_complex", fc, "-map", "[o]", "-frames:v", "1", "-q:v", "3", out])[0] == 0


def flags_for(d):
    fl, hear, a, dur = [], [], d.get("audio"), d["dur"]
    if a:
        if a["lufs"] is not None and abs(a["lufs"] - TARGET) > 2:
            fl.append(f"LOUDNESS {a['lufs']} LUFS vs target {TARGET}")
        if a["true_peak_db"] is not None and a["true_peak_db"] > -1:
            fl.append(f"PEAK {a['true_peak_db']} dBTP, clip risk")
            hear.append([a["peak_at"], "loudest peak, check distortion"])
        for s, e in a["silences"]:
            if s > 0.5 and e < dur - 0.5 and e - s >= 0.8:
                fl.append(f"SILENCE {round(e - s, 2)}s at {s}")
                hear.append([s, "dead air"])
        en, st = a["energy_db"], a["energy_step_s"]
        j = [(abs(en[i + 1] - en[i]), i) for i in range(len(en) - 1)]
        if j and max(j)[0] >= 12:
            fl.append(f"LEVEL JUMP {max(j)[0]} dB at {(max(j)[1] + 1) * st}s")
            hear.append([(max(j)[1] + 1) * st, "sudden level change"])
    for s, e in d.get("black", []):
        if s > 0.3 and e < dur - 0.3:
            fl.append(f"BLACK {round(e - s, 2)}s at {s}")
    for s, e in d.get("freeze", []):
        if e - s >= HOLD:                             # short holds (slides, end cards) are normal
            fl.append(f"FREEZE {round(e - s, 2)}s at {s}")
    sy = d.get("sync")
    if sy and sy.get("off_cuts_ms"):
        m, n = sy["median_cut_minus_beat_ms"], len(sy["off_cuts_ms"])
        if n >= 3 and abs(m) > 50 and n >= 0.6 * d["n_cuts"]:
            fl.append(f"MUSIC OFFSET: cuts sit {abs(m)} ms {'after' if m > 0 else 'before'} the beat, "
                      f"slide the music {abs(m)} ms {'later' if m > 0 else 'earlier'}")
        else:
            fl.append(f"{n} CUTS OFF BEAT (see sync)")
        hear.append([sy["off_cuts_ms"][0][0], "cut vs beat"])
    seen, out = [], []
    for t, why in hear:                               # one listening spot per moment
        if all(abs(t - u) > 1.5 for u in seen):
            seen.append(t)
            out.append([t, why])
    return fl, out[:4]


def check(f, ss=None, t=None):
    src = f
    if ss is not None or t is not None:               # zoom: analyse a window, times count from its start
        ss, t = float(ss or 0), float(t or 10)
        f = os.path.join(outdir(f"win{ss:g}-{t:g}", src), "win.mp4" if probe(src)["video"] else "win.wav")
        if not os.path.isfile(f):
            enc = ["-vf", "scale=-2:480", "-preset", "ultrafast", "-crf", "28"] if f.endswith(".mp4") else []
            rc, _, err = run(["ffmpeg", "-y", "-v", "error", "-ss", str(ss), "-t", str(t), "-i", src] + enc + [f])
            if rc:
                raise Stop("window cut failed: " + err.strip()[-200:])
    p = probe(f)
    od = outdir("check", f)
    d = {"file": os.path.basename(src), "dur": p["dur"]}
    if ss is not None:
        d["window_from_s"] = ss
    if p["video"]:
        d["frame"] = f"{p['w']}x{p['h']}@{p['fps']}"
    grid, img, made = None, os.path.join(od, "strip.jpg"), False
    seen = Beside(watch, f, p, img) if p["video"] else None                 # the picture is read while the sound is measured
    if p["audio"]:
        d["audio"], grid = audio(f, p["dur"])
    if p["video"]:
        (cuts, d["black"], d["freeze"], soft, _), made = seen.get()
        d["n_cuts"], d["cuts"], d["soft_cuts"] = len(cuts), cuts[:40], soft[:40]
        if grid is not None:
            d["sync"] = sync(cuts, grid, d["audio"]["bpm"])
    if made or not p["video"] and strip(f, img):
        d["image"] = img
        if p["video"]:
            d["image_col_s"] = round(p["dur"] / 12, 2)
    d["flags"], d["hear_at"] = flags_for(d)
    return d, od


def ab(fa, fb):
    """Compare two takes of the same audio: plain vs shaped, before vs after."""
    od = outdir("ab", fa, fb)
    res, env, absb = {}, [], []
    for key, f in (("a", fa), ("b", fb)):
        p = probe(f)
        L, _ = loudness(f, p["dur"])
        x = pcm(f)
        flux, low, rms, cen, bands, ab_ = feats(x)
        absb.append(ab_)
        n = int(FPS / 10) or 1
        env.append(np.array([rms[i:i + n].mean() for i in range(0, len(rms) - n, n)]))
        res[key] = dict(file=os.path.basename(f), dur=p["dur"], **L, bright_hz=cen, bands_db=bands, pitch=pitch(x))
    A, B = res["a"], res["b"]
    m = min(len(env[0]), len(env[1]))
    diff = {"dur_pct": round((B["dur"] / A["dur"] - 1) * 100, 2) if A["dur"] else None,
            "lufs": round(B["lufs"] - A["lufs"], 1) if None not in (A["lufs"], B["lufs"]) else None,
            "bright_pct": round((B["bright_hz"] / max(A["bright_hz"], 1) - 1) * 100, 1),
            "bands_db": [round(b - a, 1) for a, b in zip(A["bands_db"], B["bands_db"])],
            "bands_abs_db": [round(b - a, 1) for a, b in zip(absb[0], absb[1])],
            "timing_match": round(float(np.corrcoef(env[0][:m], env[1][:m])[0, 1]), 2) if m > 10 else None}
    va, vb = A.get("pitch") or {}, B.get("pitch") or {}
    if "f0_hz" in va and "f0_hz" in vb:
        diff["pitch_semitones"] = round(float(12 * np.log2(vb["f0_hz"] / va["f0_hz"])), 2)
    fl = []
    if diff["dur_pct"] is not None and abs(diff["dur_pct"]) > 1.5:
        fl.append(f"DURATION {diff['dur_pct']}%: captions and lip timing will drift")
    if diff["timing_match"] is not None and diff["timing_match"] < 0.85:
        fl.append(f"TIMING changed (match {diff['timing_match']})")
    if abs(diff.get("pitch_semitones") or 0) > 4:
        fl.append(f"PITCH {diff['pitch_semitones']} st: large shift, likely unnatural")
    if diff["lufs"] is not None and abs(diff["lufs"]) > 1.5:
        fl.append(f"LOUDNESS {diff['lufs']} LU: match levels before judging by ear")
    if B["true_peak_db"] is not None and B["true_peak_db"] > -1:
        fl.append(f"PEAK {B['true_peak_db']} dBTP in b, clip risk")
    d = {"a": A, "b": B, "b_minus_a": diff, "flags": fl}
    img = os.path.join(od, "ab.jpg")
    one = "aformat=channel_layouts=mono,showspectrumpic=s=1536x240:legend=0:stop=8000,format=rgb24"
    fc = f"[0:a]{ALIGN},{one}[a];[1:a]{ALIGN},{one}[b];[a][b]vstack=inputs=2[o]"
    if run(["ffmpeg", "-y", "-v", "error", "-i", fa, "-i", fb, "-filter_complex", fc, "-map", "[o]",
            "-frames:v", "1", "-q:v", "3", img])[0] == 0:
        d["image"], d["image_note"] = img, "top=a bottom=b, 0-8 kHz, each stretched to full width"
    return d, od


def captions(media, sub, repair=None):
    """Do caption cues sit on speech? Run on the voice track, not the music mix. repair: True, a new file name or a folder ending in a slash. Then the lines
    are written again, moved onto the voice and shown long enough to read. The captions given stay."""
    p = probe(media)
    od = outdir("cap", media, sub)
    # A recording with room noise never drops under a fixed -40 dB, so the bar sits just above its own quiet moments.
    pk = np.abs(win_view(pcm(media), N)[::HOP]).max(1)
    floor = 20 * np.log10(float(np.percentile(pk, 5)) + 1e-9)
    noise = int(round(min(-30, max(-40, floor + 6))))
    _, sil = loudness(media, p["dur"], noise)
    with open(sub, encoding="utf-8-sig", errors="replace") as fh:
        cues = [(a, b) for a, b, _ in cues_of(fh.read())]
    edges = [0.0] + [v for s in sorted(sil) for v in s] + [p["dur"]]
    speech = [(a, b) for a, b in zip(edges[0::2], edges[1::2]) if b - a > 0.15]
    quiet = [round(s, 2) for s, e in cues
             if e > s and sum(max(0, min(e, b) - max(s, a)) for a, b in speech) / (e - s) < 0.3]
    bare = []
    for a, b in speech:                               # speech with no caption on screen
        gap = (b - a) - sum(max(0, min(b, e) - max(a, s)) for s, e in cues)
        if gap >= 0.5:
            bare.append([round(a, 2), round(gap, 2)])
    seg = np.array([a for a, b in speech])
    lag = [float(s - seg[np.abs(seg - s).argmin()]) for s, e in cues if len(seg)]
    lag = [x for x in lag if abs(x) <= 1.5]           # only cues that begin near a speech start
    med = int(round(float(np.median(lag)) * 1000)) if len(lag) >= 3 else None
    d = {"cues": len(cues), "speech_segments": len(speech), "dur": p["dur"],
         "noise_floor_db": round(floor, 1), "silence_under_db": noise,
         "last_cue_end": round(cues[-1][1], 2) if cues else None, "cues_over_silence": quiet[:10],
         "speech_without_caption": sorted(bare, key=lambda v: -v[1])[:10], "cue_lag_median_ms": med}
    d["flags"] = ([f"{len(quiet)} cues over silence"] if quiet else []) + \
                 ([f"{round(sum(v[1] for v in bare), 1)}s of speech with no caption, {len(bare)} spots"] if bare else []) + \
                 ([f"captions {abs(med)} ms {'late' if med > 0 else 'early'} overall"] if med is not None and abs(med) > 150 else []) + \
                 (["cues run past the media end"] if cues and cues[-1][1] > p["dur"] + 0.2 else [])
    m, talk = part("words"), (review(media, {"for": "take"}).get("voice") or {}).get("phrases") or speech               # the speech detector knows a voice from a noise, the level alone does not
    lines, d["fix"], off, d["word_by_word"] = m.captions(types.SimpleNamespace(**globals()), media, sub, talk, p["dur"])
    d["offset_ms"] = int(round(off * 1000))
    if repair:
        if not d["fix"]:
            d["repaired"] = None                      # nothing to move: no file
        else:
            name, ext = os.path.splitext(os.path.basename(sub))
            to = repair if isinstance(repair, str) and not repair.endswith(("/", os.sep)) and not os.path.isdir(repair) else os.path.join(repair if isinstance(repair, str) else os.path.dirname(os.path.abspath(sub)), name + "-retimed" + (ext if ext.lower() in (".srt", ".vtt") else ".srt"))
            if not to.lower().endswith((".srt", ".vtt")):
                raise Stop("captions can be written as .srt or .vtt, not as " + os.path.basename(to))
            ours = os.path.join(outdir("retimed", sub), "last.json")
            stamp = lambda q: "%s|%d|%d" % (os.path.abspath(q), os.stat(q).st_size, os.stat(q).st_mtime_ns)
            mine = lambda q: os.path.isfile(ours) and stamp(q) in json.load(open(ours, encoding="utf-8"))
            if os.path.exists(to) and not mine(to):     # what lies there stays, unless an earlier run wrote it
                if isinstance(repair, str) and os.path.abspath(repair) == os.path.abspath(to):
                    raise Stop("%s is there already, and nothing is written over. Take another name" % to)
                to = part("repair").free(to)
            os.makedirs(os.path.dirname(os.path.abspath(to)), exist_ok=True)
            d["repaired"] = m.written(to, m.retimed(lines, talk, p["dur"], off, d["word_by_word"]))
            save(ours, json.dumps([stamp(to)]))
            d["now"] = [q["id"] for q in captions(media, to)[0]["fix"]]
    return d, od


def words(voice, script, heard=None, write=None):
    """A script and a voice. heard: what a speech-to-text program wrote down (JSON, SRT, VTT or text). Then the script is compared with it: words that are
    missing, added or other, each with its second. write: a caption file (.srt, .vtt) or a word list (.json) to make from the script alone, each word placed on
    the voice by its syllables and the pauses, with no program that knows the language. script: a text, or a file that holds it. Returns a dict."""
    m, E = part("words"), types.SimpleNamespace(**globals())
    if not os.path.isfile(voice):
        raise Stop("not found: " + voice)
    if os.path.isfile(script):
        with open(script, encoding="utf-8-sig", errors="replace") as fh:
            script = " ".join(q[2] for q in cues_of(fh.read())) if script.lower().endswith((".srt", ".vtt")) else fh.read()
    if not m.words_of(script):
        raise Stop("there are no words in the script")
    R = review(voice, {"for": "take"})
    talk = (R.get("voice") or {}).get("phrases") or []
    if not talk:
        raise Stop("no voice found in %s" % os.path.basename(voice))
    out = dict(file=R["file"], dur=R["dur"], sentences=len(talk))
    if heard:
        out.update(m.compare(E, script, m.heard_of(E, heard, R["dur"])))
    if write or not heard:
        timed = m.timer(talk, script)
        out["words"] = [[a, b, w] for a, b, w, _ in timed]
        out["lines"] = m.lines_of(timed)
        said = sum(b - a for a, b in talk)
        out["pace"] = round(sum(m.syllables(w) for w in m.words_of(script)) / said, 2)                # syllables a second: people say four to seven
        if not 2 < out["pace"] < 9:
            out["note"] = "The script does not fit this voice: %s. The times are a guess" % ("that is more than anybody says in this time, so something in it is not spoken" if out["pace"] >= 9 else "the voice says more than is written here")
    if write:
        if not write.lower().endswith((".srt", ".vtt", ".json")):
            raise Stop("--write wants a .srt, .vtt or .json file, not " + os.path.basename(write))
        if os.path.exists(write):
            raise Stop("%s is there already, and nothing is written over. Take another name" % write)
        os.makedirs(os.path.dirname(os.path.abspath(write)), exist_ok=True)
        if write.lower().endswith(".json"):
            save(write, json.dumps([dict(start=a, end=b, word=w) for a, b, w in out["words"]], ensure_ascii=False))
        else:
            m.written(write, out["lines"])
        out["written"] = write
    return out


def cues_of(text):
    """The lines of SRT or VTT captions: [[from, to, text], ...]"""
    sec = lambda h, m, s, ms: int(h or 0) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000
    at, out = list(re.finditer(r"(?:(\d+):)?(\d\d):(\d\d)[,.](\d{3})\s*-->\s*(?:(\d+):)?(\d\d):(\d\d)[,.](\d{3})[^\n]*", text)), []
    for m, after in zip(at, at[1:] + [None]):
        body = text[m.end():after.start() if after else len(text)].strip("\n").split("\n\n")[0]                # up to the empty line: the number of the next one is no text
        out.append([sec(*m.groups()[:4]), sec(*m.groups()[4:]), " ".join(re.sub(r"<[^>]*>|\{[^}]*\}", "", body).split())])
    return out


def timed(o):
    """Every text with a start and an end in the JSON of a speech-to-text program, whichever wrote it. Single words where there are any, else lines."""
    if isinstance(o, list):
        return [r for q in o for r in timed(q)]
    if not isinstance(o, dict):
        return []
    inner = max((timed(q) for q in o.values() if isinstance(q, (list, dict))), key=len, default=[])
    if inner:
        return inner
    low = {re.sub(r"[^a-z]", "", k.lower()): v for k, v in o.items()}

    def second(*names):
        for n in names:
            for k, by in ((n, 1), (n + "s", 1), (n + "time", 1), (n + "ms", 1000)):
                try:
                    return float(str(low[k]).rstrip("s")) / by
                except (KeyError, ValueError):
                    pass
    a, b, w = second("start", "from", "begin", "offset"), second("end", "to", "stop"), next((low[k] for k in ("punctuatedword", "word", "text", "value", "content") if isinstance(low.get(k), str)), "")
    return [[a, b, w.strip()]] if a is not None and b is not None and w.strip() else []


def transcript(f, dur, given=None, talk=()):
    """What is said, word by word: [[from, to, word], ...]. From the file given, or from captions lying next to the film under its name or as
    captions.srt, when their times fit this film. Nothing found is no fault."""
    stem, here = os.path.splitext(f)[0], os.path.dirname(f)
    for p in [given] if given else [stem + q for q in (".words.json", ".srt", ".vtt", ".json")] + [os.path.join(here, q) for q in ("captions.srt", "captions.vtt", "subtitles.srt")]:
        if not os.path.isfile(p):
            if given:
                raise Stop("not found: " + p)
            continue
        try:
            with open(p, encoding="utf-8-sig", errors="replace") as fh:
                rows = timed(json.load(fh)) if p.lower().endswith(".json") else cues_of(fh.read())
        except ValueError:
            rows = []
        rows = sorted(r for r in rows if r[2] and r[1] >= r[0])
        if rows and rows[-1][1] > 3 * dur + 5:        # some programs count in thousandths without saying so
            rows = [[a / 1000, b / 1000, w] for a, b, w in rows]
        over = sum(max(0, min(b, d) - max(a, c)) for a, b, _ in rows for c, d in talk if d > a and c < b)
        fits = rows and rows[-1][1] <= dur + 2 and (not talk or over >= .4 * min(sum(b - a for a, b, _ in rows), sum(d - c for c, d in talk)))
        if given and not fits:
            raise Stop("no words in %s that fit this file: SRT, VTT, or JSON with a start, an end and a text for each word or line" % os.path.basename(p))
        if fits:
            out = []
            for a, b, line in rows:                   # a line becomes words, each as long as it is written
                parts, n, k = line.split(), len(line) + 1, 0
                for w in parts:
                    out.append([round(a + (b - a) * k / n, 3), round(a + (b - a) * (k + len(w)) / n, 3), w])
                    k += len(w) + 1
            return out
    return []


def beats(music, vid=None):
    """Where the beats of a music track fall and, with a video, where its picture changes (hard and soft)."""
    x = pcm(music)
    flux, low = feats(x)[:2]
    bpm, pulse = tempo(flux)
    beat = beat_grid(flux, low, bpm)
    d = {"bpm": bpm if beat and beat["strength"] >= BEAT_MIN else None, "pulse": pulse, **(beat or {}),
         "duration": round(len(x) / SR, 3), "cuts": [], "soft_cuts": []}
    if vid:
        d["cuts"], _, _, d["soft_cuts"], _ = video(vid, probe(vid)["dur"])
    return d, outdir("beats", music, *([vid] if vid else []))


def part(name):
    """listen.py or needs.py from this folder. Loaded by path, because python -I does not look here, and so that no other module of that name gets in."""
    key = "earmark_part_" + name
    if key not in sys.modules:
        p = os.path.join(HERE, name + ".py")
        if not os.path.isfile(p):
            raise Stop("%s.py is missing next to earmark.py: copy the whole folder, not one file" % name)
        spec = importlib.util.spec_from_file_location(key, p)
        sys.modules[key] = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sys.modules[key])
    if name == "needs":
        sys.modules[key].Wrong = Stop                 # one kind of error for whoever calls
    return sys.modules[key]


def packets(f, src):
    """Every stored picture by its size, without decoding one: seconds, bytes, is it a key frame. In the order they are shown."""
    tick, rows = 1.0, []
    for q in run(["ffmpeg", "-v", "error", *src, "-map", "0:v:0", "-c", "copy", "-f", "framecrc", "-"])[1].decode("ascii", "replace").splitlines():
        if q.startswith("#tb"):
            a, b = q.split(":")[1].split("/")
            tick = int(a) / int(b)
        elif q[:1].isdigit():
            c = q.split(",")
            rows.append((int(c[2] if int(c[2]) > -2 ** 62 else c[1]) * tick, int(c[4]), "F=" not in q))
    t, size, key = np.array(sorted(rows) or np.zeros((0, 3))).T
    return t, size, key > 0


def runs_of(yes):
    """Where a row of yes and no says yes: [(first, last), ...]"""
    d = np.diff(np.r_[0, np.asarray(yes, int), 0])
    return list(zip(np.flatnonzero(d > 0), np.flatnonzero(d < 0) - 1))


def glance(f, src, dur, raw, film, codec=None):
    """A long or very large video by its key frames, the whole pictures that a video file holds every few seconds: about twenty times faster than every
    frame. What happens between two of them shows in the sizes: a black picture takes almost no bytes, so those places are read frame by frame."""
    fc = (f"[0:v]select='isnan(prev_selected_t)+gte(t-prev_selected_t,0.5)',{SMALL},select='gte(scene,0)',metadata=print,split[a][b];"
          f"[a]scale=96:96:flags=area,format=gray,setpts=N/25/TB,fps=25[small];[b]{film}[film]")
    a, kw, quiet, first = ["-discard", "nokey", "-skip_frame", "nokey", *src], {}, {"creationflags": 0x08000000} if WIN else {}, None
    if codec in ("vp8", "vp9"):                       # whose decoder cannot skip: a first ffmpeg hands over nothing but key frames
        first = subprocess.Popen([ffmpeg(), "-nostdin", "-v", "error", *src, "-map", "0:v:0", "-c", "copy", "-bsf:v", "noise=drop='not(key)'", "-f", "nut", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **quiet)
        a, kw = ["-f", "nut", "-i", "-"], {"stdin": first.stdout}
    p = subprocess.run([ffmpeg(), "-nostdin", "-hide_banner", "-nostats", *a, "-filter_complex", fc, "-map", "[small]", "-f", "rawvideo", "pipe:1", "-map", "[film]", "-f", "rawvideo", "-y", raw], stderr=subprocess.PIPE, stdout=subprocess.PIPE, **kw, **quiet)
    if first:                                        # let go of the pipe, so that the first one ends when the second gave up
        first.stdout.close()
        first.wait()
    err = p.stderr.decode("utf-8", "replace")
    G, at = np.frombuffer(p.stdout[:len(p.stdout) // 9216 * 9216], np.uint8).reshape(-1, 96, 96), np.array([float(q) for q in re.findall(r"pts_time:\s*(-?[\d.]+)", err)])
    n = min(len(G), len(at))
    if not n:
        raise RuntimeError(err.strip()[-200:] or "no picture in it")
    G, at, (t, size, key) = G[:n], at[:n], packets(f, src)
    change = np.abs(np.diff(G.astype(np.float32), axis=0)).mean((1, 2)) / 255
    same = np.abs(np.diff(G.reshape(n, 48, 2, 48, 2).mean((2, 4)), axis=0)).max((1, 2)) < 5 if n > 1 else []
    edge, few, big = np.r_[0.0, at, dur], np.zeros(len(t), bool), t
    near = [(edge[i], edge[j + 2]) for i, j in runs_of((G <= 25).mean((1, 2)) >= .9995)]         # black key frames: from the one before them to the one after them
    if (~key).any():
        most = win_view(np.pad(size, 2, mode="edge"), 5).max(1)                                  # the biggest of five in a row: many encoders store every second picture small
        twin = np.r_[False, np.abs(np.diff(size)) <= 2]                                          # a steady bit rate fills empty pictures up to one and the same size
        few, big = (most <= max(1.5 * np.percentile(size[~key], 1) + 30, .08 * np.median(most))) | twin | np.r_[twin[1:], False], t[key | (size > .5 * np.percentile(size[~key], 75))]
    near += sorted(((t[i], t[j]) for i, j in runs_of(few) if t[j] - t[i] >= .1 and key[i:j + 1].sum() < 2), key=lambda q: q[0] - q[1])              # longer ones hold two key frames, which have told already
    todo, left, joined = [], 180.0, []                # at most three minutes frame by frame, the likeliest places first
    for a, b in near:
        a, b = max(0.0, float(a) - .5), min(dur, float(b) + .5)
        if b - a <= left:
            left -= b - a
            todo.append([a, b])
    for a, b in sorted(todo):
        if joined and a <= joined[-1][1] + 1:
            joined[-1][1] = max(b, joined[-1][1])
        else:
            joined.append([a, b])
    ss, rest = float(src[src.index("-ss") + 1]) if "-ss" in src else 0.0, src[src.index("-i"):]
    with ThreadPoolExecutor(3) as some:
        got = list(some.map(lambda q: video(f, q[1] - q[0], src=["-ss", "%.3f" % (ss + q[0]), "-t", "%.3f" % (q[1] - q[0])] + rest), joined))
    back = lambda k: [[a + x, a + y] for (a, _), g in zip(joined, got) for x, y in g[k]]
    held, still = back(2), []
    for i, j in runs_of(same):                        # held from before its first key frame to after its last one: as far as nothing big was stored
        a, b = np.searchsorted(big, at[i] - .01) - 1, np.searchsorted(big, at[j + 1] + .01)
        held.append([big[a] if a >= 0 else 0.0, big[b] if b < len(big) else dur])
    for a, b in sorted(held):
        if still and a <= still[-1][1] + .2:
            still[-1][1] = max(b, still[-1][1])
        else:
            still.append([a, b])
    tidy = lambda rows: [[round(float(a), 2), round(float(b), 2)] for a, b in rows]
    return [], [round(float(q), 2) for q in at[1:][change > SOFT]], tidy(back(1)), tidy(still), round(dur / n, 1)


def look(f, p, od, src, dur, every=False):
    """All that is wanted from the picture, in one pass. film: 12 small frames in a row, for the map. move: how much changes, per second.
    Long and very large videos are read by their key frames, unless every frame is asked for."""
    w, h = (p["h"], p["w"]) if p["turned"] else (p["w"], p["h"])
    a, b, raw = 110, max(2, min(170, int(110 * h / max(w, 1))) // 2 * 2), os.path.join(od, "film-%d-%d.raw" % (os.getpid(), threading.get_ident()))
    film, d, keys = f"fps={12 / max(dur, .1):.6f},scale={a}:{b}:force_original_aspect_ratio=increase,crop={a}:{b},format=rgb24", (), {}
    try:
        if not every and (dur > part("listen").MAX_S + 5 or w * h * (p["fps"] or 30) * dur > EVERY):
            try:
                cuts, soft, black, still, keys["key_frame_every_s"] = glance(f, src, dur, raw, film, p.get("codec"))
            except RuntimeError:                      # an ffmpeg before 5 cannot pick the key frames out of a VP9 file: then every frame after all
                every = True
        else:
            every = True
        if every:
            cuts, black, still, soft, d = video(f, dur, f"[y]{film}[film]", ["-map", "[film]", "-f", "rawvideo", "-y", raw], src)
    except RuntimeError as e:
        raise Stop("ffmpeg cannot read the picture of %s: %s. For the sound alone, hand over the sound as a file of its own" % (os.path.basename(f), str(e).strip().splitlines()[-1][-160:] if str(e).strip() else "no reason given"))
    z = np.fromfile(raw, np.uint8)
    os.remove(raw)
    z = z[:len(z) // (a * b * 3) * a * b * 3].reshape(-1, b, a, 3)[:12]
    return dict(cuts=cuts, soft=soft, film=np.concatenate(list(z), 1) if len(z) else None, move=np.array([c.mean() for c in np.array_split(d, max(2, len(d) // 6))]) if len(d) >= 24 else None,
                facts=dict(black=black, still=still, still_share=round(sum(y - x for x, y in still) / max(dur, .1), 2), frame="%dx%d" % (w, h), fps=p["fps"], **keys))


def kept(f, **opt):
    """Where the readings of this file are kept: one place per file, version and way of reading."""
    key = json.dumps([VERSION, sorted((k, str(v)) for k, v in opt.items() if v), os.path.isfile(os.path.join(HERE, "names.npz"))])
    return os.path.join(outdir("review" + hashlib.sha1(key.encode()).hexdigest()[:6], f), "result.json")


def measure(f, ss=None, t=None, song=False, voice=False, fresh=False, every=False):
    """One look and one listen, side by side: everything there is to know about the file, as a dict without any opinion. Kept on disk, so the same file again costs nothing."""
    opt, m, cache = {k: v for k, v in (("ss", ss), ("t", t), ("song", song), ("voice", voice), ("every", every)) if v}, part("listen"), kept(f, ss=ss, t=t, song=song, voice=voice, every=every)
    od = os.path.dirname(cache)
    if fresh or not os.path.isfile(cache):
        m.FFMPEG, p = ffmpeg(), probe(f)
        if p["dur"] < .06 and not p["audio"]:
            raise Stop("this is a still picture or an empty file, not sound or video: " + os.path.basename(f))
        ss, t = float(ss or 0), float(t) if t else None
        dur = min(t or 1e9, p["dur"] - ss)
        if dur <= 0:
            raise Stop("the window starts after the end of the file")
        src = (["-ss", str(ss)] if ss else []) + (["-t", str(t)] if t else []) + ["-i", f]
        eyes = Beside(look, f, p, od, src, dur, every) if p["video"] else None                            # picture, loudness and music are measured at the same time
        loud = Beside(loudness, f, dur, -40, src) if p["audio"] else None
        try:
            if not loud:
                raise m.Nothing("no sound track")
            heard = dict(opt, one_channel=p.get("channels") == 1)
            R = m.long(f, heard, eyes, dur, od) if dur > m.MAX_S + 5 else m.listen(f, heard, eyes, od)
        except m.Nothing as e:
            R = dict(e.known, file=os.path.basename(f), music=False, voice=None, note=str(e))
            if eyes:
                see = eyes.get()
                R["picture"] = dict(see["facts"], changes=len(see["cuts"] + see["soft"]), hard=len(see["cuts"]), at=sorted(see["cuts"] + see["soft"])[:60])
        R.update(dur=round(dur, 2), sound={})
        if loud:
            L, sil = loud.get()
            if L["lufs"] is not None and L["lufs"] <= -69 and (L["true_peak_db"] or -99) > -40:    # the loudness rule needs 0.4 s of sound, a click is shorter
                L["lufs"] = None
            R["sound"] = dict(L, channels=p["channels"], silences=[[round(a, 2), round(b, 2)] for a, b in sil], **{k: R.pop(k) for k in ("rms_db", "floor_db", "curve") if k in R})
        if R["voice"] and not R["music"]:
            hz = pitch(pcm(f, ["-t", "300"] + src))
            if hz and "f0_hz" in hz:
                R["voice"]["pitch"] = hz
        if ss or t:
            R["window_from_s"] = ss
        save(cache, json.dumps(R, separators=(",", ":"), default=float))
        tidy()
    with open(cache, encoding="utf-8") as fh:
        return dict(json.load(fh), file=os.path.basename(f))


def review(f, settings=None, ss=None, t=None, song=False, voice=False, land=None, want=None, fresh=False, every=False, words=None, since=None, music=None):
    """One file against the rules for its purpose. settings: a dict or a path to an earmark.json; without it the nearest earmark.json counts.
    words: captions or a transcript, otherwise those lying next to the file. since: an older version of the file, to see what a repair did.
    music: the music of this film as a file of its own. With it the level under every sentence is measured and not estimated.
    Returns everything measured, plus fix (what to repair, worst first), your_ear (where a person has to listen) and need (the rules used)."""
    if not os.path.isfile(f):
        raise Stop("not found: " + f)
    needs, m = part("needs"), part("listen")
    own = settings if isinstance(settings, dict) and "_from" in settings else needs.settings(f, settings)
    R, kind = measure(f, ss, t, song, voice, fresh, every), own.get("for")
    if not (song or voice):                           # the purpose settles what the ear could not: in a song the voice sings, in a podcast it talks
        if kind in ("song", "loop") and R["voice"]:
            R = measure(f, ss, t, True, False, fresh, every)
        elif kind in ("take", "podcast", "audiobook") and R.get("singer"):
            R = measure(f, ss, t, False, True, fresh, every)
    if R.get("voice") and not ss:                     # a window has times of its own
        R["_words"] = transcript(f, R["dur"], words, R["voice"]["phrases"])
    if music and R.get("voice"):
        if ss or t:
            raise Stop("--music wants the whole file, without --ss and --t")
        known, R["voice"]["_places"] = over(f, R, music, fresh)
        mid, low = sorted(q[2] for q in known)[len(known) // 2] if known else None, min(known, key=lambda q: q[2], default=None)
        R["voice"].update(dict(over=known, voice_minus_music_db=mid, weakest=[low[0], low[2]]) if known else {})
    R["_own"] = needs.judge(R, own) and own
    if since:
        needs.compare(R, review(since, dict(own, **{"for": R["need"]["for"]}), ss, t, song, voice, every=every))
    if R["music"] and not R.get("unread"):
        if land is not None:
            R["land"] = m.land(R, float(land))
        if want:
            R["want"] = m.wanted(want, R)
    elif land is not None or want:
        R["want"] = ["Brief: no music here that can be read, so nothing to compare or to land"]
    return R


def over(f, R, music, fresh=False):
    """How far every sentence stands over the music, measured with the music file itself: [[from, to, dB], ...]. And where in that file the film is, so that a
    repair does not have to look again. Kept like every other reading."""
    cache = os.path.join(outdir("over" + VERSION, f, music), "result.json")
    if fresh or not os.path.isfile(cache):
        part("listen").FFMPEG, E = ffmpeg(), types.SimpleNamespace(**globals())
        B = part("repair").Bed(E, f, R, music, 48000, min(2, R["sound"].get("channels") or 2))
        save(cache, json.dumps([B.levels(), [[q / B.sr for q in B.places], B.flat]]))
    with open(cache, encoding="utf-8") as fh:
        return json.load(fh)


def plan(f, R, music=None):
    """What a repair of this file takes, for an editing program that does it on its own tracks: {"edits": [...], "left": [...]}. R comes from review()."""
    part("listen").FFMPEG, E = ffmpeg(), types.SimpleNamespace(**globals())
    edits, left = part("repair").plan(E, f, R, music)
    return dict(edits=[dict(e, say=part("repair").told(e, part("needs").clock)) for e in edits], left=[dict(q, what=next(x["what"] for x in R["fix"] if x["id"] == q["id"])) for q in left], _have=["music"] if music else [])


def repair(f, R, to=None, music=None, words=None, **opt):
    """Repairs what can be repaired in the finished file, writes it as a new one and reads that too. The old file stays. R comes from review(), and opt is what
    else review() was given. Returns a dict: file (None when there was nothing it could do), done, left with the reason, captions, and now, the reading of the new file."""
    if opt.get("ss") or opt.get("t"):
        raise Stop("--repair wants the whole file, without --ss and --t")
    part("listen").FFMPEG, E, m = ffmpeg(), types.SimpleNamespace(**globals()), part("repair")
    q = m.run(E, f, R, to, music, words)
    joins, moved = q.pop("joins"), q["captions"]
    if q["file"]:
        own, words = dict(R["_own"], **{"for": R["need"]["for"]}), moved[0] if moved else words or next(iter(m.beside(f)), None)
        try:
            N = review(q["file"], own, words=words, music=music, **opt)
        except Stop:                                  # after the repair its music may be too soft to be found
            N = review(q["file"], own, words=words, **opt)
        q["now"], why = part("needs").compare(N, R), {x["id"]: x["why"] for x in q["left"]}
        for x in N["fix"] if R["need"]["for"] != "study" else ():                                # what is still there, and why
            if x["id"] in why or x["id"] in [y["id"] for y in N["since"]["left"]]:
                held = x["id"] in ("loudness", "odd_one") and any(e.get("short_db") for e in q["done"])
                x["why"] = why.get(x["id"], "its peaks stand so far over the rest that a limiter would flatten the sound. Take them down in the mix first" if held else "it is better than it was, as far as this recording allows. The rest needs a new one")
        q["left"] = [{k: x[k] for k in ("id", "what", "why")} for x in N["fix"] if "why" in x]
        ear, did, said = [[t, "a cut is here now. Is it smooth?"] for t in joins[:3]], [e["do"] for e in q["done"]], (N.get("voice") or {}).get("phrases")
        duck = next((e for e in q["done"] if e["do"] == "gain" and e["track"] == "music"), None)
        if duck:
            ear = ear[:2] + [[round(part("repair").moved(duck["from"], [[e["from"], e["to"]] for e in q["done"] if e["do"] == "cut"]), 2), "the music goes down here now. Does it sound natural?"]]
        if said and {"denoise", "dehum"} & set(did):
            ear = ear[:2] + [[said[0][0], "hum or noise was taken out. Does the voice still sound like itself?"]]
        N["your_ear"] = sorted(ear + [p for p in N["your_ear"] if all(abs(p[0] - t) > 1 for t, _ in ear)][:4 - len(ear)])
    return q


def view(f, R, to=True, since=None, opt=None):
    """The reading as a page that looks and works like video editing software. to: a page to write, a folder ending in a slash, or True for a
    place among the other results. R comes from review(). Returns the path."""
    if to is True:
        to = os.path.join(outdir("view", f, *([since] if since else [])), re.sub(r"[^\w.-]+", "-", os.path.splitext(os.path.basename(f))[0])[:60] + "-view.html")
    part("listen").FFMPEG = ffmpeg()
    return part("view").make(types.SimpleNamespace(**globals()), ([(since, R["_old"])] if since else []) + [(f, R)], to, opt)


def close(f, R, opt=None):
    """One picture with the frames and the waves around every fault, for whoever reads pictures but plays no film. Returns the path or None."""
    part("listen").FFMPEG = ffmpeg()
    return part("view").close(types.SimpleNamespace(**globals()), f, R, os.path.join(outdir("close", f), "close.png"), opt)


def mix(voice, music=None, sfx=(), to=None, settings=None, write=True, **how):
    """Lays the music under a voice by one rule and writes the finished sound next to the voice, or the film with its new sound. The files given stay, and nothing
    is written over. sfx: effects as (file, second, dB or None). how: under and up in dB, start (second of the music it begins at), at (second of the film it comes
    in), loop. With write=False nothing is written. Returns a dict: file, done, curve (the gain of the music as [second, dB], for a program that mixes on its own
    tracks), and now, the reading of the new file."""
    return part("build").mix(types.SimpleNamespace(**globals()), voice, music, sfx, to, settings, write, **how)


def shots(f, music=None, words=None, settings=None, **how):
    """Where the cuts of a film go that is not made yet, from its voice and its music. how: longest (seconds a shot may last), fps, start and at as in mix().
    Returns a dict: shots, each with from, to, why and what is said in it."""
    return part("build").shots(types.SimpleNamespace(**globals()), f, music, words, settings, **how)


def report(R, full=False, fixes=False):
    """The review as plain text, about twenty lines. full adds the bar by bar table, fixes leaves only what to repair."""
    return part("listen").report(R, full, fixes)


def told(R, full=False, fixes=False):
    """report(), and what the repair did when there was one."""
    q, p = R.get("repair"), R.get("plan")
    if not (q or p):
        return report(R, full, fixes)
    if p or not q["file"]:                            # the reasons stand with the faults
        why = {x["id"]: x["why"] for x in (p or q)["left"]}
        R = dict(R, fix=[dict(x, why=why[x["id"]]) if x["id"] in why else x for x in R["fix"]])
    out, clock = [report(R, fixes=True)], part("needs").clock
    if p:
        return "\n".join(out + ["PLAN %s, nothing is written" % ("%d edits" % len(p["edits"]) if len(p["edits"]) != 1 else "1 edit")] + part("repair").short(p["edits"], clock, p["_have"]))
    if not q["file"]:
        return "\n".join(out + ["REPAIRED nothing, no file is written. " + ("None of this can be repaired in the finished file" if R["fix"] else "There is nothing to repair")])
    out += ["REPAIRED " + q["file"], "The old file is as it was. Done:"] + part("repair").short(q["done"], clock, ("music", "project"))
    return "\n".join(out + ["CAPTIONS moved along: " + c for c in q["captions"]] + (["NOTE " + q["note"]] if "note" in q else []) + [report(q["now"], full, fixes)])


def files_in(paths, repaired=True):
    """Files as given, folders as the sound and video files in them. repaired=False leaves out what an earlier --repair wrote there."""
    out = []
    for p in paths:
        if os.path.isdir(p):
            for d, sub, names in os.walk(p):
                sub[:] = sorted(q for q in sub if not q.startswith(".") and q != "node_modules")
                out += [os.path.join(d, q) for q in sorted(names) if q.lower().endswith(MEDIA) and not q.startswith(".") and (repaired or not re.search(r"-repaired(-\d+)?\.\w+$", q))]
        else:
            out.append(p)
    return out


def together(files, words, **opt):
    """Several files at once, one helper per core. They only fill the store of readings, and many() then finds every answer there."""
    left = [f for f in files if not os.path.isfile(kept(f, **opt))]
    n = min(len(left), os.cpu_count() or 1, 6)
    if n > 1 and not os.environ.get("EARMARK_HELPER"):
        env = dict(os.environ, EARMARK_HELPER="1", EARMARK_DIR=HOME, **{k: "1" for k in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS")})
        for job in [subprocess.Popen([sys.executable, "-I", os.path.join(HERE, "earmark.py"), *left[i::n], *words], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env, **({"creationflags": 0x08000000} if WIN else {})) for i in range(n)]:
            job.wait()


def many(files, go, as_json, mend=None):
    """One line per file, and at the end which ones stand out from the rest in loudness. mend repairs a file. Returns how many need work, after the repair if there was one."""
    rows, clock = [], part("needs").clock
    for f in files:
        try:
            R = go(f)
        except Stop as e:
            R = dict(file=os.path.basename(f), dur=0, error=str(e).split(":")[0], fix=[], sound={}, need={"for": "-", "leave": []})
        rows.append((f, R))
    for kind in sorted({R["need"]["for"] for _, R in rows} & {"take", "podcast", "audiobook", "song"}):
        same = [R for _, R in rows if R["need"]["for"] == kind and R["sound"].get("lufs") is not None]
        mid = sorted(R["sound"]["lufs"] for R in same)[len(same) // 2] if len(same) >= 3 else None
        for R in same if mid is not None else ():
            d = R["sound"]["lufs"] - mid
            if abs(d) >= 3 and not {"odd_one", "*"} & set(R["need"]["leave"]):
                R["fix"].append(dict(id="odd_one", at=None, what="%.0f dB %s THAN THE OTHER FILES" % (abs(d), "LOUDER" if d > 0 else "QUIETER"), do="Bring it to %.1f LUFS like the rest" % mid, gain_db=round(-d, 1)))
    for f, R in rows if mend else ():
        if R["fix"]:
            try:
                R["repair"] = mend(f, R)
            except Stop as e:
                R["repair"] = dict(file=None, done=[], left=[], captions=[], error=str(e))
    after = lambda R: (R.get("repair") or {}).get("now", R)
    bad = sum(1 for _, R in rows if after(R)["fix"] or "error" in R)
    if as_json:
        for f, R in rows:
            print(as_line(dict(R, path=f)))
        return bad
    wide = min(44, max(len(R["file"]) for _, R in rows))
    made = sum(1 for _, R in rows if (R.get("repair") or {}).get("file"))
    print("EARMARK %d files, %s" % (len(rows), "%d repaired, %s" % (made, "%d still to work on" % bad if bad else "nothing left to do") if made else "%d to work on" % bad if bad else "nothing to repair"))
    for f, R in rows:
        name = R["file"] if len(R["file"]) <= wide else R["file"][:wide - 9] + "..." + R["file"][-6:]
        print("%-4s %-*s %7s  %s  %s" % ("FIX" if R["fix"] else "??" if "error" in R else "ok", wide, name, clock(R["dur"]), "%6.1f LUFS" % R["sound"]["lufs"] if R["sound"].get("lufs") is not None else "   no level", R.get("error") or R["need"]["for"]))
        for q in R["fix"][:3]:
            print("       %s. %s." % (q["what"], q["do"]))
        if len(R["fix"]) > 3:
            print("       and %d more" % (len(R["fix"]) - 3))
        q = R.get("repair")
        if q:
            print("    => " + (part("listen").progress(q["now"]["since"]).replace("SINCE %s " % R["file"], os.path.basename(q["file"]) + ":", 1) if q["file"] else q.get("error") or "not repaired: none of this can be done in the finished file"))
            for x in q["left"] + [x for x in q.get("now", {}).get("fix", []) if x["id"] not in [y["id"] for y in q["left"]]]:
                print("       left: %s. %s." % (x["what"], x.get("why") or x["do"]))
    return bad


def as_line(R):
    """A reading as one line of JSON. What begins with an underscore is for this program only."""
    hide = lambda q: {k: hide(v) if k in ("repair", "now", "voice", "plan", "mix") and isinstance(v, dict) else v for k, v in q.items() if k[0] != "_"}
    return json.dumps(hide(R), separators=(",", ":"), default=float)


def save(path, text):
    """Written beside and then moved into place: two programs asking about one file at the same time do not meet a half-written answer."""
    tmp = "%s.%d-%d" % (path, os.getpid(), threading.get_ident())
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.replace(tmp, path)


def tidy(days=30):
    """Once a day: results nobody asked about for a month go."""
    mark, now = os.path.join(HOME, "tidied"), time.time()
    try:
        if os.path.isfile(mark) and now - os.path.getmtime(mark) < 86400:
            return
        save(mark, "")
        for d in os.scandir(os.path.join(HOME, "out")):
            if d.is_dir() and now - d.stat().st_mtime > days * 86400:
                shutil.rmtree(d.path, ignore_errors=True)
    except OSError:
        pass


def bundle(to, names=True):
    """Puts a copy inside an app: one folder that needs nothing else from here, and proves that it works."""
    d, names = os.path.join(os.path.abspath(to), "earmark"), names and os.path.isfile(os.path.join(HERE, "names.npz"))
    if os.path.realpath(d) == HERE:
        raise Stop("that is this very folder")
    os.makedirs(d, exist_ok=True)
    for q in ("__init__.py", "earmark.py", "listen.py", "needs.py", "view.py", "view.html", "repair.py", "build.py", "words.py", "serve.py", "voice.npz", "LICENSES.md") + (("names.npz",) if names else ()):
        shutil.copyfile(os.path.join(HERE, q), os.path.join(d, q))
    if not names and os.path.isfile(os.path.join(d, "names.npz")):
        os.remove(os.path.join(d, "names.npz"))
    run_it = [sys.executable, "-I", "-B", os.path.join(d, "earmark.py")]                            # -B: leave no __pycache__ in the copy
    if subprocess.call(run_it + ["selftest"]):
        raise Stop("the copy in %s does not pass its own test" % d)
    print("earmark %s is in %s (%.1f MB). The app calls it like this and reads one line of JSON:\n  python3 -I %s FILE --json" % (VERSION, d, sum(os.path.getsize(os.path.join(d, q)) for q in os.listdir(d) if os.path.isfile(os.path.join(d, q))) / 1e6, os.path.join(d, "earmark.py")))


def selftest():
    """Proves that ffmpeg, numpy and these files work here: a known click track, a known +3 semitone shift, a held chord that must not be
    called a beat, a song with known answers, and rules that must fire."""
    tmp = tempfile.mkdtemp()

    def mk(name, expr, dur):
        f = os.path.join(tmp, name)
        rc, _, err = run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"aevalsrc='{expr}':s=44100:d={dur}", f])
        if rc:
            raise Stop("selftest FAILED: ffmpeg could not make a test tone: " + err.strip()[-200:])
        return f
    v = "(0.3*sin(2*PI*{0}*t)+0.2*sin(2*PI*{1}*t))*(0.6+0.4*sin(2*PI*3*t))"
    click = mk("click.wav", "0.6*sin(2*PI*60*t)*exp(-18*mod(t,0.5))", 10)
    d1, o1 = check(click)
    d3, o3 = check(mk("pad.wav", "0.2*sin(2*PI*220*t)*(0.6+0.4*sin(2*PI*0.13*t))+0.15*sin(2*PI*330*t)", 30))
    d2, o2 = ab(mk("a.wav", v.format(150, 300), 6), mk("b.wav", v.format(178.4, 356.8), 6))
    bpm, st, img, pad = d1["audio"]["bpm"], d2["b_minus_a"].get("pitch_semitones"), os.path.isfile(d1.get("image", "")), d3["audio"]["bpm"]
    bad = [] if bpm and abs(bpm - 120) < 3 and st is not None and abs(st - 3) < 0.3 and img and pad is None else ["bpm=%s (want 120) pitch_shift=%s (want 3.0) image=%s held_chord_bpm=%s (want None)" % (bpm, st, img, pad)]
    told = ""
    if not bad:
        part("listen").FFMPEG = ffmpeg()
        good, told = part("listen").selftest(tmp)
        bad += [] if good else ["the music ear: " + told]
        R = review(click, {"for": "short", "loudness": -40, "length": 5}, fresh=True)
        ids = [q["id"] for q in R["fix"]]
        bad += [] if {"length", "loudness"} <= set(ids) and not review(click, {"for": "study"})["fix"] else ["the rules: got %s" % ids]
        todo = plan(click, R)
        bad += [] if "level" in [e["do"] for e in todo["edits"]] and "length" in [q["id"] for q in todo["left"]] else ["the repair plan: got %s" % todo]
        laid = mix(click, None, write=False, settings={"for": "short"})["done"][-1]
        bad += [] if laid.get("lufs") == -17 and part("words").key("cheyyali") == part("words").key("\u0c1a\u0c46\u0c2f\u0c4d\u0c2f\u0c3e\u0c32\u0c3f") and part("serve").TOOLS else ["the mix and the words: got %s" % laid]
        shutil.rmtree(outdir("review", click), ignore_errors=True)
    for d in (tmp, o1, o2, o3):
        shutil.rmtree(d, ignore_errors=True)
    print("selftest FAILED: " + "; ".join(bad) if bad else "selftest ok v%s\n%s" % (VERSION, told))
    return not bad


USAGE = """usage: earmark.py FILE or FOLDER ... [--for PURPOSE] [--config FILE or JSON] [--ignore id,id] [--full | --fixes | --json] [--strict] [--fresh]
                  [--repair | --repair=NEW_FILE | --repair=FOLDER/] [--plan] [--music MUSIC_FILE]
                  [--close] [--view | --view=PAGE.html | --view=FOLDER/] [--since OLDER_FILE] [--words CAPTIONS.srt or TRANSCRIPT.json]
                  [--ss S --t SECONDS] [--land SECOND] [--want bpm=92,key=Am,hit=12.4,end=30] [--song | --voice] [--every-frame]
       earmark.py mix VOICE_OR_FILM [MUSIC] [--sfx EFFECT@SECOND] [--to NEW_FILE or FOLDER/] [--for PURPOSE] [--under DB] [--up DB] [--loop]
                  [--music-from SECOND] [--music-at SECOND] [--plan] [--json] [--view]
       earmark.py shots VOICE_OR_SOUND [MUSIC] [--words CAPTIONS.srt] [--for PURPOSE] [--shot LONGEST_SECONDS] [--fps N] [--json]
       earmark.py words VOICE --script SCRIPT.txt [--heard TRANSCRIPT.json or .srt or .txt] [--write CAPTIONS.srt or WORDS.json] [--json] [--strict]
       earmark.py captions VOICE_TRACK SUBS.srt [--repair | --repair=NEW.srt | --repair=FOLDER/]
       earmark.py check FILE [--ss S --t SECONDS] | ab PLAIN SHAPED | beats MUSIC [VIDEO]
       earmark.py mcp    (a tool server on stdin and stdout, for Codex, Gemini CLI, Cursor, Claude Code)
       earmark.py selftest | setup | bundle DIR [--no-names] | purposes
purposes: short, video, podcast, audiobook, tv, tv-us, song, take, loop, sound, study"""


def made(a, opt, flag):
    """The commands that make something new: mix and shots."""
    files = a[1:]
    if not 1 <= len(files) <= 2:
        sys.exit(USAGE)
    for f in files + [q.split("@")[0] for q in opt.get("sfx", [])]:
        if not os.path.isfile(f):
            raise Stop("not found: " + f)

    def number(k, least=None):
        try:
            v = seconds(k, opt[k]) if k in ("music-from", "music-at") else float(opt[k])
        except ValueError:
            raise Stop("--%s wants a number, not %s" % (k, opt[k]))
        if least is not None and v < least:
            raise Stop("--%s wants at least %g, not %s" % (k, least, opt[k]))
        return v
    own = part("needs").settings(files[0], opt.get("config"), **{k: opt.get(k) for k in ("for", "ignore")})
    place, E = {k: number(n, 0) for k, n in (("start", "music-from"), ("at", "music-at")) if n in opt}, types.SimpleNamespace(**globals())
    if a[0] == "shots":
        q = shots(files[0], files[1] if len(files) > 1 else None, opt.get("words"), own, longest=number("shot") if "shot" in opt else None, fps=number("fps", 1) if "fps" in opt else None, **place)
        print(json.dumps(q, separators=(",", ":"), default=float) if flag["--json"] else part("build").shot_list(E, q))
        return 0
    sfx = []
    for q in opt.get("sfx", []):                      # rain.wav@12.5 or rain.wav@12.5@-6
        f, _, rest = q.partition("@")
        t, _, db = rest.partition("@")
        try:
            sfx.append((f, float(t) if ":" not in t else seconds("sfx", t), float(db) if db else None))
        except ValueError:
            raise Stop("--sfx wants FILE@SECOND or FILE@SECOND@DB, as in rain.wav@12.5, not " + q)
    q = mix(files[0], files[1] if len(files) > 1 else None, sfx, opt.get("to"), own, not flag["--plan"], loop=flag["--loop"], **{k: number(k) for k in ("under", "up") if k in opt}, **place)
    if q["file"] and "view" in opt:
        q["view"] = view(q["file"], q["now"], opt["view"])
    print(as_line({"mix": q})[7:-1] if flag["--json"] else part("build").report(E, q) + ("\nVIEW " + q["view"] if q.get("view") else ""))
    return 3 if flag["--strict"] and q["file"] and q["now"]["fix"] else 0


def seconds(k, v):
    """83, 1:23 or 1:02:03.5"""
    try:
        return sum(float(q) * 60 ** i for i, q in enumerate(reversed(v.split(":"))))
    except ValueError:
        raise Stop("--%s wants seconds or minutes:seconds, not %s" % (k, v))


def main():
    for s in (sys.stdout, sys.stderr):                # the score is drawn in block characters, which an old Windows console cannot encode
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
    a, opt, i = [], {}, 1
    while i < len(sys.argv):
        k, eq, v = sys.argv[i].partition("=")
        if k in ("--view", "--repair"):
            opt[k[2:]] = v or True
        elif k in ("--ss", "--t", "--land", "--want", "--for", "--config", "--ignore", "--since", "--words", "--music", "--to", "--under", "--up", "--music-from", "--music-at", "--shot", "--fps", "--sfx", "--script", "--heard", "--write"):
            if not eq:
                i += 1
                if i >= len(sys.argv):
                    sys.exit("%s wants a value\n%s" % (k, USAGE))
                v = sys.argv[i]
            if k == "--sfx":                          # one for every effect
                opt.setdefault("sfx", []).append(v)
            else:
                opt[k[2:]] = "%g" % seconds(k[2:], v) if k in ("--ss", "--t", "--land") else v
        else:
            a.append(sys.argv[i])
        i += 1
    flag = {k: k in a for k in ("--fresh", "--json", "--song", "--voice", "--full", "--strict", "--no-names", "--every-frame", "--fixes", "--close", "--plan", "--loop")}
    a, fresh = [x for x in a if x not in flag], flag["--fresh"]
    if {"--version", "-v"} & set(a):
        print("earmark " + VERSION)
        return 0
    if {"--help", "-h", "help"} & set(a[:1]):
        print(USAGE)
        return 0
    if a[:1] == ["setup"]:
        setup()
    if a[:1] == ["selftest"]:
        return 0 if selftest() else 1
    if a[:1] == ["purposes"]:
        for k, v in part("needs").KINDS.items():
            print("%-10s %s" % (k, v["about"]))
        return 0
    if a == ["mcp"]:                                  # a tool server for programs that speak the Model Context Protocol
        return part("serve").serve(types.SimpleNamespace(**globals()))
    if a[:1] == ["bundle"] and len(a) == 2:
        bundle(a[1], not flag["--no-names"])
        return 0
    if a[:1] in (["mix"], ["shots"]) and not any(x.startswith("--") for x in a):
        return made(a, opt, flag)
    if a[:1] == ["words"] and len(a) == 2 and "script" in opt:
        q = words(a[1], opt["script"], opt.get("heard"), opt.get("write"))
        if flag["--json"]:
            print(json.dumps(q, separators=(",", ":"), ensure_ascii=False))
        else:
            clock = part("needs").clock
            text = [part("words").told(types.SimpleNamespace(**globals()), q, (os.path.basename(opt["script"]) if os.path.isfile(opt["script"]) else "the script", os.path.basename(opt["heard"])))] if "fix" in q else []
            if "lines" in q and ("written" in q or "fix" not in q):
                text += ["TIMED %s  %d words on %d stretches of speech, %.1f syllables a second" % (q["file"], len(q["words"]), q["sentences"], q["pace"])]
                text += ["NOTE " + q["note"]] if "note" in q else []
                text += ["WRITTEN " + q["written"]] if "written" in q else ["%s to %s  %s" % (clock(a), clock(b), t) for a, b, t in q["lines"]]
            print("\n".join(text))
        return 3 if flag["--strict"] and q.get("fix") else 0
    need = {"check": 2, "ab": 3, "captions": 3, "beats": 2}
    if a[:1] == ["captions"] and len(a) == 3 and "repair" in opt:                                # with a repair it writes a file: never from the cache
        for f in a[1:]:
            if not os.path.isfile(f):
                raise Stop("not found: " + f)
        print(json.dumps(captions(a[1], a[2], opt["repair"])[0], separators=(",", ":"), ensure_ascii=False))
        return 0
    if a[:1] == ["listen"]:                           # the old name of --full
        flag["--full"], a = True, a[1:]
    if not a or any(x.startswith("--") for x in a) or a[0] in need and len(a) < need[a[0]]:
        sys.exit(USAGE)
    if a[0] not in need:
        files = files_in(a, "repair" not in opt)
        needs = part("needs")
        for f in files:
            if not os.path.isfile(f):
                raise Stop("not found: " + f)
        if not files:
            raise Stop("no sound or video files in " + ", ".join(a))
        mend, folder = opt.get("repair"), str(opt.get("repair", "")).endswith(("/", os.sep)) or os.path.isdir(str(opt.get("repair", "")))
        for k in ("view", "since", "words", "music"):
            if k in opt and len(files) != 1:
                raise Stop("--%s wants one file, not %d" % (k, len(files)))
        if flag["--plan"] and len(files) != 1 or mend and mend is not True and not folder and len(files) != 1:
            raise Stop("--plan wants one file, not %d" % len(files) if flag["--plan"] else "for several files --repair wants a folder: --repair=%s/" % mend)
        if mend and "since" in opt:
            raise Stop("--repair compares with the old file by itself, leave out --since")
        for k in ("since", "music"):
            if k in opt and not os.path.isfile(opt[k]):
                raise Stop("not found: " + opt[k])
        how = dict(ss=opt.get("ss"), t=opt.get("t"), song=flag["--song"], voice=flag["--voice"], every=flag["--every-frame"])
        go = lambda f: review(f, needs.settings(f, opt.get("config"), **{k: opt.get(k) for k in ("for", "ignore")}), land=opt.get("land"), want=opt.get("want"), fresh=fresh and len(files) == 1, words=opt.get("words"), since=opt.get("since"), music=opt.get("music"), **how)
        mended = lambda f, R: repair(f, R, None if mend is True else mend, opt.get("music"), opt.get("words"), **how)
        if len(files) == 1:
            R, f, old = go(files[0]), files[0], opt.get("since")
            last = R
            if flag["--plan"]:
                R["plan"] = plan(f, R, opt.get("music"))
            elif mend:
                R["repair"] = mended(f, R)
                if R["repair"]["file"]:               # what follows is about the new file, next to the old one
                    f, last, old = R["repair"]["file"], R["repair"]["now"], f
            if "view" in opt:
                R["view"] = view(f, last, opt["view"], old, how)
            if flag["--close"]:
                R["close"] = close(f, last, how)
            print(as_line(R) if flag["--json"] else told(R, flag["--full"], flag["--fixes"]) + "".join("\n%s %s" % (k.upper(), R[k]) for k in ("close", "view") if R.get(k)))
            bad = len(last["fix"])
        else:
            for f in files if fresh else ():
                if os.path.isfile(kept(f, **how)):
                    os.remove(kept(f, **how))
            together(files, [q for k in ("for", "config", "ignore", "ss", "t") if k in opt for q in ("--" + k, opt[k])] + [k for k in ("--song", "--voice", "--every-frame") if flag[k]], **how)
            bad = many(files, go, flag["--json"], mended if mend else None)
        return 3 if bad and flag["--strict"] else 0
    files = a[1:3] if a[0] == "beats" else a[1:need[a[0]]]
    for f in files:
        if not os.path.isfile(f):
            raise Stop("not found: " + f)
    cache = os.path.join(outdir(a[0] + "".join(f"-{k}{v}" for k, v in sorted(opt.items()) if k in ("ss", "t")), *files), "result.json")
    if not os.path.isfile(cache) or fresh:            # same file, same answer: free re-check
        d, _ = check(files[0], opt.get("ss"), opt.get("t")) if a[0] == "check" else {"ab": ab, "captions": captions, "beats": beats}[a[0]](*files)
        save(cache, json.dumps(d, separators=(",", ":")))
    with open(cache, encoding="utf-8") as fh:
        print(fh.read())
    return 0


def command():
    """main() for a terminal: a sentence instead of a traceback when something is missing."""
    try:
        sys.exit(main())
    except BrokenPipeError:                           # somebody read only the first lines
        os.dup2(os.open(os.devnull, os.O_WRONLY), 1)
    except Stop as e:
        sys.exit("earmark: " + str(e))


if __name__ == "__main__":
    command()
