"""Sounds and pictures with a known answer, all made from formulas. No recordings, so nobody's voice or music is in this repository."""
import os, subprocess, wave

import numpy as np

SR = 22050
VOWELS = np.array([(730, 1090, 2440), (530, 1840, 2480), (270, 2290, 3010), (570, 840, 2410), (300, 870, 2240), (640, 1190, 2390)], float)


def voice(dur, f0=120, seed=1, pause=.45):
    """A made-up voice: no words, but a pitch that falls, vowels that change and breaths of noise. The speech detector takes it for a person."""
    r, n, out, t = np.random.default_rng(seed), int(dur * SR), np.zeros(int(dur * SR)), .1
    while t < dur - 1.6:
        m = int(r.integers(5, 12))
        edge = np.cumsum(np.r_[0, r.uniform(.13, .24, m)])
        k, mid, mouth = int(edge[-1] * SR), (edge[:-1] + edge[1:]) / 2, VOWELS[r.integers(0, 6, m)]
        x, at = np.arange(k) / SR, np.sort(np.r_[edge, mid])
        f = f0 * (1.12 - .22 * x / x[-1]) * (1 + .05 * np.sin(2 * np.pi * 2.3 * x + r.uniform(0, 6)))
        turn, y = np.cumsum(f) / SR, np.zeros(k)
        formant = [np.interp(x, mid, mouth[:, j]) for j in range(3)]
        for h in range(1, int(5000 / f0)):
            y += sum(w / (1 + ((f * h - c) / b) ** 2) for c, w, b in zip(formant, (1, .5, .25), (70, 90, 140))) / h ** .35 * np.sin(2 * np.pi * h * turn + h)
        y *= np.interp(x, at, [.12 if i % 2 == 0 else r.uniform(.7, 1) for i in range(2 * m + 1)])
        y = y / np.abs(y).max() + np.diff(r.standard_normal(k + 1)) * .12 * np.interp(x, at, [float(i % 2 == 0 and r.random() < .5) for i in range(2 * m + 1)])
        q = int(t * SR)
        out[q:q + k] += y[:n - q]
        t += k / SR + r.uniform(.6, 1.4) * pause
    return level(out, -20)


def tune(dur, bpm=100, drums=True, minor=True, seed=1):
    """Four chords round and round with a bass and, if wanted, drums. A minor, or C major."""
    beat, x, r = 60 / bpm, np.zeros(int(dur * SR) + SR), np.random.default_rng(seed)
    chords = [(57, 60, 64), (53, 57, 60), (48, 52, 55), (55, 59, 62)] if minor else [(60, 64, 67), (53, 57, 60), (55, 59, 62), (60, 64, 67)]

    def put(t, y):
        i = int(t * SR)
        if i < len(x):
            x[i:i + len(y)] += y[:len(x) - i]
    for bar in range(int(dur / beat / 4) + 1):
        n = np.arange(int(4 * beat * SR)) / SR
        edge = np.minimum(1, np.minimum(n * 20, (n[-1] - n) * 20))
        put(bar * 4 * beat, sum(np.sin(2 * np.pi * hz(p + 12 * o) * n) * .08 / (o + 1) for p in chords[bar % 4] for o in (0, 1)) * edge)
        for q in range(8):
            t, u = (bar * 4 + q / 2) * beat, np.arange(int(.25 * SR)) / SR
            put(t, np.sin(2 * np.pi * hz(chords[bar % 4][0] - 24) * u) * np.exp(-u * 6) * .2)
            if drums:
                put(t, r.standard_normal(len(u)) * np.exp(-u * 90) * .05)
                if q % 4 == 0:
                    put(t, np.sin(2 * np.pi * (48 * u + 3 * (1 - np.exp(-u * 38)))) * np.exp(-u * 12) * .6 + r.standard_normal(len(u)) * np.exp(-u * 260) * .15)
                if q % 4 == 2:
                    put(t, r.standard_normal(len(u)) * np.exp(-u * 22) * .25)
    return level(x[:int(dur * SR)], -20)


def hz(note): return 440 * 2 ** ((note - 69) / 12)
def still(dur): return np.zeros(int(dur * SR))
def noise(dur, db, seed=3): return np.random.default_rng(seed).standard_normal(int(dur * SR)) * 10 ** (db / 20)
def gain(x, db): return x * 10 ** (db / 20)


def level(x, db):
    """To this RMS, measured where there is sound."""
    on = np.abs(x) > 1e-4
    return gain(x, db - 20 * np.log10(np.sqrt((x[on] ** 2).mean()))) if on.any() else x


def hum(dur, db, mains=50):
    t = np.arange(int(dur * SR)) / SR
    return level(sum(a * np.sin(2 * np.pi * mains * k * t + k) for k, a in ((1, 1), (2, .6), (3, .7), (5, .45), (7, .3), (9, .2), (11, .15))), db)


def put(*parts):
    """(second, sound) pairs laid over each other."""
    x = np.zeros(max(int(t * SR) + len(y) for t, y in parts))
    for t, y in parts:
        x[int(t * SR):int(t * SR) + len(y)] += y
    return x


def write(path, left, right=None, channels=2):
    y = np.clip(np.stack([left, left if right is None else right][:channels], 1), -1, 1)
    with wave.open(path, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((y * 32767).astype("<i2").tobytes())
    return path


def film(ffmpeg, path, sound, cuts, dur, size="360x640", still_from=None, black=None):
    """A video whose picture changes colour and keeps moving, with hard cuts at these seconds."""
    colours, edges = ("teal", "orange", "purple", "gold", "navy", "salmon", "olive", "pink"), [0] + list(cuts) + [dur]
    w, h = size.split("x")
    chain = "".join("color=%s:s=%s:r=30:d=%.3f[c%d];" % (colours[i % 8], size, b - a, i) for i, (a, b) in enumerate(zip(edges, edges[1:])))
    chain += "".join("[c%d]" % i for i in range(len(edges) - 1)) + "concat=n=%d:v=1[v];color=white:s=60x60:r=30:d=%.3f[b];" % (len(edges) - 1, dur)
    t = "t" if still_from is None else "min(t\\,%.2f)" % still_from
    chain += "[v][b]overlay=x='mod(%s*90\\,%s-60)':y='mod(%s*140\\,%s-60)'" % (t, w, t, h)
    chain += ",drawbox=c=black:t=fill:enable='between(t,%.2f,%.2f)'" % black if black else ""
    subprocess.run([ffmpeg, "-y", "-v", "error", "-filter_complex", chain + "[o]", *(["-i", sound] if sound else []), "-map", "[o]", *(["-map", "0:a", "-c:a", "aac", "-b:a", "192k"] if sound else []),
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-t", str(dur), path], check=True)
    return path


def path(folder, name): return os.path.join(folder, name)
