#!/usr/bin/env python3
"""The ear of earmark. Turns the sound of an audio or video file into what a listener would notice (story), what a musician would write
down (score) and one picture of both. Needs ffmpeg and numpy only. Nothing leaves the machine.

earmark.py calls this file. Two small trained models help: voice.npz (0.6 MB) finds speech, names.npz (2.1 MB) guesses instruments and
style. names.npz may be left out. Without voice.npz a voice cannot be told from music."""
import os, subprocess, threading, functools
from concurrent.futures import ThreadPoolExecutor
import numpy as np

SR, HOP, NW = 22050, 256, 1024                        # 11.6 ms steps: fine enough to place a hit
NC, HC = 8192, 1024                                   # long window for notes: fine pitch, coarse time
FPS, FPC = SR / HOP, SR / HC
LO, HI = 24, 96                                       # notes C1 to C7
NOTES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
MAX_S = 600                                           # read at one go. Longer files are read ten minutes at a time, see long()
EARLY_MS, LATE_MS = 45, 125                           # ITU-R BT.1359: people notice sound this early / this late against picture
FFMPEG = "ffmpeg"                                     # earmark.py puts the full path here
QUIET = {"creationflags": 0x08000000} if os.name == "nt" else {}                                # no black window on Windows
view = np.lib.stride_tricks.sliding_window_view


# ------------------------------------------------------------------ sound in, simple tools
def decode(f, sr, ch, ss=None, t=None):
    cut = (["-ss", str(ss)] if ss else []) + ["-t", str(t or MAX_S)]
    p = subprocess.run([FFMPEG, "-nostdin", "-v", "error"] + cut + ["-i", f, "-vn", "-af", "aresample=async=1:first_pts=0", "-ac", str(ch), "-ar", str(sr),
                        "-f", "f32le", "-"], capture_output=True, **QUIET)
    return np.nan_to_num(np.frombuffer(p.stdout, dtype=np.float32).reshape(-1, ch))


def stft(x, n, hop):
    """Magnitudes of centred frames: frame i sits on sample i * hop."""
    x = np.pad(x, (n // 2, n // 2))
    fr, w, k = view(x, n)[::hop], np.hanning(n).astype(np.float32), 2 ** 20 // n                    # about a million samples at a time: fits the cache
    out = np.empty((len(fr), n // 2 + 1), np.float32)
    for i in range(0, len(fr), k):
        out[i:i + k] = np.abs(np.fft.rfft(fr[i:i + k] * w, axis=1))
    return out


def bank(fq, lo, hi, per_oct):
    """Triangle filters evenly spaced in pitch, as the ear is. Bands too narrow to hold a bin merge with the next."""
    c = lo * 2 ** (np.arange(0, np.log2(hi / lo) * per_oct + 1) / per_oct)
    idx = np.unique(np.round(c / fq[1]).astype(int))
    idx = idx[(idx > 0) & (idx < len(fq))]
    W = np.zeros((len(fq), len(idx) - 2), np.float32)
    for k in range(len(idx) - 2):
        a, b, d = idx[k:k + 3]
        W[a:b + 1, k] = np.linspace(0, 1, b - a + 1) if b > a else 1
        W[b:d + 1, k] = np.linspace(1, 0, d - b + 1)
    return W / (W.sum(0) + 1e-9), fq[idx[1:-1]]


def smooth(v, n):
    k = np.hanning(n + 2)[1:-1]
    return np.convolve(v, k / k.sum(), "same")


def localmean(v, half):
    c = np.cumsum(np.pad(v.astype(np.float64), (half + 1, half), mode="edge"))
    return ((c[2 * half + 1:] - c[:-2 * half - 1]) / (2 * half + 1)).astype(np.float32)


def rise(v, lag=2):
    d = np.zeros_like(v)
    d[lag:] = np.maximum(v[lag:] - v[:-lag], 0)
    return d


@functools.lru_cache(None)
def network(n, r):
    """Which pairs to put in order so that place r of n holds the r-th smallest: Batcher's sorting network, cut down to what that one place needs."""
    top, steps, need, out = 2 ** max(0, int(np.ceil(np.log2(n))) - 1), [], {r}, []
    p = top
    while p:
        q, s, d = top, 0, p
        while True:
            steps += [(i, i + d) for i in range(n - d) if i & p == s]
            if q == p:
                break
            d, q, s = q - p, q // 2, p
        p //= 2
    for a, b in steps[::-1]:
        if a in need or b in need:
            out.append((a, b, a in need, b in need))
            need |= {a, b}
    return out[::-1]


def nth(rows, r):
    """The r-th smallest at every place of a list of equal arrays. The same answer as sorting, and ten times faster for a running median."""
    for a, b, low, high in network(len(rows), r):
        x, y = rows[a], rows[b]
        if low:
            rows[a] = np.minimum(x, y)
        if high:
            rows[b] = np.maximum(x, y)
    return rows[r]


def grit(M, fq, lo, hi, w=20):
    """The noise between the notes. In each narrow group of bins take the median: a plucked or sung note barely lifts it, a snare or hat does."""
    i = np.flatnonzero((fq >= lo) & (fq < hi))
    G = M[:, i[:len(i) // w * w]].reshape(len(M), -1, w) ** 2
    return np.sqrt(np.concatenate([nth(list(np.moveaxis(G[j:j + 1024], 2, 0)), w // 2).sum(1) for j in range(0, len(G), 1024)]) * w / .69)


def pick(v, i, r=2):
    """Strongest value within r frames of each index."""
    i = np.asarray(i, int)
    return np.max([v[np.clip(i + d, 0, len(v) - 1)] for d in range(-r, r + 1)], axis=0)


def pct(X, k, q):
    """Running percentile over time: what stays while quick things (syllables) come and go."""
    v = np.pad(X, ((k // 2, k - 1 - k // 2), (0, 0)), mode="edge")
    out, r = np.empty_like(X), int(q * (k - 1))
    for i in range(0, len(X), 128):
        n = min(128, len(X) - i)
        out[i:i + n] = nth([v[i + j:i + j + n] for j in range(k)], r)
    return out


def unit(v): return v / (np.linalg.norm(v, axis=-1, keepdims=True) + 1e-6)
def db(v): return 10 * np.log10(v + 1e-9)
def mean_square(v): return sum(float(np.dot(v[i:i + SR], v[i:i + SR])) for i in range(0, len(v), SR)) / max(1, len(v))                             # without a second copy of the sound
def zs(v): return (np.asarray(v, float) - np.mean(v)) / (np.std(v) + 1e-9)


# ------------------------------------------------------------------ trained ears (musicnn + Silero VAD, run in plain numpy)
MTT = ("guitar classical slow techno strings drums electronic rock fast piano ambient beat violin vocal synth female indian opera male singing "
       "vocals no-vocals harpsichord loud quiet flute woman male-vocal no-vocal pop soft sitar solo man classic choir voice new-age dance "
       "male-voice female-vocal beats harp cello no-voice weird country metal female-voice choral").split()
MSD = ("rock pop alternative indie electronic female-vocalists dance 00s alternative-rock jazz beautiful metal chillout male-vocalists classic-rock "
       "soul indie-rock mellow electronica 80s folk 90s chill instrumental punk oldies blues hard-rock ambient acoustic experimental "
       "female-vocalist guitar hip-hop 70s party country easy-listening sexy catchy funk electro heavy-metal progressive-rock 60s rnb indie-pop "
       "sad house happy").split()


def load_ears():
    """Two small models, each in a file of its own. voice.npz finds speech. names.npz guesses instruments and style, and may be left out."""
    w, here = {}, os.path.dirname(os.path.realpath(__file__))
    for name, pre in (("voice", "vad_"), ("names", "")):
        p = os.path.join(here, name + ".npz")
        if os.path.isfile(p):
            with np.load(p) as z:
                w.update({pre + k: z[k].astype(np.float32) for k in z.files})
    return w


def has(w, name): return ("vad_conv1_bias" if name == "voice" else "MTTbn0a") in w


def logmel(x16):
    n, f = 512, lambda m: np.where(m < 15, m * 200 / 3, 1000 * np.exp((m - 15) * np.log(6.4) / 27))
    e, fq = f(np.linspace(0, 15 + 27 * np.log(8) / np.log(6.4), 98)), np.linspace(0, 8000, n // 2 + 1)
    lo, c, hi = e[:-2, None], e[1:-1, None], e[2:, None]
    B = (np.maximum(0, np.minimum((fq - lo) / (c - lo), (hi - fq) / (hi - c))) * 2 / (hi - lo)).astype(np.float32).T
    w = (.5 - .5 * np.cos(2 * np.pi * np.arange(n) / n)).astype(np.float32)
    fr = view(np.pad(x16, n // 2), n)[::256]
    P = [(np.abs(np.fft.rfft(fr[i:i + 2048] * w, axis=1)) ** 2).astype(np.float32) @ B for i in range(0, len(fr), 2048)]
    return np.log10(10000 * np.concatenate(P) + 1)


def tag_patch(m, w, pre):
    """musicnn (Pons & Serra 2019) on 3 seconds of sound: 187 frames x 96 mel bands in, 50 tag chances out."""
    g = lambda k: w[pre + k]
    bn = lambda x, i: x * g("bn%da" % i) + g("bn%db" % i)

    def top(y, i):                                    # strongest place over pitch, through the batch-norm sign
        a, b = g("bn%da" % i), g("bn%db" % i)
        return np.where(a >= 0, y.max(1), y.min(1)) * a + b

    def conv(x, i):
        K = g("c%d" % i)
        v = np.ascontiguousarray(view(np.pad(x, ((3, 3), (0, 0))), 7, axis=0).transpose(0, 2, 1).reshape(len(x), -1))      # one block of memory: the product below is 20 times faster
        return np.maximum(v @ K.reshape(-1, K.shape[-1]) + g("d%d" % i), 0)
    x = m * g("bn0a") + g("bn0b")
    T, p, out = len(x), np.pad(x, ((3, 3), (0, 0))), []
    for i in (0, 1):                                  # tone colour: tall filters slid over pitch
        K = g("c%d" % i)
        h = K.shape[1]
        V = view(view(p, 7, axis=0), h, axis=1).reshape(-1, 7 * h)
        out.append(top(np.maximum(V @ K.reshape(-1, K.shape[-1]) + g("d%d" % i), 0).reshape(T, 97 - h, -1), i + 1))
    for i in (2, 3, 4):                               # rhythm: long filters along time in every band
        K = g("c%d" % i)
        n = len(K)
        q = np.pad(x, (((n - 1) // 2, n - 1 - (n - 1) // 2), (0, 0)))
        out.append(top(np.maximum(np.ascontiguousarray(view(q, n, axis=0)) @ K.reshape(n, -1) + g("d%d" % i), 0), i + 1))
    f = np.hstack(out)
    c1 = bn(conv(f, 5), 6)
    c2 = bn(conv(c1, 6), 7) + c1
    c3 = bn(conv(c2, 7), 8) + c2
    z = np.hstack([f, c1, c2, c3])
    v = bn(np.maximum(bn(np.stack([z.max(0), z.mean(0)], 1).ravel(), 9) @ g("e0") + g("f0"), 0), 10)
    return 1 / (1 + np.exp(-(v @ g("e1") + g("f1"))))


def tags(x16, w, talk=None, most=8):
    """Names for what is playing. Listens to the clearest 3-second stretches, away from speech where possible."""
    M = logmel(x16)
    if len(M) < 187:
        M = np.tile(M, (187 // max(len(M), 1) + 1, 1))[:187]
    s = np.arange(0, len(M) - 186, 93)
    lev = np.array([M[i:i + 187].mean() for i in s])
    sp = np.array([talk[int(i * .016 * FPS):int((i + 187) * .016 * FPS)].mean() for i in s]) if talk is not None and talk.any() else np.zeros(len(s))
    ok = s[(lev > lev.max() * .35)] if lev.max() > 0 else s
    o = [i for i in sorted(ok, key=lambda i: sp[i // 93])][:max(most * 2, int((sp <= sp.min() + .05).sum()))]
    use = sorted(o)[::max(1, int(np.ceil(len(o) / most)))][:most]
    a, b = np.mean([tag_patch(M[i:i + 187], w, "MTT") for i in use], 0), np.mean([tag_patch(M[i:i + 187], w, "MSD") for i in use], 0)
    return dict(zip(MTT, a)), dict(zip(MSD, b)), float(np.mean([sp[i // 93] for i in use]))


def speech(x16, w):
    """Chance that somebody speaks, every 32 ms (Silero VAD 6). A long file runs as many pieces side by side, each with three seconds of run-up."""
    n, g = 512, lambda k: w["vad_" + k]
    m = (len(x16) + n - 1) // n
    f = np.pad(x16, (0, m * n - len(x16))).reshape(m, n)
    x = np.pad(np.hstack([np.vstack([np.zeros((1, 64), np.float32), f[:-1, -64:]]), f]), ((0, 0), (0, 64)), mode="reflect")
    A, sm = np.zeros((m, 128 * 4), np.float32), lambda v: 1 / (1 + np.exp(-np.clip(v, -60, 60)))
    for q in range(0, m, 2048):
        S = np.ascontiguousarray(view(x[q:q + 2048], 256, axis=1)[:, ::128]) @ g("stft_conv_weight")[:, 0].T                # same here
        M = np.sqrt(S[..., :129] ** 2 + S[..., 129:] ** 2).transpose(0, 2, 1)
        for i, s in ((1, 1), (2, 2), (3, 2), (4, 1)):
            v = view(np.pad(M, ((0, 0), (0, 0), (1, 1))), 3, axis=2)[:, :, ::s]
            a, c, t, k = v.shape
            W = g("conv%d_weight" % i)
            M = np.maximum((v.transpose(0, 2, 1, 3).reshape(a * t, c * k) @ W.reshape(len(W), -1).T + g("conv%d_bias" % i)).reshape(a, t, -1).transpose(0, 2, 1), 0)
        A[q:q + 2048] = M[:, :, 0] @ g("lstm_cell_weight_ih").T + g("lstm_cell_bias_ih") + g("lstm_cell_bias_hh")
    R, fw, fb, size, lead = g("lstm_cell_weight_hh").T, g("final_conv_weight")[0, :, 0], g("final_conv_bias")[0], 900, 100
    if m <= 4000:
        size, lead = m, 0
    at = np.arange(0, m, size)
    A = np.vstack([np.zeros((lead, A.shape[1]), np.float32), A, np.zeros((size, A.shape[1]), np.float32)])
    h, c, out = np.zeros((len(at), 128), np.float32), np.zeros((len(at), 128), np.float32), np.zeros((len(at), size), np.float32)
    for i in range(lead + size):
        q = A[at + i] + h @ R
        c = sm(q[:, 128:256]) * c + sm(q[:, :128]) * np.tanh(q[:, 256:384])
        h = sm(q[:, 384:]) * np.tanh(c)
        if i >= lead:
            out[:, i - lead] = sm(np.maximum(h, 0) @ fw + fb)
    return out.ravel()[:m]


def phrases(p, n, thr=.5):
    """Where somebody speaks: per frame, as phrases (word gaps under 0.35 s closed), and the frames that are truly clear of speech."""
    dt, seg, m = 512 / 16000, [], np.zeros(n, bool)
    for i in np.flatnonzero(p > thr):
        if seg and i * dt - seg[-1][1] < .35:
            seg[-1][1] = (i + 1) * dt
        else:
            seg.append([i * dt, (i + 1) * dt])
    seg = [s for s in seg if s[1] - s[0] > .25]
    for a, b in seg:
        m[max(0, int((a - .06) * FPS)):int((b + .06) * FPS)] = True
    q = p > .2
    q = q | np.r_[q[1:], False] | np.r_[False, q[:-1]]
    return m, seg, ~q[np.clip((np.arange(n) / FPS / dt).astype(int), 0, len(q) - 1)]


def talking(x, p, vm):
    """Is the detected voice talking or singing? Talk sits well above the music, never holds a note, and the detector is certain of it."""
    most = int(180 * FPS)
    if len(vm) > most + 1:                            # the three minutes with the most voice say enough
        c = np.cumsum(np.r_[0, vm])
        a = int((c[most:] - c[:-most]).argmax())
        x, p, vm = x[a * HOP:(a + most) * HOP], p[int(a / FPS / .032):int((a + most) / FPS / .032)], vm[a:a + most + 1]
    y, n = x / (float(np.sqrt((x ** 2).mean())) + 1e-9) * .1, len(vm)
    M = stft(y, 2048, HOP)[:n]
    W, _ = bank(np.fft.rfftfreq(2048, 1 / SR), 180, 2500, 36)
    Y, lv = np.log1p(200 * (M @ W)), db((M ** 2).sum(1))
    U = unit(Y - Y.mean(1, keepdims=True))
    still = np.convolve(((U[:-10] * U[10:]).sum(1) > .75).astype(float), np.ones(8) / 8, "same") > .99
    on = vm[:-10] & vm[10:] & (lv[:-10] > np.percentile(lv, 40))
    held = float(still[on].mean()) if on.any() else 0.0
    above = float(np.median(lv[vm]) - np.median(lv[~vm])) if (~vm).sum() > 40 else 9.0
    return (float(np.median(p[p > .5])) >= .985) + (held <= .04) + (above >= 5) >= 2


def beneath(x, vm, part=None):
    """What is there when nobody speaks: silence, noise, mains hum, drums or music, and how far it sits under the voice.
    Notes leave lines in the spectrum of the pauses and drums leave hits. A room leaves neither. Without any voice: what the file is.
    part: look only at these frames."""
    n, clear = 4096, lambda w: ~(np.convolve(vm, np.ones(w), "same") > 0) if part is None else part & ~(np.convolve(vm, np.ones(w), "same") > 0)
    at = np.arange(0, len(vm), 2) if part is None else np.flatnonzero(part)[::2]
    said, free, few = at[vm[at]], at[clear(17)[at]], lambda v: v[np.linspace(0, len(v) - 1, min(len(v), 1500)).astype(int)]
    y, fq = view(np.pad(x, (n // 2, n)), n), np.fft.rfftfreq(n, 1 / SR)
    power = lambda i: np.abs(np.fft.rfft(y[few(i) * HOP] * np.hanning(n), axis=1)) ** 2
    f, m = np.maximum(fq, 20), (fq > 70) & (fq < 4000)
    kw, out = loudness_weight(f), {}
    if len(free) >= 12 and len(said) >= 20:
        V, G = power(said), power(free)
        t = G @ kw
        G = G[(t <= np.percentile(t, 75)) & (t >= np.median(t) / 1000)]                          # without breaths and without cut-out holes
        mean, hp = lambda X, q: 10 * np.log10(float((X @ q).mean()) + 1e-14), 1 / (1 + (500 / f) ** 4)
        out = dict(under_db=round(mean(V, kw) - mean(G, kw), 1), under_db_phone=round(mean(V, kw * hp) - mean(G, kw * hp), 1))
        s, need = np.log10(G[:, m] + 1e-14).mean(0), .9 if len(G) >= 25 else 1.1
    elif not len(said) or len(free) >= 12:            # no voice here, or too little of it to compare with
        s, need = np.log10(power(free if len(free) else at)[:, m] + 1e-14).mean(0), .9
    else:                                             # nobody stops talking: what never goes away is not the voice (minimum statistics)
        s, need = np.percentile(np.log10(power(at)[:, m] + 1e-14), 5, axis=0), .95
    over, f = s - np.array([np.median(s[max(0, i - 25):i + 26]) for i in range(len(s))]), fq[m]
    lines, hum, hits = float(np.sort(over)[-12:].mean()), 0, 0.0
    top = [i for i in np.argsort(-over)[:40] if 0 < i < len(s) - 1 and s[i] >= max(s[i - 1], s[i + 1])][:12]
    at = np.array([f[i] + .5 * (s[i - 1] - s[i + 1]) / (s[i - 1] - 2 * s[i] + s[i + 1] - 1e-12) * (f[1] - f[0]) for i in top])
    for h in (50, 60):
        on, far = np.abs(at - h * np.round(at / h)) < 1.3, over[top]
        if len(at) > 3 and (on.mean() >= .55 or on.sum() >= 3 and far[on].sum() > .8 * far[far > .6].sum() + 1e-9 and (far > .6).sum() >= 3):       # every line on a multiple of the mains
            hum = h
    free = clear(21)
    free[:10] = free[-10:] = False
    if free.sum() > 1.1 * FPS:
        k = loudness_weight(np.maximum(np.fft.rfftfreq(512, 1 / SR), 20))
        lv = 10 * np.log10((stft(x, 512, HOP)[:len(vm)] ** 2) @ k + 1e-14)
        v = float(np.percentile(lv[vm] if vm.any() else lv, 70))
        up = np.minimum(np.r_[np.zeros(4), np.minimum(lv[4:] - lv[1:-3], lv[4:] - lv[:-4])], lv - v + 60) > 8
        i = np.flatnonzero(up & (lv > v - 30) & free)
        hits = float((np.diff(np.r_[-99, i]) > 6).sum() / (free.sum() / FPS))                    # sharp hits per second of pause. Talk alone stays under 1.7
    kind = "silence" if out.get("under_db", 0) > 60 else "hum" if hum and lines > .8 else "music" if lines >= need and out.get("under_db", 0) < 41 else "drums" if hits >= 2 else "noise"                 # nobody lays music 41 dB under a voice: that is what a filter left of a hum
    if kind == "hum" and out:                         # how loud the hum itself is, without what else there is between the words
        on = np.abs(fq - hum * np.maximum(1, np.round(fq / hum))) < 6
        own = lambda q: 10 * np.log10(float(np.median(G[:, on] @ q[on])) + 1e-14)
        out = dict(under_db=round(mean(V, kw) - own(kw), 1), under_db_phone=round(mean(V, kw * hp) - own(kw * hp), 1))
    return dict(out, kind=kind, lines=round(lines, 2), hits=round(hits, 1), **({"hum_hz": hum} if kind == "hum" else {}))


# ------------------------------------------------------------------ what starts, what holds
def plays(x, vm, near=1.5, need=1.0, cost=9.0):
    """Where music plays in a file with talk: [[from, to], ...] in seconds. A podcast has a tune at the start and the end, a course has none
    in between. In the pauses, second by second, notes leave lines in the spectrum. Two states, and changing between them has a price."""
    n, N = len(vm), 4096
    free = np.flatnonzero(~(np.convolve(vm, np.ones(17), "same") > 0))[::2]
    if len(free) < 12:
        return []
    fq = np.fft.rfftfreq(N, 1 / SR)
    m, y, w, at = (fq > 70) & (fq < 4000), view(np.pad(x, (N // 2, N)), N), np.hanning(N).astype(np.float32), free / FPS
    T = np.arange(0, n / FPS, 1.0)
    a, b, score = np.searchsorted(at, T - near), np.searchsorted(at, T + near), np.zeros(len(T))
    for i in range(0, len(T), 64):                    # a minute at a time
        j = slice(i, i + 64)
        lo, k = a[i], (b - a)[j]
        if k.max() < 3:
            continue
        G = np.log10(np.abs(np.fft.rfft(y[free[lo:b[j].max()] * HOP] * w, axis=1))[:, m] ** 2 + 1e-14)
        c = np.vstack([np.zeros(G.shape[1]), np.cumsum(G, 0)])
        s = (c[b[j] - lo] - c[a[j] - lo]) / np.maximum(k, 1)[:, None]
        over = np.sort(s - np.median(view(np.pad(s, ((0, 0), (25, 25)), mode="edge"), 51, axis=1), -1), 1)[:, -12:].mean(1)
        score[j] = np.where(k >= 3, np.clip((over - need) * 6, -3, 3) * np.minimum(1, k / 12), 0)
    best, back = np.array([0, -cost / 2]), []         # music at the very edge of the file pays half the price at each end
    for v in score:
        go = best[::-1] - cost > best
        back.append(go)
        best = np.where(go, best[::-1] - cost, best) + (-v, v)
    st, path = int((best - (0, cost / 2)).argmax()), []
    for go in back[::-1]:
        path.append(st)
        st = 1 - st if go[st] else st
    d = np.diff(np.r_[0, path[::-1], 0])
    lv = 10 * np.log10((stft(x, 1024, HOP)[:n] ** 2) @ loudness_weight(np.maximum(np.fft.rfftfreq(1024, 1 / SR), 20)) + 1e-9)
    lv = np.maximum(lv, np.percentile(lv[~vm], 99) - 60)

    def border(t, up):                                # the pause where the background changes most
        i = np.arange(max(0, int((t - 6) * FPS)), min(n, int((t + 6) * FPS)))
        i = i[~vm[i]]
        if len(i) < 16:
            return t
        c, k, q = np.cumsum(lv[i]), np.arange(8, len(i) - 8), len(i)
        d = ((c[-1] - c[k - 1]) / (q - k) - c[k - 1] / k) * (1 if up else -1)
        j = int((d * np.sqrt(k * (q - k) / q)).argmax()) if len(k) else 0
        return float((i[k[j] - 1] + i[k[j]]) / 2 / FPS) if len(k) and d[j] >= 4 else t
    out = [[border(T[p] - .5, True) if p else 0.0, border(T[q] - .5, False) if q < len(T) else n / FPS] for p, q in zip(np.flatnonzero(d > 0), np.flatnonzero(d < 0))]
    return [[round(float(p), 2), round(float(q), 2)] for p, q in out if q - p >= 2]


def onsets(M, fq):
    """How much new sound begins in each frame, in three bands: low (kick, bass), mid (snare, chords), high (hats)."""
    W, fc = bank(fq, 32, 10500, 12)
    L = np.log10(1 + 20 * (M @ W))
    r = L[:-2]
    r = np.maximum(r, np.maximum(np.pad(r, ((0, 0), (1, 0)))[:, :-1], np.pad(r, ((0, 0), (0, 1)))[:, 1:]))
    up = np.vstack([np.zeros((2, L.shape[1]), np.float32), np.maximum(L[2:] - r, 0)])
    return np.array([up[:, (fc >= a) & (fc < b)].mean(1) for a, b in ((0, 150), (150, 2500), (2500, 12000))]), W, fc


def hpss(E, th=19, tf=9):
    """Share of each band that holds (chords, voice, bass) rather than strikes (drums, clicks)."""
    A, B, out = np.pad(E, ((th // 2, th // 2), (0, 0)), mode="edge"), np.pad(E, ((0, 0), (tf // 2, tf // 2)), mode="edge"), np.empty_like(E)
    for i in range(0, len(E), 256):
        n = min(256, len(E) - i)
        h, p = nth([A[i + j:i + j + n] for j in range(th)], th // 2), nth([B[i:i + n, j:j + E.shape[1]] for j in range(tf)], tf // 2)
        out[i:i + n] = h ** 2 / (h ** 2 + p ** 2 + 1e-12)
    return out


def low_curve(x, n, lo=32, hi=92):
    """Loudness of the deepest octave and a half, every frame. Speech has almost nothing down there. Filtered in pieces of 24 seconds that overlap
    by more than the filter rings, and kept at a 32nd of the rate, which is plenty for an envelope of notes this low."""
    L, k, pad = 2 ** 19, 32, 2048 * 32
    m, f = L // k // 2, np.fft.rfftfreq(L, 1 / SR)[:L // k // 2]
    keep = (2 / k / (1 + np.exp(np.clip((lo - f) / 2, -50, 50))) / (1 + np.exp(np.clip((f - hi) / 3, -50, 50)))).astype(np.float32)
    out, step = [], L - 2 * pad
    for i in range(0, len(x), step):
        a = max(0, i - pad)
        y = np.zeros(L, np.float32)
        y[a - i + pad:][:min(len(x), i - pad + L) - a] = x[a:i - pad + L]
        Z = np.zeros(2 * m, np.complex64)
        Z[:m] = np.fft.rfft(y)[:m] * keep
        out.append(np.abs(np.fft.ifft(Z))[pad // k:(pad + step) // k].astype(np.float32))
    e = np.concatenate(out)[:-(-len(x) // k)]
    c, at = np.cumsum(np.r_[0, e.astype(np.float64)]), np.arange(n) * (HOP // k)
    a, b = np.clip(at - 3, 0, len(e)), np.clip(at + 4, 0, len(e))
    return ((c[b] - c[a]) / np.maximum(b - a, 1)).astype(np.float32)


def activation(O, vm=None):
    """One curve of "something happens now", evened out so a quiet intro counts as much as a loud chorus."""
    a = np.zeros(O.shape[1], np.float32)
    q = np.ones(O.shape[1], bool) if vm is None or (~vm).sum() < 2 * FPS else ~vm
    for v, w in zip(O, (1.0, 1.0, .6)):
        a += w * v / (v[q].mean() + 1e-6)
    a = np.maximum(a - localmean(a, int(.35 * FPS)), 0)
    return a / (localmean(a, int(3 * FPS)) + .15 * a.mean() + 1e-9)


def tuning(M, df):
    """How far the recording sits from A = 440 Hz, in semitones."""
    a, b = int(110 / df), int(2200 / df)
    S = M[:, a:b]
    r, c = np.nonzero((S[:, 1:-1] > S[:, :-2]) & (S[:, 1:-1] >= S[:, 2:]) & (S[:, 1:-1] > .1 * S.max(1, keepdims=True)))
    if len(r) < 20:
        return 0.0
    c = c + 1
    l, m, h = (np.log(S[r, c + d] + 1e-9) for d in (-1, 0, 1))
    f = (a + c + .5 * (l - h) / (l - 2 * m + h - 1e-9)) * df
    return float(np.angle((S[r, c] * np.exp(2j * np.pi * 12 * np.log2(f / 440))).sum()) / (2 * np.pi))


def note_model(df, nb, tune, s=.7, harm=10):
    """What each note looks like on a scale of 3 steps per semitone, overtones included."""
    fb = 440 * 2 ** ((np.arange((HI + 24 - LO) * 3) / 3 + LO - 1 / 3 - 69 + tune) / 12)
    fb, bins = fb[fb < SR / 2 * .95], np.arange(nb) * df
    B, D = np.zeros((nb, len(fb)), np.float32), np.zeros((nb, HI - LO + 1), np.float32)
    for k in range(1, len(fb) - 1):
        B[:, k] = np.maximum(0, 1 - np.abs(bins - fb[k]) / max(fb[k + 1] - fb[k], df))
    B /= B.sum(0) + 1e-9
    for i in range(HI - LO + 1):
        for h in range(1, harm + 1):
            u = np.abs(bins - h * 440 * 2 ** ((LO + i - 69 + tune) / 12)) / df
            D[u < 2, i] += s ** (h - 1) * np.cos(np.pi * u[u < 2] / 4) ** 2
    return B, B.T @ D


def notes(x, vm=None):
    """How strongly each note sounds over time (frames x 73), overtones explained away by non-negative least squares.
    Under speech, only what holds for a second is believed: chords do, syllables do not."""
    M, df = stft(x, NC, HC), SR / NC
    v = None if vm is None else np.interp(np.arange(len(M)) * HC / HOP, np.arange(len(vm)), vm.astype(float)) > .3
    tune = tuning(M if v is None else M[~v] if (~v).sum() > 40 else pct(M, 23, .2), df)
    B, D = note_model(df, M.shape[1], tune)
    Y = np.zeros((len(M), B.shape[1]), np.float32)
    for k in range(B.shape[1]):                       # each note looks at a few bins only
        i = np.flatnonzero(B[:, k])
        if len(i):
            Y[:, k] = M[:, i[0]:i[-1] + 1] @ B[i[0]:i[-1] + 1, k]
    del M
    if v is not None:
        Y = np.where(v[:, None], pct(Y, 23, .2), Y)
    w = view(np.pad(Y, ((0, 0), (18, 18)), mode="reflect"), 37, axis=1)
    w = [np.vstack([fn(w[i:i + 1024], axis=-1) for i in range(0, len(w), 1024)]) for fn in (np.mean, np.std)]
    Y = np.maximum(Y - w[0], 0) / (w[1] + .02 * np.percentile(Y.max(1), 95) + 1e-9) ** .7
    D = D / (np.linalg.norm(D, axis=0) + 1e-9)
    G, C = D.T @ D, np.maximum(Y @ D, 0)
    A = C + 1e-6
    for _ in range(50):
        A *= C / (A @ G + .02)
    p = np.arange(LO, HI + 1)
    wt, wb = np.clip((p - 45) / 9, 0, 1) * np.clip((94 - p) / 14, 0, 1), np.clip((57 - p) / 9, 0, 1)
    T, Bc = np.zeros((len(A), 12), np.float32), np.zeros((len(A), 12), np.float32)
    for i, q in enumerate(p):
        T[:, q % 12] += A[:, i] * wt[i]
        Bc[:, q % 12] += A[:, i] * wb[i]
    return A, T, Bc, tune


def analyse(x, talk=None):
    """Everything measured frame by frame. x: mono. talk: (speech per frame, phrases, clear frames) or None."""
    gain = float(np.sqrt((x ** 2).mean())) + 1e-9
    y = x / gain * .1
    M, fq = stft(y, NW, HOP), np.fft.rfftfreq(NW, 1 / SR)
    n = len(M)
    O, W, fc = onsets(M, fq)
    E = (M ** 2) @ W
    H = hpss(E)
    vm, seg, clear = talk if talk else (None, [], np.ones(n, bool))
    if vm is not None and (len(vm) != n or vm.mean() < .05):
        vm, seg, clear = None, [], np.ones(n, bool)
    b = lambda X, lo, hi: X[:, (fc >= lo) & (fc < hi)].sum(1)
    P, deep = E * (1 - H), low_curve(y, n)
    lin, lo = np.sqrt(b(E, 30, 130)), db(b(E, 30, 130))
    fall = lambda c, k: np.maximum(c - np.pad(c, (0, k), mode="edge")[k:], 0)
    kick = rise(lin, 3) * np.clip(fall(lo, 12) / 6, 0, 1)                                        # a kick dies fast, a bass note does not
    snare = rise(np.sqrt(b(P, 180, 500))) + rise(np.sqrt(b(P, 1500, 6000)))
    hat = rise(np.sqrt(b(E, 6500, 11000)))
    late, early = lambda z, k: np.r_[z[k:], np.zeros(k, np.float32)], lambda z, k: np.r_[np.zeros(k, np.float32), z[:-k]]
    pw = (M ** 2).sum(1)
    rms = float(np.sqrt((pw if vm is None or clear.sum() < 2 * FPS else pw[clear]).mean())) + 1e-9     # the music's own level, not the speaker's
    g1, g2, g3 = grit(M, fq, 1000, 2500), grit(M, fq, 2500, 5500), grit(M, fq, 5500, 10500)
    lasts = np.maximum(np.minimum(late(g2, 4), late(g2, 6)) - early(g2, 4), 0) / rms                  # a snare or clap is noise that holds for 70 ms
    tick = rise(g3, 3) / rms                          # a kick's click is gone after 30
    wide = lambda v: pick(v, np.arange(n), 2)
    crack = np.minimum(np.minimum(lasts / .03, wide(tick) / .065), wide(rise(g1, 3)) / rms / .09)     # and it reaches down to 1 kHz, an open hat does not
    keep = np.maximum(np.minimum(late(g3, 4), late(g3, 6)) - early(g3, 4), 0) / (pick(g3, np.arange(n), 3) - early(g3, 4) + .02 * g3.max() + 1e-9)
    ring = crack * np.clip(keep / .35, 0, 1)          # a snare keeps a third or more of its hiss after 70 ms, a closed hat on top of a kick does not
    thump = rise(np.sqrt(b(P, 30, 75)), 3)
    boom = np.minimum(kick / rms / .5, wide(thump) / rms / .14)                                       # a quick low hit and a deep one. Old records reach .15, a snare roll stays under .10
    if vm is not None:                                # a snare needs 70 ms without speech to be believed
        ok = np.convolve(~clear, np.ones(11), "same") < .5
        crack, ring, tick = np.where(ok, crack, 0), np.where(ok, ring, 0), np.where(clear, tick, 0)
    S = dict(n=n, dur=len(x) / SR, gain=gain, crack=crack, ring=ring, tick=tick / .05, boom=boom, thump=thump, fc=fc, E=E, H=H, vm=vm, voice=seg, clear=clear, deep=deep, rawsnare=snare, rawhat=hat)
    if vm is not None:                                # under speech trust only what speech cannot fake: the deep lows
        q = ~vm if (~vm).sum() > 2 * FPS else np.ones(n, bool)
        kr = rise(20 * np.log10(deep + .02 * np.percentile(deep, 95) + 1e-9), 3)
        O = O.copy()
        O[0] = np.where(vm, kr / (kr[q].mean() + 1e-6) * O[0][q].mean(), O[0])
        O[1], O[2] = np.where(vm, .12 * O[1], O[1]), np.where(vm, .25 * O[2], O[2])
        kk = rise(deep, 3) * np.clip(fall(20 * np.log10(deep + 1e-6), 12) / 6, 0, 1)
        kick = kk / (np.percentile(kk, 98) + 1e-9) * np.percentile(kick[q], 98)
        snare, hat = np.where(vm, .3 * snare, snare), np.where(vm, .6 * hat, hat)
    del M, P                                          # the two biggest, and not needed again
    A, T, B, tune = notes(y, vm)
    e = np.sqrt(E.sum(1))
    S.update(a=activation(O, vm), live=float(np.percentile(O.sum(0), 99)), kick=kick, snare=snare, hat=hat, bass=rise(np.sqrt(b(E * H, 35, 110 if vm is not None else 220)), 4),
             e=e if vm is None else np.where(vm, np.median(e[~vm]) if (~vm).any() else 1, e), hi=np.sqrt(b(E, 5000, 12000)), A=A, T=T, B=B, tune=tune,
             low=smooth(O[0] / (O[0].mean() + 1e-9), 3), mid=smooth(O[1] / (O[1].mean() + 1e-9), 3))
    return S


# ------------------------------------------------------------------ pulse: tempo, beats, bars
TEMPI = 50 * 2 ** (np.arange(0, np.log2(230 / 50) * 60) / 60)
LIVE = .1                                             # a held test tone measures 0.007, the calmest pad 0.23
W_ON = np.array([1.5, .5, .4, .7, .1, .8, 2.1, 2.2, .6])                                         # on the beat, not between beats
W_BAR = np.array([[1.4, -.2, .1, -.6, .1, .9, .65, .5, .2], [-.4, .5, -.1, .2, 0, -.3, -.25, .2, .1],
                  [-.5, -.7, 0, .1, 0, -.35, -.15, 0, -.3], [-.5, .4, 0, .3, -.1, -.25, -.25, -.7, 0]])
# rows: beats 1 to 4. columns: kick, snare, bass, hat, accent, chord change, root change, energy step, crash. Learned from ~150 songs.


def repeats(a, win=8.0, top=6.5):
    """How well the track repeats itself after every possible gap, averaged over 8-second windows."""
    n, m = int(win * FPS), int(top * FPS)
    a = smooth(a, 5)
    a, L, out = np.pad(a, (0, max(0, n + m - len(a)))), 2 ** int(np.ceil(np.log2(n + m))), []
    for i in range(0, max(1, len(a) - n + 1), int(FPS)):
        s = a[i:i + n] - a[i:i + n].mean()
        r = np.fft.irfft(np.abs(np.fft.rfft(s, L)) ** 2)[:m]
        out.append(r / (n - np.arange(m)).clip(n * .25) * n / (r[0] + 1e-9))
    return np.mean(out, 0)


def exact(a, bpm):
    """Machine-steady? Finds the one constant tempo that fits the whole track, and how well 8-second windows agree with it."""
    T, t, a = len(a) / FPS, np.arange(len(a)) / FPS, a - a.mean()
    f = bpm / 60 * (1 + np.linspace(-.035, .035, int(np.clip(.07 * bpm / 60 * T * 8, 41, 600))))
    q, s, mid = 8, 0, bpm / 60                        # turn to the middle tempo first, then eight frames count as one: the same sums, eight times fewer
    for h, w in ((1, 1), (2, .8), (4, .4)):
        z = a * np.exp(-2j * np.pi * h * mid * t)
        z = np.add.reduceat(z, np.arange(0, len(z), q))
        off = h * (f - mid)
        s = s + w * np.abs(np.exp(-2j * np.pi * np.outer(off, (np.arange(len(z)) * q + (q - 1) / 2) / FPS)) @ z) / np.sinc(off * q / FPS)
    k, fb = int(s.argmax()), 0
    if 0 < k < len(f) - 1:
        fb = .5 * (s[k - 1] - s[k + 1]) / (s[k - 1] - 2 * s[k] + s[k + 1] + 1e-12) * (f[1] - f[0])
    fb, n = f[k] + fb, int(8 * FPS)
    z = a * np.exp(-2j * np.pi * 2 * fb * t)
    z = np.array([z[i:i + n].sum() for i in range(0, max(1, len(a) - n + 1), n // 2)])
    return float(fb * 60), float(np.abs(z.sum()) / (np.abs(z).sum() + 1e-9))


def track(a, bpm, tight=250):
    """Beat by beat, for playing that breathes or changes tempo a little from part to part: strong starts, evenly spaced, small drift allowed."""
    s, P = smooth(a, 5), FPS * 60 / bpm
    s = s / (s.std() + 1e-9)
    n = len(s)
    C, B = s.astype(np.float64).copy(), np.full(n, -1)
    for i in range(int(.6 * P) + 1, n):
        lo, hi = max(int(i - 1.6 * P), 0), int(i - .6 * P)
        v = C[lo:hi + 1] - tight * np.log((i - np.arange(lo, hi + 1)) / P) ** 2
        k = int(v.argmax())
        if v[k] > 0:
            C[i] += v[k]
            B[i] = lo + k
    i, out = (n - 1 - int(P) + int(C[n - int(P) - 1:].argmax()) if n > P + 2 else int(C.argmax())), []
    while i >= 0:
        out.append(i)
        i = B[i]
    return np.array(out[::-1]) / FPS


def cues(S, b):
    """What happens at each beat, relative to this track's own average."""
    b, n = np.asarray(b), len(S["a"])
    i = np.clip(np.round(b * FPS).astype(int), 0, n - 1)
    P, out = np.median(np.diff(i)) if len(i) > 2 else 43, []
    for k in ("kick", "snare", "bass", "hat"):
        v = pick(S[k], i, 3)
        out.append(np.sqrt(v / (v.mean() + 1e-9)))
    out.append(pick(smooth(S["a"], 3), i, 2) / (S["a"].mean() * 3 + 1e-9))
    for C in (S["T"], S["B"]):
        c, w = np.cumsum(np.vstack([np.zeros(12), unit(C)]), 0), max(2, int(P / FPS * FPC))
        j = np.clip(np.round(b * FPC).astype(int), 0, len(C))
        v = 1 - (unit(c[np.clip(j + w, 0, len(C))] - c[j]) * unit(c[j] - c[np.clip(j - w, 0, len(C))])).sum(1)
        if len(v) > 1:
            v[0] = v[1:].mean()
        out.append(v / (v.mean() + 1e-3))
    for k, span in (("e", 4), ("hi", 1)):
        c, w = np.cumsum(np.r_[0, 20 * np.log10(S[k] + 1e-3 * S[k].max() + 1e-9)]), int(P * span)
        f, g = np.clip(i + w, 0, n), np.clip(i - w, 0, n)
        d = np.clip((c[f] - c[i]) / np.maximum(f - i, 1) - (c[i] - c[g]) / np.maximum(i - g, 1), 0, 15)
        d[:1] = 0
        peak = np.array([d[q] >= d[max(0, q - 2):q + 3].max() - 1e-6 for q in range(len(d))])
        out.append(np.where(peak & (d > 1.5), d, 0) / 3)
    return np.array(out).T


def evenness(S, b):
    """Low when every second beat is only a light subdivision: then people tap the slower beat."""
    i = np.round(b * FPS).astype(int)
    i = i[i < len(S["a"])]
    if len(i) < 8:
        return 1.0
    v = pick(S["mid"], i, 1) + .5 * pick(S["low"], i, 1)
    e, o = v[::2].mean(), v[1::2].mean()
    return float(min(e, o) / (max(e, o) + 1e-9))


def sway(a, bpm):
    """Does the tempo move from part to part? How much better short stretches follow a beat when each may choose its own tempo,
    neighbours agreeing. Steady music stays under 1.08, with a voice on top too. Music written to scenes lies at 1.1 to 1.6."""
    s, w, q, C = smooth(a, 3), int(7 * FPS), FPS * 60 / bpm / np.linspace(.93, 1.07, 57), []
    for i in range(0, max(1, len(s) - w // 2), w // 2):
        v = s[i:i + w]
        if len(v) >= 4 * FPS and v.std() > 1e-6:
            C.append([v[np.minimum(np.round(np.arange(0, p, 1.0)[:, None] + np.arange(int(len(v) / p)) * p).astype(int), len(v) - 1)].mean(1).max() for p in q])
    C = np.array([np.mean(C[max(0, i - 1):i + 2], 0) for i in range(len(C))]).reshape(-1, 57)
    return float(C.max(1).mean() / (C[:, 28].mean() + 1e-9)) if len(C) else 1.0


def lay(S, bpm):
    """Beat times on one constant grid. On-beat and off-beat are told apart by kick, chord changes and energy steps."""
    s, P, dur = smooth(S["a"], 3), 60 / bpm, len(S["a"]) / FPS
    ph, k, t = np.arange(0, P, .5 / FPS), np.arange(int(dur / P) + 1) * P, np.arange(len(s)) / FPS
    p = ph[int(np.argmax([np.interp(k + q, t, s, right=0).mean() for q in ph]))]
    alt = (p + P / 2) % P
    X = cues(S, np.arange(min(p, alt), dur - .02, P / 2))
    v = float((X[::2].mean(0) - X[1::2].mean(0)) @ W_ON)
    return np.arange(p if abs(v) < .15 else min(p, alt) if v > 0 else max(p, alt), dur - .02, P)


def follow(a, b):
    """Nudge a constant grid onto playing that breathes a little: each beat takes the offset its neighbourhood agrees on (up to 50 ms)."""
    s, i, d = smooth(a, 3), np.round(b * FPS).astype(int), np.arange(-4, 5)
    v = np.array([s[np.clip(i + k, 0, len(s) - 1)] for k in d])                                  # offsets x beats
    c = np.cumsum(np.pad(v, ((0, 0), (1, 0))), 1)
    n, off = len(b), np.zeros(len(b))
    for k in range(n):
        p, q = max(0, k - 4), min(n, k + 5)
        off[k] = d[int((c[:, q] - c[:, p] - .02 * np.abs(d) * (q - p)).argmax())]
    return b + np.convolve(np.pad(off, 2, mode="edge"), np.ones(5) / 5, "valid") / FPS


def on_off(a, b, bpm):
    """How much more happens on the beats than between them. Real beats measure 2.6 and up, beatless pads under speech 2.2 and down."""
    s, P = smooth(a, 3), 60 / bpm
    at = lambda t: s[np.clip(np.round(t * FPS).astype(int), 0, len(s) - 1)].mean()
    return float(at(b) / (np.mean([at(b + P * q) for q in (.13, .37, .63, .87)]) + 1e-9))


def shows(S, *grids):
    """Under a voice, a second opinion: do these beats also stand out in what speech cannot touch, the frames between words or the deep lows?"""
    low = 20 * np.log10(S["deep"] + .02 * np.percentile(S["deep"], 95) + 1e-9)
    up = lambda v: smooth(np.maximum(np.diff(v, prepend=v[:1]), 0), 3)
    top = lambda c, t, ok: [c[max(0, i - 3):i + 4].max() for i in np.clip(np.round(t * FPS).astype(int), 0, S["n"] - 1) if ok[i]]
    best = []
    for c, ok in ((up(np.log(S["E"].sum(1) + 1e-3)), S["clear"]), (up(low), np.ones(S["n"], bool))):
        r = [(top(c, b, ok), top(c, b[:-1] + np.diff(b) / 2, ok)) for b in grids]                 # on the beats, half way between them
        best.append(min((np.mean(x) + 1e-9) / (np.mean(y) + 1e-9) if len(x) > 3 and len(y) > 3 else 0 for x, y in r))
    return best[0] >= 2 or best[1] >= 1.4             # 70 beatless beds under a voice reached 1.7 and 1.3


def count(L, b, early):
    """1 2 3 4 1 2 3 4 over the beats. A skipped or added beat must earn its place. early: what it costs at each beat to start a bar before the last one is full."""
    n, meter = L.shape
    V, bk = L[0].copy(), np.zeros((n, meter), int)
    V[0] += 2 * (b[0] < .12)                          # a file that begins on a hit usually begins on "one"
    for i in range(1, n):
        st, jp = np.roll(V, 1), np.full(meter, V.max() - 16)
        jp[0] = V.max() - early[i]                    # music cut to scenes starts a bar early; landing on 2, 3 or 4 is a mistake
        bk[i] = np.where(st >= jp, (np.arange(meter) - 1) % meter, int(V.argmax()))
        V = np.maximum(st, jp) + L[i]
    p = [int(V.argmax())]
    for i in range(n - 1, 0, -1):
        p.append(int(bk[i][p[-1]]))
    return np.array(p[::-1])


def real_beat(S, bpm, q):
    """Something to tap to, or a sound that only happens to repeat? q: how well it repeats. Speech repeats itself by chance, the more so the shorter the piece."""
    ex, R = exact(S["a"], bpm)
    grid, dur = lay(S, ex), S["dur"]
    grip, also = on_off(S["a"], grid, ex), lambda: shows(S, grid, track(S["a"], bpm))
    if S["vm"] is None:
        return grip >= 5 if dur < 14 else q >= .45 or R >= .85 and grip >= 4 or q >= .3 and grip >= 3.5
    if dur < 24:
        return q >= np.interp(dur, (8, 12, 18), (.3, .25, .22)) and (grip >= 5 or grip >= 3 and also())
    return q >= .22 or q >= .1 and grip >= 4.2 or q >= .08 and also()


def pulse(S):
    """Tempo, every beat, beats per bar and which beat is "one". None when there is nothing to tap to."""
    if S["live"] < LIVE:                              # one held tone: nothing ever starts
        return None
    ac, m = repeats(S["a"]), np.arange(int(6.5 * FPS))
    g = lambda k: np.interp(FPS * 60 / TEMPI * k, m, ac, right=0)
    raw = g(1) + .5 * g(2) + .25 * np.maximum(g(3), g(4)) + .5 * g(4)
    k = int((np.maximum(raw, 0) * np.exp(-.5 * (np.log2(TEMPI / 112) / .85) ** 2)).argmax())
    bpm, q = float(TEMPI[k]), float(raw[k])
    if (q < .45 or S["dur"] < 24) and not real_beat(S, bpm, q):
        return None
    for _ in range(2):
        ex, R = exact(S["a"], bpm)
        steady = R >= .985 or sway(S["a"], ex) < 1.08                                            # else each part keeps its own tempo: music written to scenes, or live playing
        b = lay(S, ex) if steady else track(S["a"], bpm)
        if steady and R < .985:
            b = follow(S["a"], b)
        if bpm > 95 and evenness(S, b) < np.clip(.22 + (bpm - 108) * .018, .22, .555):
            bpm /= 2
            continue
        break
    if len(b) < 4:
        return None
    bpm = ex if steady else 60 / float(np.median(np.diff(b)))
    X, n = cues(S, b), len(b)
    Z = (X[:, :7] - X[:, :7].mean(0)) / (X[:, :7].std(0) + 1e-6)
    lag = lambda L: float((Z[:-L] * Z[L:]).mean()) if n > 2 * L + 4 else 0.0
    ms = {4: max(lag(4), lag(8), lag(2) if lag(4) > .1 else 0) + .06, 3: max(lag(3), lag(6)), 5: lag(5) - .1, 7: lag(7) - .1}
    if ms[3] > ms[4] and lag(6) - max(lag(4), lag(8)) < .03:
        ms[3] = 0
    meter = max(ms, key=ms.get)
    W = W_BAR if meter == 4 else np.vstack([W_BAR[0], np.tile(np.r_[W_BAR[1:].mean(0)[0], .25, W_BAR[1:].mean(0)[2:]], (meter - 1, 1))])
    pos, sure = np.arange(n) % meter, 0.0
    if n >= 2 * meter:
        L = (X - X.mean(0)) @ W.T
        L = L - L.mean(1, keepdims=True)
        v = np.array([L[np.arange(n), (np.arange(n) - p) % meter].sum() for p in range(meter)])
        sure = float(1 / np.exp((v - v.max()) / np.sqrt(n) * 2).sum())
        pos = count(L, b, np.full(n, 12.0 if steady else 5.0))
    else:
        L = None
    return dict(bpm=bpm, steady=steady, beat=q, b=b, meter=meter, pos=pos, sure=sure, _L=L)


def bar_lines(S, o):
    """Start of every bar in seconds, plus the end. Music without a beat is cut in 2-second blocks."""
    dur = S["dur"]
    if o is None:
        return np.arange(0, max(dur - .7, .1), 2.0).tolist() + [dur]
    d, bar = o["b"][o["pos"] == 0].tolist(), 60 / o["bpm"] * o["meter"]
    if len(d) < 2:
        return np.arange(0, max(dur - .7, .1), bar).tolist() + [dur]
    while d[0] > .75 * bar:
        d.insert(0, d[0] - bar)
    if d[0] > .4 * bar:
        d.insert(0, 0.0)
    else:
        d[0] = max(d[0], 0.0) if d[0] > .12 else 0.0
    while dur - d[-1] > 1.6 * bar:
        d.append(d[-1] + bar)
    if dur - d[-1] < .3 * bar and len(d) > 1:
        d.pop()
    return d + [dur]


# ------------------------------------------------------------------ harmony: chords, loop, key, scale
QUAL = {"": (0, 4, 7), "m": (0, 3, 7)}
CH = [(r, q) for q in QUAL for r in range(12)]
NAME = [NOTES[r] + q for r, q in CH]
PROF = (([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88], [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]),
        ([.748, .060, .488, .082, .670, .460, .096, .715, .104, .366, .057, .400], [.712, .084, .474, .618, .049, .460, .105, .747, .404, .067, .133, .330]))
SCALES = [("major", "Sankarabharanam", (0, 2, 4, 5, 7, 9, 11)), ("natural minor", "Natabhairavi", (0, 2, 3, 5, 7, 8, 10)),
          ("harmonic minor", "Keeravani", (0, 2, 3, 5, 7, 8, 11)), ("Dorian", "Kharaharapriya", (0, 2, 3, 5, 7, 9, 10)),
          ("Mixolydian", "Harikambhoji", (0, 2, 4, 5, 7, 9, 10)), ("Phrygian", "Hanumatodi", (0, 1, 3, 5, 7, 8, 10)),
          ("Lydian", "Kalyani", (0, 2, 4, 6, 7, 9, 11)), ("double harmonic", "Mayamalavagowla", (0, 1, 4, 5, 7, 8, 11)),
          ("Phrygian dominant", "Vakulabharanam", (0, 1, 4, 5, 7, 8, 10)), ("melodic minor", "Gowrimanohari", (0, 2, 3, 5, 7, 9, 11)),
          ("major pentatonic", "Mohanam", (0, 2, 4, 7, 9)), ("minor pentatonic", "Suddha Dhanyasi", (0, 3, 5, 7, 10)),
          ("pentatonic", "Abhogi", (0, 2, 3, 5, 9)), ("pentatonic", "Hindolam", (0, 3, 5, 8, 10)), ("pentatonic", "Hamsadhwani", (0, 2, 4, 7, 11))]


def chord_scores(T, Bc, seg):
    TT, TB = np.zeros((24, 12)), np.zeros((24, 12))
    for k, (r, q) in enumerate(CH):
        for j, i in enumerate(QUAL[q]):
            TT[k, (r + i) % 12], TB[k, (r + i) % 12] = 1, (1, .25, .35)[j]
    f = lambda C: np.array([C[min(a, len(C) - 1):max(b, a + 1)].mean(0) for a, b in seg])
    return unit(f(T) ** .7) @ unit(TT).T + .5 * (unit(f(Bc) ** .7) @ unit(TB).T)


def decode_chords(S, change=.2):
    n, I = len(S), np.arange(24)
    V, bk = S[0].copy(), np.zeros((n, 24), int)
    for i in range(1, n):
        j = int(V.argmax())
        st = V >= V[j] - change
        bk[i], V = np.where(st, I, j), np.where(st, V, V[j] - change) + S[i]
    p = [int(V.argmax())]
    for i in range(n - 1, 0, -1):
        p.append(int(bk[i][p[-1]]))
    return np.array(p[::-1])


def loop_fill(S, meter, clear, lo=.15, hi=.8, need=.6):
    """Listeners fill a masked bar from memory of the loop. If the harmony repeats every 2, 4, 8 or 16 bars, the repeats vote."""
    n, w = len(S), .15 + clear
    Z = S - S.mean(1, keepdims=True)
    Z, r, bars = Z / (np.linalg.norm(Z, axis=1, keepdims=True) + 1e-9), 0.0, None
    for q in (1, 2, 4, 8, 16):
        P = q * meter
        if n < 2 * P:
            break
        ww = np.minimum(w[:-P], w[P:])
        c = float(((Z[:-P] * Z[P:]).sum(1) * ww).sum() / (ww.sum() + 1e-9))
        if c > r + (.06 if bars else 0):
            r, bars = c, q
    if bars is None or r < need:
        return S, None, r
    P, g, out = bars * meter, (lo + (hi - lo) * (1 - clear))[:, None], S.copy()
    for k in range(P):
        i = np.arange(k, n, P)
        out[i] = (1 - g[i]) * S[i] + g[i] * (S[i] * w[i, None]).sum(0) / w[i].sum()
    return out, bars, r


KW = (.4, .3, .1)                                    # weight of: time spent on the chord, phrase starts, the very first chord


def find_key(T, Bc, path, dur, starts):
    """Key from the notes in use, the chords the music rests on, and the chord each 4-bar phrase starts from."""
    c, b, s = unit(T).sum(0), unit(Bc).sum(0), np.zeros(24)
    for j in (0, 1):
        for r in range(12):
            s[j * 12 + r] = zs(c) @ zs(np.mean([zs(np.roll(p[j], r)) for p in PROF], 0)) / 12 + .1 * zs(b)[r] / 4
    if len(path):
        s += KW[0] * np.bincount(path, weights=dur, minlength=24) / (np.sum(dur) + 1e-9)
        if len(starts):
            s += KW[1] * np.bincount(starts, minlength=24) / len(starts)
            s[starts[0]] += KW[2]
    return s, np.argsort(-s)


FLAT = {"C#": "Db", "D#": "Eb", "G#": "Ab", "A#": "Bb"}


def flats(k): return k % 12 in ((0, 2, 3, 5, 7, 10) if k >= 12 else (1, 3, 5, 8, 10))


def spell(name, flat):
    """Write notes the way the key is written: Bb, not A#, in F major."""
    return "|".join(" ".join(FLAT.get(w[:2], w[:2]) + w[2:] if w[1:2] == "#" else w for w in part.split(" ")) for part in name.split("|")) if flat else name


def modal(T):
    """For one melodic line without chords (a raga, a flute, a voice): the note it lives on and the scale it uses. None unless clear."""
    h = np.sqrt(unit(T)).mean(0)
    best = max(((scale_of(T, t, True), t) for t in range(12)), key=lambda v: v[0][0][0] + .6 * h[v[1]] / h.max())
    (sc, west, ind, use), gap = best[0]
    return (best[1], west, ind, 3 in use) if h[best[1]] > .95 * h.max() and sc >= 1.0 and gap >= .3 else None


def key_name(k): return spell(NOTES[k % 12], flats(k)) + (" minor" if k >= 12 else " major")


def scale_of(T, tonic, minor):
    """Which notes are really in use, counted from the home note, and the scale they make (Western and Carnatic name)."""
    h = np.roll(np.sqrt(unit(T)).mean(0), -tonic)
    h = h / (h.max() + 1e-9)
    z = zs(h)
    best = sorted(((float(z[list(s)].mean() - np.delete(z, list(s)).mean()) - (.0 if (3 in s) == minor or 4 not in s and 3 not in s else .5), w, c, s) for w, c, s in SCALES),
                  key=lambda v: -v[0])
    return best[0], best[0][0] - best[1][0]


def harmony(S, o, L):
    """Chord on every beat (or half second), the loop it makes, and the key."""
    if o is not None:
        b = o["b"]
        m, bar_of = o["meter"], np.clip(np.searchsorted(L, b + .02) - 1, 0, len(L) - 2)
    else:
        b = np.arange(0, S["dur"] - .1, .5)
        m, bar_of = 4, np.clip(np.searchsorted(L, b + .02) - 1, 0, len(L) - 2)
    e = np.r_[b[1:], min(S["dur"], b[-1] + (b[-1] - b[-2] if len(b) > 1 else .5))]
    seg = [(int(p * FPC), int(q * FPC)) for p, q in zip(b, e)]
    clear = np.array([S["clear"][int(p * FPS):max(int(q * FPS), int(p * FPS) + 1)].mean() if int(p * FPS) < S["n"] else 0 for p, q in zip(b, e)])
    C = chord_scores(S["T"], S["B"], seg)
    loud = np.array([S["T"][min(p, len(S["T"]) - 1):max(q, p + 1)].sum(1).mean() for p, q in seg])
    C2, loop, r = loop_fill(C, m, np.nan_to_num(clear)) if o is not None else (C, None, 0.0)
    p = decode_chords(C2)
    st = np.sort(C2, 1)
    first = np.array([k for k in range(len(b)) if o is not None and o["pos"][k] == 0 and bar_of[k] % 4 == 0], int)
    s, order = find_key(S["T"], S["B"], p, (e - b) * (loud > .15 * np.percentile(loud, 90)), p[first] if len(first) else p[:1])
    runs = []
    for t, k, q in zip(b, p, loud):
        if q < .06 * np.percentile(loud, 90):
            k = -1
        if not runs or runs[-1][1] != k:
            runs.append([round(float(t), 2), int(k)])
    return dict(beats=b, path=p, bar_of=bar_of, loop=loop, loop_fit=r, key=int(order[0]), alt=int(order[1]), key_gap=float(s[order[0]] - s[order[1]]),
                sure=float(np.median(st[:, -1] - st[:, -2])), runs=[[t, NAME[k] if k >= 0 else "-"] for t, k in runs], scores=C2, starts=first)


def bar_chords(Hm, n, meter):
    """Chord names per bar; two only when the halves clearly disagree."""
    out = []
    for k in range(n):
        i = np.flatnonzero(Hm["bar_of"] == k)
        if not len(i):
            out.append("-")
            continue
        C, h = Hm["scores"][i], len(i) // 2
        w = np.r_[.5, np.ones(len(i) - 1)][:, None]   # the first beat still carries the last chord's tail
        one = (C * w).sum(0)
        if len(i) >= 4:
            p, q = (C[:h] * w[:h]).sum(0), C[h:].sum(0)
            if p.argmax() != q.argmax() and p.max() + q.max() > one.max() + .16 * len(i):
                out.append(NAME[int(p.argmax())] + " " + NAME[int(q.argmax())])
                continue
        out.append(NAME[int(one.argmax())])
    return out


# ------------------------------------------------------------------ arrangement: layers bar by bar, sections
LANES = ("kick", "snare", "hat", "sub", "bass", "chords", "air")


def loudness_weight(fc): return 1 / (1 + (38 / fc) ** 4) * (1 + 1.51 / (1 + (1700 / fc) ** 4))   # roughly ITU-R BS.1770's K curve


def per_bar(S, L, o):
    """One row per bar: level, tone bands, layers, harmony. Bars full of speech are read at each band's quiet moments; bars that hold
    both words and gaps teach how much power speech adds there, and that much is taken off again."""
    fc, H, ok, vm = S["fc"], S["H"], S["clear"], S["vm"]
    i = np.clip(np.round(np.array(L) * FPS).astype(int), 0, S["n"])
    bars, E = [(a, max(b, a + 1)) for a, b in zip(i[:-1], i[1:])], S["E"]
    sub = S["deep"] ** 2
    if vm is not None:
        F = np.hstack([E, sub[:, None]])
        Em, own, pair = F.copy(), [], []
        low = lambda v: np.r_[np.percentile(v[:, :-1], 22, axis=0), np.percentile(v[:, -1:], 55, axis=0)] + 1e-9
        for k, (a, b) in enumerate(bars):
            c = ok[a:b]
            if c.mean() > .6:
                own.append(F[a:b][c].mean(0) / low(F[a:b][c]))
            if c.sum() >= 12 and (~c).sum() >= 20:
                pair.append((low(F[a:b][~c]), F[a:b][c].mean(0)))
            elif (~c).mean() > .8 and 0 < k < len(bars) - 1:
                pair += [(low(F[a:b]), F[p:q][ok[p:q]].mean(0)) for p, q in (bars[k - 1], bars[k + 1]) if ok[p:q].mean() > .8]
        own = np.clip(np.median(own, 0), 1, 12) if len(own) >= 2 else np.full(F.shape[1], 2.6)  # how far this music's average sits above its quiet moments
        bias = np.median([db(p) - db(m) for p, m in pair], 0) if len(pair) >= 2 else np.full(F.shape[1], 1.0)
        extra = np.maximum(np.median([own * p - m for p, m in pair], 0), 0) if len(pair) >= 2 else np.zeros(F.shape[1])      # the floor of power speech adds
        for a, b in bars:
            c = ok[a:b]
            if b - a >= 4:
                q = low(F[a:b])                       # two estimates, one too low when the music is loud, one when it is soft: meet half way
                Em[a:b] = F[a:b][c].mean(0) if c.sum() >= max(12, .25 * (b - a)) else np.sqrt(q * 10 ** (-bias / 10) * np.maximum(own * q - extra, .06 * own * q))
        E, sub = Em[:, :-1], Em[:, -1]
    sel, kw = lambda X, a, b: X[:, (fc >= a) & (fc < b)].sum(1), loudness_weight(fc)
    e, h = np.array([E[a:b].mean(0) for a, b in bars]), np.array([(E[a:b] * H[a:b]).mean(0) for a, b in bars])
    lev = db((e * kw).sum(1))
    lanes, shape, p92 = {}, {}, lambda v: np.percentile(v, 92)
    hit = lambda v: np.array([np.sort(v[a:max(b, a + 4)])[-4:].mean() for a, b in bars])
    for k in ("kick", "snare", "hat"):                # shape: how the arrangement moves, for finding sections and drops
        v = hit(S[k])
        shape[k] = 20 * np.log10(v / (p92(v) + 1e-9) + 1e-3)
    snare = pick(S["crack"], np.arange(S["n"]), 6) > max(1, .75 * np.percentile(S["crack"], 97))
    drum = dict(kick=S["boom"] if vm is None else S["kick"], snare=S["crack"], hat=np.where(snare | (pick(S["boom"], np.arange(S["n"]), 4) > 1), 0, S["tick"]))
    top, sure = hit(S["tick"]), {}
    real = top > 1.35                                 # piano and plucked notes stay under this in 19 bars of 20, any drum is over it
    for k, c in drum.items():
        v = hit(c)
        lanes[k] = 20 * np.log10(v / (p92(v) + 1e-9) + 1e-3)
        sure[k] = v > 1 if k == "kick" else (v > (1 if k == "snare" else .5)) & real
    tot, s = db(e.sum(1)), db(np.array([sub[a:b].mean() for a, b in bars]))
    shape["sub"] = s - p92(s)
    for k, v in (("bass", sel(h, 60, 220)), ("chords", sel(h, 220, 3000)), ("air", sel(e, 6000, 12000))):
        shape[k] = db(v) - p92(db(v))
    lanes.update(shape, **lanes)                      # lanes: what is playing in each bar. Drums and bass have stricter readers of their own
    lanes["bass"] = db(sel(h, 30, 115)) - p92(db(sel(h, 30, 115)))
    sure["bass"] = db(sel(h, 30, 115)) - tot > -13    # a bass part has its root down here; low pads and a guitar's bottom string stay 3 dB or more under
    Q = dict(raw=lev, level=lev - np.percentile(lev, 95), lanes=lanes, shape=shape, bass_mix=db(sel(h, 40, 220)) - tot, air_mix=db(sel(e, 6000, 12000)) - tot, sub_mix=s - tot,
             bands=np.stack([db(sel(e, a, b)) for a, b in ((30, 90), (90, 220), (220, 600), (600, 1800), (1800, 5000), (5000, 12000))], 1), e=e,
             bright=(e * fc).sum(1) / (e.sum(1) + 1e-9), rush=np.array([S["a"][a:b].mean() for a, b in bars]), sure=sure, top=top, heard=np.array([ok[a:b].mean() for a, b in bars]))
    j = np.clip(np.round(np.array(L) * FPC).astype(int), 0, len(S["T"]) - 1)
    for k in ("T", "B"):
        Q[k] = np.array([S[k][a:max(b, a + 1)].mean(0) for a, b in zip(j[:-1], j[1:])])
    if vm is None:
        return Q
    good = np.array([ok[a:b].sum() >= max(16, .3 * (b - a)) for a, b in bars])
    g = np.flatnonzero(good)
    if len(g):                                        # layers speech hides: keep the last thing that was really heard
        near = g[np.abs(np.arange(len(bars))[:, None] - g).argmin(1)]
        for k in ("snare", "hat"):
            v = np.array([np.sort(S["raw" + k][a:b][ok[a:b]])[-4:].mean() if ok[a:b].sum() > 8 else 0 for a, b in bars])
            shape[k] = (20 * np.log10(v / (p92(v[good]) + 1e-9) + 1e-3))[near]
            lanes[k], sure[k] = lanes[k][near], sure[k][near]
        lanes["air"] = shape["air"] = shape["air"][near] - p92(shape["air"][near])
        Q["bands"][:, 5], Q["air_mix"] = Q["bands"][near, 5], Q["air_mix"][near]
    if o is not None and o["steady"]:                 # a kick keeps to the grid; a spoken "p" or "b" does not
        P, m, k0 = 15 / o["bpm"], 4 * o["meter"], S["kick"]
        K = np.zeros((len(bars), m))
        for k, t in enumerate(L[:-1]):
            f = np.round((t + np.arange(m) * P) * FPS).astype(int)
            K[k] = np.where(f < S["n"], pick(k0, f, 2), 0) - np.array([np.median(k0[max(0, q - 6):q + 7]) if q < S["n"] else 0 for q in f])
        w = np.median(K[np.argsort(-K.sum(1))[:max(4, len(K) // 3)]], 0)
        w = np.where(w > .3 * w.max(), w, 0)
        if w.max() > 0:
            v = np.clip(np.median(K[:, w > 0] / w[w > 0], axis=1), .02, None)
            lanes["kick"] = shape["kick"] = 20 * np.log10(v / (p92(v) + 1e-9))
    if vm is not None:
        sure["kick"] = np.ones(len(bars), bool)
    return Q


def turning(Q, w=2):
    """How much the arrangement changes at each bar line: layers coming or going, and the level step."""
    lane, lv, n = np.stack([np.clip(Q["shape"][k], -24, 0) for k in LANES], 1), np.clip(Q["level"], -30, 3), len(Q["level"])
    hid, hd, out = np.array([k in ("snare", "hat", "air") for k in LANES]), Q["heard"], np.zeros(n + 1)
    for k in range(1, n):
        a, b = slice(max(0, k - w), k), slice(k, min(n, k + w))
        d = np.abs(np.median(lane[b], 0) - np.median(lane[a], 0)) * np.where(hid, np.clip(3 * min(hd[a].mean(), hd[b].mean()), 0, 1), 1)
        out[k] = np.clip(d / 14, 0, 1.2).sum() * .5 + min(abs(np.mean(lv[b]) - np.mean(lv[a])) / 5, 2)
    return out


def sections(Q, longest=32):
    """Split the bars into sections: inside one, bars resemble their neighbours; splits fall where layers change; 4, 8, 16 bars preferred."""
    talk = float(np.clip(1.6 * (1 - Q["heard"].mean()), 0, 1))                                   # the more speech, the more proof is asked for
    lam, nb, nt = 1.6 + .8 * talk, 2.0 - talk, .55 + .35 * talk
    z = lambda v: (v - v.mean(0)) / (v.std(0) + 1e-6)
    lane, lv = np.stack([np.clip(Q["shape"][k], -30, 0) for k in LANES], 1), np.clip(Q["level"], -30, 3)[:, None]
    X, n = np.hstack([z(np.clip(Q["bands"], Q["bands"].max(0) - 40, None)) * .8, z(lane), z(lv) * 1.6]), len(lv)
    U = X / (np.linalg.norm(X, axis=1, keepdims=True) + 1.0)
    St = U @ U.T * min(1.0, np.hstack([Q["bands"], lane, lv]).std(0).mean() / 3)                 # a loop that never changes has no sections
    C = unit(np.hstack([Q["T"], .6 * Q["B"]]))
    C = C - C.mean(0)
    C = C / (np.linalg.norm(C, axis=1, keepdims=True) + .15)
    A, K = .8 * St + .2 * C @ C.T, np.zeros((n, n))
    for d in range(1, 9):
        K += (np.eye(n, k=d) + np.eye(n, k=-d)) * (1.0 if d in (4, 8) else .6)
    P = np.cumsum(np.cumsum(np.pad(K * A, ((1, 0), (1, 0))), 0), 1)
    pen = lambda m: 0 if m % 8 == 0 else .35 if m % 4 == 0 else .7 if m % 2 == 0 else 1.0
    nv = turning(Q)
    peak = np.array([nv[k] >= nv[max(0, k - 1):k + 2].max() - 1e-9 for k in range(n + 1)])
    bonus = np.where(peak, nb * np.clip(nv - nt, -nt, 1.5), -nb * nt)
    bonus[0] = 0
    V, bk = np.full(n + 1, -1e9), np.zeros(n + 1, int)
    V[0] = 0
    for e in range(1, n + 1):
        for s in range(max(0, e - longest), e):
            m = e - s
            v = V[s] + bonus[s] + (P[e, e] - P[s, e] - P[e, s] + P[s, s]) / m ** .5 * .5 - lam * (.55 + pen(m) * (1 if e < n and s > 0 else .3))
            if v > V[e]:
                V[e], bk[e] = v, s
    out, e = [], n
    while e > 0:
        out.append((int(bk[e]), e))
        e = int(bk[e])
    return out[::-1], nv


MOOD = np.r_[0, np.ones(10), 0, np.full(6, 2), np.full(3, 3), np.full(3, 4), np.full(12, 5)].astype(int)          # level, colour of the notes, colour of the hits, major or minor, how busy, rhythm
W_MOOD = ((.05, .4, 1.5, .4, .6, 2.0), (0, .2, .6, .6, .3, 3.0))                                                   # music alone, under a voice


def mood_beats(S, b, key):
    """Each beat as a listener takes it in: which instruments, major or minor, how busy, what rhythm. Under a voice only the speech-free frames count."""
    i, ok, fc = np.round(b * FPS).astype(int), S["clear"] if S["vm"] is not None else np.ones(S["n"], bool), S["fc"]
    u = (fc >= 60) & (fc < 9000)
    E, H, m = S["E"][:, u], S["H"][:, u], int(u.sum())
    K = np.cos(np.pi * np.outer(np.arange(m) + .5, np.arange(11)) / m) * np.sqrt(2 / m)
    ref, out = 10 * np.log10(np.percentile(E.sum(1), 90) * 1e-5 + 1e-12), np.full((len(b) - 1, 36), np.nan)
    lv = lambda v: np.maximum(10 * np.log10(v + 1e-12), ref)
    for k in range(len(b) - 1):
        a, z = i[k], min(S["n"], max(i[k] + 2, i[k + 1]))
        q = ok[a:z]
        if q.sum() < 4:
            continue
        e, h = E[a:z][q], H[a:z][q]
        c = S["T"][int(b[k] * FPC):max(int(b[k] * FPC) + 1, int(b[k + 1] * FPC))].mean(0)
        c = c / (np.linalg.norm(c) + 1e-6)
        at = np.clip((a + np.arange(4) * (z - a) / 4).astype(int), 0, S["n"] - 1)
        on = np.concatenate([np.where(ok[at], np.sqrt(np.maximum(pick(S[v], at, 2), 0)), np.nan) for v in ("low", "mid", "hat")])
        out[k] = np.r_[lv((e * h).mean(0)) @ K, lv((e * (1 - h)).mean(0)) @ K[:, :7], [c[(key + p) % 12] - c[(key + q) % 12] for p, q in ((4, 3), (9, 8), (11, 10))],
                       [np.sqrt(S[v][a:z][q].mean()) for v in ("low", "mid", "hat")], on]
    return out


def mood_parts(S, b, key, lam, least=4, most=64):
    """Where the music becomes another music: the beats at which splitting the track explains it best. Returns beat numbers, without 0 and the end."""
    X, w = mood_beats(S, b, key), np.array(W_MOOD[int(S["vm"] is not None)])
    n = len(X)
    if n < 2 * least or np.isfinite(X[:, 0]).sum() < 2 * least:
        return []
    ok, X = np.isfinite(X), np.nan_to_num(X)          # beats hidden by speech have no say
    mean = X.sum(0) / np.maximum(ok.sum(0), 1)
    X[:, 21:], mean[21:] = X[:, 21:] / (mean[21:] + 1e-6), 1
    X = np.where(ok, X - mean, 0)
    X /= np.array([np.sqrt((X[:, MOOD == g] ** 2).sum() / max(1, ok[:, MOOD == g].sum())) + 1e-6 for g in MOOD])
    ok = ok * (w[MOOD] / np.array([(MOOD == g).sum() for g in MOOD]))
    c0, c1, c2 = (np.cumsum(np.vstack([np.zeros(36), v]), 0) for v in (ok, ok * X, ok * X * X))
    V, B, cost = np.full(n + 1, np.inf), np.zeros(n + 1, int), lam * (w.sum() + .1) / 6
    V[0] = -cost
    for j in range(least, n + 1):
        i = np.arange(max(0, j - most), j - least + 1)
        i = i[(i == 0) | (i >= least)]
        v = V[i] + (c2[j] - c2[i] - (c1[j] - c1[i]) ** 2 / (c0[j] - c0[i] + 1e-9)).sum(1) + cost
        V[j], B[j] = v.min(), i[int(v.argmin())]
    out = [n]
    while out[-1] > 0:
        out.append(int(B[out[-1]]))
    return out[::-1][1:-1]


def colour(S, t0, t1, key):
    """Major or minor over the home note, 1 to -1 with 0 for neither, and how busy the playing is."""
    a, z, p, q = int(t0 * FPS), max(int(t0 * FPS) + 2, int(t1 * FPS)), int(t0 * FPC), max(int(t0 * FPC) + 1, int(t1 * FPC))
    T, ok = S["T"][p:q], S["clear"][np.clip((np.arange(p, min(q, len(S["T"]))) * FPS / FPC).astype(int), 0, S["n"] - 1)] if S["vm"] is not None else None
    c = (T[ok] if ok is not None and ok.sum() > 6 else T).mean(0)
    d = float(c[(key + 4) % 12] - c[(key + 3) % 12]) / (float(c.sum()) + 1e-9)
    k = S["clear"][a:z] if S["vm"] is not None and S["clear"][a:z].sum() > 20 else np.ones(len(S["mid"][a:z]), bool)
    return 1 if d > .02 else -1 if d < -.02 else 0, float(S["mid"][a:z][k].mean() / (S["mid"].mean() + 1e-9) + S["kick"][a:z][k].mean() / (S["kick"].mean() + 1e-9)) / 2


# ------------------------------------------------------------------ what a listener notices
def clock(t): return "%d:%04.1f" % (int(round(t, 1)) // 60, round(t, 1) % 60)


def present(S, Q, tag=None):
    """Which layers exist at all. tag: how strongly the tagger hears drums (tracks without any stay under 0.103, tracks with them start at 0.12)."""
    r, few = float(np.sqrt((S["e"] ** 2).mean())) + 1e-9, min(2, len(Q["level"]))
    some = {k: int(v.sum()) >= few for k, v in Q["sure"].items()}
    drums = Q["sure"]["snare"] | Q["sure"]["hat"]
    if tag is not None and tag < .11 and not (drums.mean() > .4 and np.median(Q["top"][drums]) > 2.2):
        some.update(kick=False, snare=False, hat=False)                                         # piano hammers and low notes can pass for drums; the tagger settles it
    return dict(kick=some["kick"] and float(np.percentile(S["kick"], 99.5)) / r > .82, snare=some["snare"], hat=some["hat"], bass=int(Q["sure"]["bass"].sum()) >= few,
                chords=True, air=float(np.percentile(Q["air_mix"], 80)) > -45)


def snap(S, t, win=.16):
    """The exact instant of a hit near t."""
    a, b = max(0, int((t - win) * FPS)), min(S["n"], int((t + win) * FPS) + 1)
    if b <= a or S["a"][a:b].max() < 2:
        return round(t, 2)
    near = np.exp(-((np.arange(a, b) / FPS - t) / .09) ** 2)
    return round((a + int((S["a"][a:b] * near).argmax())) / FPS, 2)


def line_fit(y):
    """Slope per step and how straight the climb is."""
    x = np.arange(len(y)) - (len(y) - 1) / 2
    y = y - y.mean()
    s = float((x * y).sum() / ((x ** 2).sum() + 1e-9))
    return s, float((x * y).sum() / (np.sqrt((x ** 2).sum() * (y ** 2).sum()) + 1e-9))


def curves(S):
    fc, kw = S["fc"], loudness_weight(S["fc"])
    lev, air = db(S["E"] @ kw), db(S["E"][:, fc > 3500].sum(1))
    if S["vm"] is not None:                           # speech hides the music's own level: bridge over it
        c = np.flatnonzero(S["clear"])
        if len(c) > 10:
            lev, air = np.interp(np.arange(S["n"]), c, lev[c]), np.interp(np.arange(S["n"]), c, air[c])
    return lev - np.percentile(lev, 95), air - np.percentile(air, 95)


def moments(S, Q, L, sg, o, pres, lev, air):
    """Drops, lifts, builds, stops and single hits: the instants people react to."""
    out, dur = [], S["dur"]
    f3, talk = smooth(lev, 3), S["vm"]
    ref = np.array([np.percentile(f3[max(0, i - 130):i + 130], 80) for i in range(0, S["n"], 8)]).repeat(8)[:S["n"]]
    low = (f3 < ref - 20) & (f3 < -14)
    edge, gaps = np.flatnonzero(np.diff(np.r_[0, low.astype(int), 0])), []
    for a, b in zip(edge[::2], edge[1::2]):
        p, q = f3[max(0, a - 86):a], f3[b:b + 86]
        if .1 <= (b - a) / FPS <= 2.2 and a > .5 * FPS and b < S["n"] - .5 * FPS and len(p) and len(q) and max(p.max(), q.max()) - min(p.max(), q.max()) < 16 \
                and (talk is None or not talk[a:b].any()):
            gaps.append((a / FPS, b / FPS))
    gaps = gaps if len(gaps) <= max(3, dur / 12) else []                                         # many gaps = a sparse style, not events
    for a, b in gaps:
        out.append(dict(t=round(a, 2), kind="stop", len=round(b - a, 2), size=round(min(1, .4 + (b - a) / 2), 2), why="everything cuts out for %.2f s" % (b - a)))
    energy, lane = Q["energy"], lambda k: np.clip(Q["shape"][k], -24, 3)
    peak, climbs = max(energy), {}
    for i, (a, b) in enumerate(sg[1:], 1):            # first the climbs: a part that climbs into the next one is a build, never a drop
        t, pa = L[a], sg[i - 1][0]
        stop = next((g for g in gaps if -.12 < t - g[1] < .3), None)
        end = (stop[0] if stop else t) - .05
        for W in (10, 6, 4, 2.5, 1.5):                # the longest straight climb that ends here
            w0 = end - W
            if w0 < L[pa] - .3 or (talk is not None and np.append(talk[int(w0 * FPS):int(end * FPS)], False).mean() > .5):
                continue
            for c, need, what in ((air, 8, "hiss and brightness rise"), (lev, 6, "it gets louder")):
                y = np.array([v.mean() for v in np.array_split(smooth(c, 25)[max(0, int(w0 * FPS)):int(end * FPS)], max(6, int(W * 5)))])
                s, r = line_fit(y)
                if s * len(y) >= need and r >= .8 and y[-1] > -14:
                    climbs[i] = dict(t=round(end - W, 2), kind="build", len=round(float(W), 1), size=round(min(1, s * len(y) / 25), 2), stop=bool(stop), at=t,
                                     why="%s for %.1f s (+%d dB)" % (what, W, min(40, s * len(y))))
                    break
            if i in climbs:
                break
        if stop and i not in climbs:
            climbs[i] = dict(kind=None, stop=True, at=t)
    for i, (a, b) in enumerate(sg):
        c = climbs.get(i)
        if c and c["kind"]:
            out.append({k: c[k] for k in ("t", "kind", "len", "size", "why")})
        if not i:
            continue
        t, pa, nxt = L[a], sg[i - 1][0], climbs.get(i + 1)
        before, after = slice(max(pa, a - 2), a), slice(a, min(b, a + 2))
        up = lambda k: float(np.median(lane(k)[after]) - np.median(lane(k)[before])) if pres.get(k, pres["bass"] or pres["kick"]) else 0.0
        deep, dl = max(up("sub"), up("bass"), up("kick")), float(Q["raw"][after].mean() - Q["raw"][before].mean())
        climb, stop = bool(c and c["kind"]), bool(c and c["stop"])
        building = bool(nxt and nxt["kind"] and nxt["len"] >= .35 * (L[b] - L[a]) and i + 1 < len(sg))
        big = energy[i] >= peak - 1.3 and Q["level"][a:b].mean() > -3.2 and not building and (pres["kick"] or pres["hat"])        # no drums, no "drop"
        bare = not (Q["on"]["kick"][pa:a].mean() > .5 or Q["on"]["bass"][pa:a].mean() > .5)
        tense = climb or stop or bare
        why = (["bass and kick land" if up("kick") > 6 and deep > 6 else "low end lands"] if deep > 6 else []) + (["+%d dB" % round(dl)] if dl >= 1.5 else [])
        if big and ((deep >= 6 and tense) or (deep >= 14 and dl >= 4) or (climb and stop)):
            out.append(dict(t=snap(S, t), kind="drop", size=round(min(1, (max(0, deep) / 14 + max(0, dl) / 9 + .35 * climb + .35 * stop) / 1.6), 2),
                            why=", ".join(why + (["after a build"] if climb else []) + (["after a stop"] if stop else [])) or "full sound returns"))
        elif dl >= 2 or deep >= (8 if pres["kick"] else 14) or energy[i] - energy[i - 1] >= 1.5:
            out.append(dict(t=snap(S, t), kind="lift", size=round(min(1, max(dl / 12, deep / 24, (energy[i] - energy[i - 1]) / 6)), 2), why=", ".join(why) or "more joins in"))
        elif energy[i - 1] - energy[i] >= 1.5 and L[a] < dur - 1.5:
            out.append(dict(t=round(t, 2), kind="fall", size=round(min(1, (energy[i - 1] - energy[i]) / 6), 2), why="layers leave, space opens"))
    J, k1, v = np.full(S["n"], -99.0), int(.12 * FPS), np.maximum(lev, -40)
    c = np.cumsum(np.r_[0, v])
    i = np.arange(k1 + 3, S["n"] - k1 - 1)
    J[i] = (c[i + k1] - c[i]) / k1 - (c[i - 3] - c[i - k1]) / (k1 - 3)
    J[(lev < -9) | (talk if talk is not None else False)] = -99
    peaks, taken = [], [m["t"] for m in out if m["kind"] in ("drop", "lift")]
    for i in np.argsort(-J)[:3000]:
        if J[i] < 6:
            break
        if all(abs(i - q) > .5 * FPS for q in peaks):
            peaks.append(int(i))
    hits = []
    for i in peaks:                                   # a hit stands over everything of the last four seconds, not just over the gap before it
        past = slice(max(0, i - int(4 * FPS)), max(0, i - 4))
        q = v[past][~talk[past]] if talk is not None else v[past]
        up = (c[i + k1] - c[i]) / k1 - float(np.percentile(q, 97)) if len(q) > FPS else 0
        if up >= 4 and 1.0 < i / FPS < dur - .3 and all(abs(i / FPS - u) > .8 for u in taken):
            hits.append((up, i))
    for up, i in sorted(hits, reverse=True)[:3]:
        out.append(dict(t=snap(S, i / FPS), kind="hit", size=round(min(1, up / 14), 2), why="stands %d dB over the seconds before it" % round(up)))
    return sorted(out, key=lambda m: m["t"])


def groove(S, Q, L, o, pres):
    """The drum pattern on a 16-step grid (12 steps in 3/4), averaged over the busiest bars, and what kind of feel it makes."""
    if o is None or not (pres["kick"] or pres["hat"] or pres["snare"]):
        return None
    P, m, full = 15 / o["bpm"], 4 * o["meter"], 60 / o["bpm"] * o["meter"]
    use = [k for k in range(len(L) - 1) if abs(L[k + 1] - L[k] - full) < .1 * full]
    use = sorted(use, key=lambda k: -(Q["energy_bar"][k] + 3 * Q["heard"][k]))[:16]
    if not use:
        return None
    pat, val = {}, {}
    for k in ("snare", "kick", "hat"):
        if not pres[k]:
            continue
        def grid(c):
            v = np.array([pick(c, np.round((L[b] + np.arange(m) * (L[b + 1] - L[b]) / m) * FPS), 2) for b in use])
            w = np.array([[S["clear"][min(S["n"] - 1, int((L[b] + q * P) * FPS))] for q in range(m)] for b in use]) if k != "kick" else np.ones(v.shape, bool)
            v = np.array([np.median(v[w[:, q], q]) if w[:, q].any() else 0 for q in range(m)])
            return v / (v.max() + 1e-9)
        less = lambda v, o, f: np.maximum(v - f * o, 0) / (np.maximum(v - f * o, 0).max() + 1e-9)
        if k == "kick":
            g, deep = grid(S["kick"]), grid(S["thump"])
            if S["vm"] is None and g.std() * deep.std() > 1e-6 and np.corrcoef(g, deep)[0, 1] > .3:      # deep hits that fall elsewhere are an off-beat bass, not the kick
                g = np.sqrt(g * deep)
            g = less(g, val["snare"], .15) if "snare" in val else g / (g.max() + 1e-9)  # the drum body under a snare is not a kick
        else:
            g = less(grid(S["ring"] if S["ring"].any() else S["crack"]), grid(S["kick"]), .3) if k == "snare" else grid(S["tick"])
        val[k], pat[k] = g, "".join("x" if q > dict(kick=.5, snare=.65).get(k, .6) else "o" if q > .36 else "." for q in g)
    pat = {k: pat[k] for k in ("kick", "snare", "hat") if k in pat}
    on, words = lambda k, q: k in val and val[k][q] > .5, []
    if o["meter"] == 4:
        if all(on("kick", q) for q in (0, 4, 8, 12)):
            words.append("kick on every beat")
        rest = lambda *q: max(np.delete(val["snare"], q)) < .5 if "snare" in val else False
        if on("snare", 4) and on("snare", 12) and rest(4, 12):
            words.append("snare on 2 and 4 (clap-along)")
        elif on("snare", 8) and on("kick", 0) and rest(8):
            words.append("snare on 3 (half-time, heavy)")
    elif o["meter"] == 3:
        words.append("three-beat sway")
    if "hat" in val:
        h = val["hat"] > .2
        words.append("busy 16th hats" if h[1::2].mean() > .5 else "8th hats" if h[2::4].mean() > .5 else "sparse hats")
    fine, P1 = np.zeros(48), 60 / o["bpm"]            # where between the beats does the off-beat fall?
    c = smooth(S["mid"] + S["low"] * 0, 1) if S["vm"] is None else S["mid"] * S["clear"]
    for q in range(48):
        fine[q] = np.interp(o["b"] + P1 * q / 48, np.arange(S["n"]) / FPS, c, right=0).mean()
    s, w = fine[22:27].max(), fine[29:35].max()
    if w > 1.35 * s and w > .25 * fine.max():
        words.append("swung")
    return dict(pattern=pat, feel=words)


def feel_of(S, Q, o, Hm, pres, T1, T2):
    """A guess at how it comes across. Energy is fairly predictable from sound, mood much less (Yang 2008: 58% against 28% explained)."""
    g = lambda d, *k: sum(d.get(q, 0) for q in k)
    bpm = o["bpm"] if o is not None else 0
    c = S["a"]
    rate = float(((c[1:-1] > 3) & (c[1:-1] >= c[:-2]) & (c[1:-1] > c[2:])).sum()) / max(S["dur"], 1)                              # notes and hits per second
    a = 3.6 + (2.0 * np.tanh((bpm - 95) / 35) + .8 if o is not None else -.6) + (1.2 if pres["kick"] or pres["snare"] else -.5) + (.4 if pres["hat"] else 0)
    a += 1.6 * np.tanh((rate - 3.2) / 2)
    v = 5 + (1.2 if Hm["key"] < 12 else -1.0) * min(1, .4 + 2 * Hm["key_gap"]) + (.7 * np.tanh((bpm - 100) / 40) if o is not None else -.3) + .5 * np.tanh((float(np.median(Q["bright"])) - 500) / 400)
    if T1:
        a += 5 * (g(T1, "fast", "loud", "techno", "dance", "metal", "beat", "beats") + g(T2, "dance", "metal", "party", "punk", "electro", "house", "hard-rock")) / 2.2
        a -= 5 * (g(T1, "slow", "quiet", "soft", "ambient", "new-age") + g(T2, "mellow", "chill", "chillout", "ambient", "easy-listening")) / 1.7
        v += 6 * (g(T2, "happy", "party", "dance", "catchy", "funk", "easy-listening", "soul") - g(T2, "sad", "metal") - .6 * g(T1, "weird"))
    a, v = (float(5 + 4.4 * np.tanh((q - 5) / 4.4)) for q in (a, v))
    A, V = ("high" if a >= 6.3 else "low" if a <= 3.7 else "mid"), ("bright" if v >= 5.9 else "dark" if v <= 4.1 else "neutral")
    word = {("high", "bright"): "upbeat, celebrating", ("high", "neutral"): "driving, confident", ("high", "dark"): "tense, urgent", ("mid", "bright"): "warm, positive",
            ("mid", "neutral"): "steady, easy to sit under a voice", ("mid", "dark"): "moody, serious", ("low", "bright"): "gentle, hopeful",
            ("low", "neutral"): "calm, spacious", ("low", "dark"): "quiet, reflective"}[(A, V)]
    return dict(energy=round(a, 1), mood=round(v, 1), reads_as=word, sure="energy: fair, mood: weak")


BASE = {"guitar": .19, "piano": .08, "strings": .11, "violin": .07, "cello": .02, "synth": .07, "flute": .04, "sitar": .03, "harp": .02, "harpsichord": .04, "choir": .025,
        "drums": .1, "electronic": .1, "techno": .11, "classical": .17, "rock": .09, "ambient": .08, "indian": .05, "opera": .05, "pop": .035, "country": .018, "metal": .018,
        "new-age": .023, "jazz": .13, "hip-hop": .04, "folk": .1, "blues": .06, "funk": .05, "house": .03, "electro": .05, "chillout": .11, "soul": .1, "rnb": .035, "punk": .08,
        "indie": .2, "dance": .14}


def named(T1, T2):
    """Tags well above how often they appear in the training music. A guess, with its strength."""
    if not T1:
        return None
    rank = lambda names, d: sorted(((round(float(d[k]), 2), k) for k in names if d[k] >= max(.13, 1.6 * BASE[k])), reverse=True)
    voice = max(T1[k] for k in ("vocal", "vocals", "singing", "female", "male", "woman", "man", "opera", "choir", "female-vocal", "male-vocal"))
    return dict(instruments=[[k, p] for p, k in rank("guitar piano strings violin cello synth flute sitar harp harpsichord choir drums".split(), T1)[:4]],
                style=[[k, p] for p, k in sorted(rank("electronic techno classical rock ambient indian opera pop country metal new-age".split(), T1)
                                                 + rank("jazz hip-hop folk blues funk house electro chillout soul rnb punk indie dance".split(), T2), reverse=True)[:4]],
                singing=round(float(voice), 2))


def tone_of(Q):
    """Balance against a typical finished mix, which falls about 4.5 dB per octave from the bass up."""
    b = 10 * np.log10(np.mean(10 ** (Q["bands"] / 10), 0) + 1e-9)
    d = b - np.array([-4.0, -4.0, -8.5, -14.5, -21.5, -29.0]) - float(np.mean(b - np.array([-4.0, -4.0, -8.5, -14.5, -21.5, -29.0])))
    w = (["bass-heavy"] if d[0] > 5 else ["light on bass"] if d[0] < -7 else []) + (["boomy"] if d[1] > 5.5 else []) + (["thick low mids"] if d[2] > 5.5 else []) \
        + (["thin"] if d[2] < -6 else []) + (["harsh upper mids"] if d[4] > 6 else []) + (["airy, bright"] if d[5] > 5.5 else ["dull top"] if d[5] < -8 else [])
    return w or ["balanced"], [round(float(v), 1) for v in d]


def ending(S, Q, Hm, L, o, lev):
    """How it stops, whether it sounds finished, and whether it can loop."""
    a = np.flatnonzero(lev > -45)
    end = (int(a[-1]) + 1) / FPS if len(a) else S["dur"]
    y = np.array([v.mean() for v in np.array_split(lev[:max(1, int(end * FPS))], max(3, int(end * 2)))])                          # half-second levels
    y = np.convolve(np.pad(y, 1, mode="edge"), [.25, .5, .25], "valid")
    full = np.flatnonzero(y >= np.percentile(y[-40:], 75) - 2.5)                                 # the last moment it was still at full level
    k = int(full[-1]) if len(full) else len(y) - 1
    long, down = (len(y) - 1 - k) / 2, bool(np.all(np.diff(y[k:]) < 1.5))
    moving = int((S["a"][int(k / 2 * FPS):int((k / 2 + .75 * long) * FPS)] > 3).sum())           # a fade keeps playing while it sinks, a last chord does not
    loud = np.flatnonzero(lev[:max(1, int(end * FPS))] > -12)
    tail = end - (loud[-1] + 1) / FPS if len(loud) else 0
    how = "fades out over %.0f s" % long if long >= 3.5 and down and y[k] - y[-1] >= 12 and line_fit(y[k:])[1] <= -.88 and (moving >= 5 or long >= 6) else \
        "stops dead" if tail < .5 else "ends clean, %.1f s tail" % tail if tail < 1.3 else "rings out"
    ch = [c for t, c in Hm["runs"] if c != "-" and t < end - .3]
    home = bool(ch) and ch[-1] == spell(NOTES[Hm["key"] % 12], flats(Hm["key"])) + ("m" if Hm["key"] >= 12 else "")
    out = dict(how=how, at=round(end, 2), last_chord=ch[-1] if ch else None, home=home)
    if o is not None and len(L) > 3:
        bar = 60 / o["bpm"] * o["meter"]
        lv = float(Q["level"][0] - np.median(Q["level"][max(0, len(Q["level"]) - 3):]))
        gap = min(abs(n - round(n)) * bar for n in (S["dur"] / bar, end / bar, (end - (tail if tail < 1.3 else 0)) / bar))
        out["loop"] = "no, it %s at the end" % how.split(" over")[0] if how[:5] in ("rings", "fades") else "clean" if gap < .08 and abs(lv) < 4 else "audible join: " + ", ".join(
            (["%.2f s off a whole bar" % gap] if gap >= .08 else []) + (["start is %d dB %s than the end" % (abs(lv), "quieter" if lv < 0 else "louder")] if abs(lv) >= 4 else [])
            )
    return out


def under_voice(S, Q, L):
    """Voice against the music beneath it, in the speech range, and how far the music steps back."""
    vm = S["vm"]
    if vm is None:
        return None
    fc, kw = S["fc"], loudness_weight(S["fc"])
    s = (fc > 150) & (fc < 6000)
    i = np.clip(np.round(np.array(L) * FPS).astype(int), 0, S["n"])
    bar = np.clip(np.searchsorted(i, np.arange(S["n"]), side="right") - 1, 0, len(Q["e"]) - 1)
    music, total = (Q["e"][:, s] @ kw[s])[bar], S["E"][:, s] @ kw[s]
    hot = vm & (total > np.percentile(total[vm], 40))
    ratio = 10 * np.log10(max(1e-9, float(total[hot].mean() - music[hot].mean())) / float(music[hot].mean() + 1e-9))
    far = ~vm & ~np.convolve(vm, np.ones(35), "same").astype(bool) & S["clear"]
    near = vm & ~S["clear"]
    duck = None
    if far.sum() > 1.2 * FPS and near.sum() > 2 * FPS:
        q = db(S["deep"] ** 2)                        # speech barely reaches this band, so its level is the music's own
        duck = round(float(np.percentile(q[far], 70) - np.percentile(q[near], 70)), 1)
        duck = duck if duck >= 3 and np.percentile(Q["bass_mix"], 80) > -14 else None             # speech can only hide ducking, so this is a lower limit
    part = [(10 * np.log10(max(1e-9, float(total[i:j].mean() / (music[i:j].mean() + 1e-9)) - 1)), a) for a, b in S["voice"] for i, j in [(int(a * FPS), int(b * FPS))] if b - a > .8]
    return dict(voice_minus_music_db=round(ratio, 1), music_steps_back_db=duck, weakest=[round(float(min(part)[1]), 2), round(float(min(part)[0]), 1)] if part else None)


def levels(x, talk):
    """The little that a voice by itself needs: loudness per band and frame, and who speaks when."""
    gain = float(np.sqrt((x ** 2).mean())) + 1e-9
    y, fq = x / gain * .1, np.fft.rfftfreq(NW, 1 / SR)
    M = stft(y, NW, HOP)
    W, fc = bank(fq, 32, 10500, 12)
    return dict(n=len(M), dur=len(x) / SR, gain=gain, fc=fc, E=(M ** 2) @ W, deep=low_curve(y, len(M)), vm=talk[0], voice=talk[1], clear=talk[2])


def drowned(S, tune):
    """Sentences that the music drowns while the rest is fine: [[from, to, dB between voice and music there], ...]
    Between syllables a voice falls silent. Loud music fills those holes, so there they are shallow, and shallower than in the other sentences.
    The bass, where a voice has little, is louder there too. Weighed on 400 mixes: finds 6 in 10 of those that last 1.5 seconds or more, and called none of 4000 good ones."""
    fc, kw, rows = S["fc"], loudness_weight(S["fc"]), []
    say, low = (fc > 150) & (fc < 6000), S["deep"] ** 2
    e = np.convolve(S["E"][:, say] @ kw[say], np.ones(3) / 3, "same")
    for a, b in S["voice"]:
        i = slice(int(a * FPS), int(b * FPS))
        if b - a >= 1 and tune[i].mean() > .5:
            rows.append((a, b, float(db(e[i].mean()) - db(np.percentile(e[i], 10))), float(db(low[i].mean()))))
    hole, bass = (float(np.median([q[k] for q in rows])) for k in (2, 3)) if len(rows) >= 3 else (0, 0)
    return [[round(float(a), 2), round(float(b), 2), int(round(1.1 * h - 3.4))] for a, b, h, l in rows if b - a >= 1.5 and l - bass >= 3 and 1.7 * h - .7 * hole - .3 * (l - bass) < -.5] if len(rows) >= 3 else []


def spoken(S, tune):
    """The voice by itself: where it talks, how loud every line is, and its pauses. tune: the frames where music plays, or None."""
    kw, seg, out, every = loudness_weight(S["fc"]), S["voice"], [], []
    lv, up = S["E"] @ kw, 20 * np.log10(S["gain"])
    for a, b in seg:
        v = lv[int(a * FPS):max(int(a * FPS) + 1, int(b * FPS))]
        every.append(float(db(v[v > .1 * v.mean()].mean()) + up))                                # without the breaths inside it
        if b - a >= 1:                                # a single word is no measure of a line
            out.append([round(float(a), 2), round(every[-1], 1)])
    mid, crowded = float(np.median(every)) if every else 0, drowned(S, tune) if tune is not None and tune.any() else []
    gaps, still = [(round(c - b, 2), round(float(b), 2)) for (_, b), (c, _) in zip(seg, seg[1:])], []
    for g, a in gaps:                                 # long pauses with no music in them, and how far the room sits under the voice there
        i = slice(int((a + .1) * FPS), int((a + g - .1) * FPS))
        if g >= .6 and (tune is None or not tune[i].any()):
            still.append([a, g, round(float(db(np.median(lv[i]))) + up - mid, 1)])
    return dict(share=round(float(S["vm"].mean()), 2), phrases=[[round(float(a), 2), round(float(b), 2)] for a, b in seg], longest_pause=list(max(gaps))[::-1] if gaps else None, levels=out, pauses=still, **({"crowded": crowded} if crowded else {}))


def edges(x):
    """When the first and the last sound are heard. The end counts 45 dB under the loudest moment, the start already 60 dB under it: a riser begins with almost nothing."""
    k = SR // 100
    r = np.sqrt((x[:len(x) // k * k].reshape(-1, k) ** 2).mean(1)) if len(x) >= k else np.zeros(1)
    a, b = (np.flatnonzero(r > max(float(r.max()) * 10 ** (q / 20), least)) for q, least in ((-60, 2e-4), (-45, 1e-3)))
    return [round(float(a[0]) * k / SR, 2), round(float(b[-1] + 1) * k / SR, 2)] if len(a) and len(b) else None


def seam(x, o):
    """Does the end run into the start, as a loop must? Looks for a click, for an end that dies away, and for a length that is not whole bars."""
    k, dur, out, why = SR // 20, len(x) / SR, {}, []
    rms = lambda a, b: 20 * np.log10(float(np.sqrt((x[max(0, int(a * SR)):max(1, int(b * SR))].astype(np.float64) ** 2).mean())) + 1e-6)
    near = np.r_[x[-k:], x[:k]]
    step, usual = abs(float(x[0] - x[-1])), float(np.percentile(np.abs(np.diff(near)), 99)) + 1e-6
    if step > 4 * usual and step > .5 * float(np.sqrt((near ** 2).mean())):
        why.append("it clicks")
    n, bar = 0, 60 / o["bpm"] * o["meter"] if o is not None else 0
    if bar:
        n = max(1, int(round(dur / bar)))
        out = dict(bars=n, whole_s=round(n * bar, 3))
    h = bar / o["meter"] / 2 if n > 1 else min(1.0, dur / 4)
    fall = float(np.median([rms(q * bar - h, q * bar) for q in range(1, n)])) - rms(dur - h, dur) if n > 1 else rms(0, h) - rms(dur - h, dur)      # the last half beat against the one before every other bar
    if fall >= 9:
        why.append("the end dies away, %.0f dB down" % min(fall, 60))
    if bar and abs(dur - n * bar) > .03:
        why.append("it is %.2f s %s than %d whole bar%s" % (abs(dur - n * bar), "longer" if dur > n * bar else "shorter", n, "" if n == 1 else "s"))
    return dict(out, how=", ".join(why) or "clean")


def on_phone(S, Q, L, sg, big):
    """Small phone speakers lose about 12 dB per octave below ~500 Hz. What is left of the bass and of the big moment?"""
    fc, kw = S["fc"], loudness_weight(S["fc"])
    hp = 1 / (1 + (500 / fc) ** 4)
    full, phone = db(Q["e"] @ kw), db(Q["e"] @ (kw * hp))
    out = dict(lost_db=round(float(np.median(full - phone)), 1))
    if big is not None:
        k = int(np.clip(np.searchsorted(L, big["t"] + .05) - 1, 1, len(full) - 1))
        a, b = slice(max(0, k - 2), k), slice(k, min(len(full), k + 2))
        out.update(moment_full_db=round(float(full[b].mean() - full[a].mean()), 1), moment_phone_db=round(float(phone[b].mean() - phone[a].mean()), 1))
    return out


# ------------------------------------------------------------------ sections in words
WORD = {"kick": "kick", "snare": "snare/clap", "hat": "hats", "bass": "bass", "chords": "chords", "air": "shimmer"}


def weigh(Q, sg, pres):
    """Energy per bar and per section, 0 to 10 inside this track: how loud, how many layers, how busy."""
    on = lambda k: (Q["lanes"][k] > (-14 if k in Q["sure"] else -10 if k == "air" else -9)) & bool(pres[k]) & Q["sure"].get(k, True)
    have = [(k, w) for k, w in (("kick", .6), ("snare", .5), ("hat", .4), ("bass", .8)) if pres[k]]
    lay = sum(on(k) * w for k, w in have) / sum(w for k, w in have) * 2.5 if have else 1.5
    e = np.clip(1 + Q["level"] / 24, 0, 1) * 6 + lay + np.clip(Q["rush"] / (np.percentile(Q["rush"], 90) + 1e-9), 0, 1) * 1.5
    Q["energy_bar"], Q["on"] = e, {k: on(k) for k in WORD}
    Q["energy"] = [float(np.mean(e[a:b])) for a, b in sg]
    top = max(Q["energy"])
    Q["role0"] = ["low" if v < top - 2 or not (Q["on"]["kick"][a:b].mean() > .5 or Q["on"]["bass"][a:b].mean() > .5) else "up" for v, (a, b) in zip(Q["energy"], sg)]


def name_sections(Q, L, sg, mom, scale, major):
    """Give every section the name a person would use, and a letter that returns when the same music returns."""
    out, E, top, seen = [], Q["energy"], max(Q["energy"]), []
    for i, (a, b) in enumerate(sg):
        t0, t1, last = L[a], L[b], i == len(sg) - 1
        here = [m for m in mom if t0 - .3 <= m["t"] < t1 - .3]
        climb = [m for m in mom if m["kind"] == "build" and abs(m["t"] + m["len"] - t1) < 1.2 and m["len"] >= .35 * (t1 - t0)]
        s, r = line_fit(Q["energy_bar"][a:b]) if b - a > 2 else (0, 0)
        ahead = E[i + 1] if not last else 0
        if any(m["kind"] == "drop" and abs(m["t"] - t0) < .4 for m in here):
            role = "drop"
        elif last and i and b - a <= 2 and E[i] < top - 2.5:
            role = "tail"
        elif len(sg) == 1:
            role = "steady"
        elif climb and ahead > E[i]:
            role = "build"
        elif i == 0 and E[i] <= top - 1.5:
            role = "intro"
        elif (last or (i == len(sg) - 2 and sg[-1][1] - sg[-1][0] <= 2)) and i and E[i] <= top - 1.5:
            role = "outro"
        elif s * (b - a) > 1.5 and r > .7 and ahead > E[i] + .5:
            role = "build"
        elif E[i] >= top - 1.3 and np.mean(Q["level"][a:b]) > -2.4:
            role = "full"
        elif i and E[i] <= E[i - 1] - 1.5:
            role = "break"
        else:
            role = "groove" if Q["on"]["kick"][a:b].mean() > .5 or Q["on"]["snare"][a:b].mean() > .5 else "soft"
        v = np.r_[[np.median(np.clip(Q["shape"][k][a:b], -24, 3)) for k in LANES], np.mean(Q["level"][a:b])]
        same = next((c for c, u in seen if np.abs(u - v).mean() < 2.6), None)
        if same is None:
            same = chr(65 + min(25, len(seen)))
            seen.append((same, v))
        out.append(dict(t0=round(float(t0), 2), t1=round(float(t1), 2), bars=b - a, role=role, same_as=same, energy=int(round(np.clip(E[i] * scale, 0, 10))), major=major[i][0], busy=round(major[i][1], 2),
                        layers=[k for k in WORD if Q["on"][k][a:b].mean() > .5], heard=round(float(Q["heard"][a:b].mean()), 2)))
    return out


def loop_text(Hm, chords):
    """The chord loop in one line, or the first eight bars when the harmony does not repeat."""
    n, first = len(chords), int(Hm["bar_of"][Hm["starts"][0]]) if len(Hm["starts"]) else 0
    agree = {k: float(np.mean([p == q for p, q in zip(chords[first:], chords[first + k:])])) for k in (1, 2, 4, 8, 16) if n - first >= 2 * k and n >= 4}
    top = max(agree.values(), default=0)
    k = next((k for k in sorted(agree) if agree[k] >= max(.74, top - .06)), None)
    if k is None:
        return None, " | ".join(chords[:8])
    rows = [chords[first + q::k] for q in range(k)]
    return k, " | ".join(max(dict.fromkeys(r), key=r.count) for r in rows)          # of two that come equally often the one that comes first, so that a file reads the same every time


# ------------------------------------------------------------------ music against picture
def picture(cuts, soft, move, S, o, mom, lev, part=None):
    """Do the big moments of the music and of the picture meet? Limits follow what viewers notice: sound 45 ms early or 125 ms late.
    part: where the music was read, if not all the way."""
    ch, big = np.array(sorted(cuts + soft)), [m for m in mom if m["kind"] in ("drop", "lift", "hit") and m["size"] >= .3]
    big += [dict(m, t=round(m["t"] + m["len"], 2), kind="return after the stop") for m in mom if m["kind"] == "stop" and all(abs(m["t"] + m["len"] - q["t"]) > .5 for q in big)]
    big.sort(key=lambda m: m["t"])
    d = dict(changes=len(ch), hard=len(cuts))
    if move is not None:
        n = len(move)
        e = np.array([c.mean() for c in np.array_split(np.clip(lev, -40, 0), n)])
        if move.std() > .3 and e.std() > .5:
            d["moves_with_music"] = round(float(np.corrcoef(smooth(move, 3), smooth(e, 3))[0, 1]), 2)
    if not len(ch):
        return d
    near = lambda t: ch[np.abs(ch - t).argmin()]
    meet = []
    for m in big:
        gap = float(near(m["t"]) - m["t"])                                                       # + means the picture reacts after the sound
        meet.append([m["t"], m["kind"], int(round(gap * 1000)), "together" if -LATE_MS - 15 <= gap * 1000 <= EARLY_MS + 35 else "close miss" if abs(gap) < .6 else "no answer"])
    d["moments"] = meet
    if o is None:
        return d
    b, here = o["b"], lambda v: [c for c in v if part is None or part[0] - .5 <= c <= part[1] + .5]
    P, tt = 60 / o["bpm"], np.array(here(cuts) if len(here(cuts)) >= 3 else here(ch.tolist()))
    if not len(tt):
        return d
    off = lambda c, s=0.0: c - s - b[np.abs(b - (c - s)).argmin()]
    x = np.array([off(c) for c in tt])
    felt = lambda v: (v * 1000 >= -LATE_MS) & (v * 1000 <= EARLY_MS)
    d.update(on_beat="%d/%d" % ((np.abs(x) <= .05).sum(), len(tt)), feels_on_beat="%d/%d" % (felt(x).sum(), len(tt)), by_chance="%d%%" % min(100, round(100 * (EARLY_MS + LATE_MS) / 1000 / P)),
             usual_offset_ms=int(round(float(np.median(x)) * 1000)))

    def score(s):
        v = np.array([off(c, s) for c in tt])
        return 2 * float(np.exp(-(v / .05) ** 2).mean()) + sum(m["size"] * float(np.exp(-((np.abs(ch - m["t"] - s).min()) / .07) ** 2)) for m in big) * 1.5 / max(1, len(big)) - .04 * abs(s)
    grid = np.arange(-2, 2.001, .02)
    v = np.array([score(s) for s in grid])
    k = int(v.argmax())
    s = float(grid[k])
    x2, met = np.array([off(c, s) for c in tt]), lambda q: sum(np.abs(ch - m["t"] - q).min() <= .08 for m in big)
    was, now = float((np.abs(x) <= .05).mean()), float((np.abs(x2) <= .05).mean())
    if v[k] > score(0.0) + .35 and (len(tt) >= 4 and now >= max(.6, was + .25) or met(s) > met(0.0) and met(s) >= .5 * len(big) and now >= was - .1):  # only a slide that is worth the work
        d["slide_music_s"] = round(s, 2)
        d["then"] = "%d/%d on beat" % ((np.abs(x2) <= .05).sum(), len(tt)) + (", %d/%d big moments together" % (met(s), len(big)) if big else "")
    return d


# ------------------------------------------------------------------ the page a reader gets
def cap(s): return s[:1].upper() + s[1:]


def story(R):
    """The track retold from start to end, one line per thing a listener would notice."""
    out, prev, tone, say = [], None, 0, lambda ks: ", ".join(WORD[k] for k in ks) or "almost nothing"
    ev = [(s["t0"] - .001, 0, s) for s in R["sections"]] + [(m["t"], 1, m) for m in R["moments"] if m["kind"] in ("stop", "hit", "build")]
    lead = {"intro": "Opens", "build": "Tension builds", "drop": "DROP", "full": "Full sound", "groove": "Groove", "break": "Pulls back", "soft": "Soft part", "outro": "Winds down", "tail": "Last notes ring",
            "steady": "One steady bed"}
    for t, kind, m in sorted(ev, key=lambda v: (v[0], v[1])):
        if kind:
            if m["kind"] == "stop":
                out.append("%s  STOP. Everything cuts out for %.2f s." % (clock(m["t"]), m["len"]))
            elif m["kind"] == "hit":
                out.append("%s  HIT. %s." % (clock(m["t"]), cap(m["why"])))
            continue
        big = next((q for q in R["moments"] if q["kind"] in ("drop", "lift", "fall") and abs(q["t"] - m["t0"]) < .4), None)
        climb = next((q for q in R["moments"] if q["kind"] == "build" and m["t0"] - .3 <= q["t"] < m["t1"]), None)
        s = "%s  %s, %s, energy %d." % (clock(big["t"] if big and big["kind"] == "drop" else m["t0"]), lead[m["role"]], "%d bar%s" % (m["bars"], "" if m["bars"] == 1 else "s") if R["pulse"] else "%.0f s" % (m["t1"] - m["t0"]), m["energy"])
        if big and big["kind"] != "fall" and m["role"] != "build":
            s += " %s." % cap(big["why"])
        if climb:
            s += " %s from %s." % (cap(climb["why"]), clock(climb["t"]))
        if m["role"] != "tail":
            if prev is None or m["role"] in ("drop", "steady"):
                s += " Heard: %s." % say(m["layers"])
            else:
                new, gone = [k for k in m["layers"] if k not in prev["layers"]], [k for k in prev["layers"] if k not in m["layers"]]
                s += (" In: %s." % say(new) if new else "") + (" Out: %s." % say(gone) if gone else "")
        if tone and m["major"] and m["major"] != tone:
            s += " Turns %s." % ("bright, minor to major" if m["major"] > 0 else "dark, major to minor")
        tone = m["major"] or tone
        back = next((q for q in R["sections"] if q["t0"] < m["t0"] and q["same_as"] == m["same_as"]), None)
        if back and m["role"] != "tail":
            s += " Same music as %s." % clock(back["t0"])
        out.append(s)
        prev = m
    e = R["ending"]
    out.append("%s  %s%s." % (clock(max(e["at"], R["sections"][-1]["t0"])), cap(e["how"]), "" if not e["last_chord"] or not R["key"]["clear"] else ", on the home chord: sounds finished" if e["home"] else ", on %s, not home: feels open" % e["last_chord"]))
    return out


def score_rows(R, most=24):
    """The track as a table a model can read bar by bar: time, chords, energy, layers."""
    B = R["bars"]
    n, rows = len(B["t"]), []
    step = next(s for s in (1, 2, 4, 8, 16, 32) if n / s <= most or s == 32)
    first = R["_first"] % step if step > 1 else 0
    edges = sorted(set([0] + list(range(first, n, step)) + [n]))
    for a, b in zip(edges[:-1], edges[1:]):
        bar = "".join("▁▂▃▄▅▆▇█"[int(np.clip(e / 10 * 7.99, 0, 7))] for e in B["energy"][a:b])
        lay = "".join(c if np.mean(B["on"][k][a:b]) > .5 else "." for k, c in (("kick", "K"), ("snare", "S"), ("hat", "H"), ("bass", "B"), ("chords", "C"), ("air", "A")))
        c = [B["chords"][a]] + [q for p, q in zip(B["chords"][a:b - 1], B["chords"][a + 1:b]) if q != p]
        rows.append("%-7s %-7s %s %-*s %s" % ("%d" % (a + 1) if b - a == 1 else "%d-%d" % (a + 1, b), clock(B["t"][a]), lay, step, bar, " ".join(c)))
    return rows


def report(R, full=False, fixes=False):
    """Plain text. Short: what to fix, the story, the facts. Full: also the bar by bar table and everything a musician would ask. Fixes: only what to repair."""
    p, k, v, ph, pic, s, N, out = R.get("pulse"), R.get("key"), R.get("voice"), R.get("phone") or {}, R.get("picture"), R.get("sound") or {}, R.get("need") or {}, []
    read = R["music"] and not R.get("unread")
    what = R["note"] if R.get("note") else "voice.npz is missing next to listen.py, so a voice cannot be told from music" if not R["ears"] else "voice, with music in places" if v and R.get("plays") and sum(b - a for a, b in R["plays"]) < .85 * R["dur"] else "voice over music" if v and R["music"] else \
        "only talking, no music" if v else "a song, somebody sings" if R.get("singer") else "music, nobody talks"
    out.append("EARMARK %s  %s  %s%s%s" % (R["file"], clock(R["dur"]), what, ". Checked as %s%s" % (N["for"], " (a guess, --for changes it)" if N["guessed"] else "") if N else "",
                                            "  (first 10 minutes only)" if R.get("cut_short") else "  (times count from %s of the file)" % clock(R["window_from_s"]) if "window_from_s" in R else ""))
    if N.get("for") != "study":
        if R.get("since"):
            out.append(progress(R["since"]))
        words = lambda q: '\n  "%s"' % q["said"] if q.get("said") else "\n  " + ", ".join('%s "%s"' % (w, x) for w, x in zip(("after", "before"), q["between"]) if x) if q.get("between") else ""
        out += ["FIX"] + ["%d %s. %s.%s%s" % (i + 1, q["what"], q["do"], words(q), "\n  Not repaired: %s." % q["why"] if q.get("why") else "") for i, q in enumerate(R["fix"])] if R["fix"] else ["FIX nothing found"]
    if fixes:
        return "\n".join(out)
    if s.get("lufs") is not None and s.get("true_peak_db") is not None:
        out.append("SOUND " + ("%.1f dB RMS (wants %g to %g), quietest half second %.0f dB, " % (s["rms_db"], *N["rms"], s["floor_db"]) if N.get("rms") and "rms_db" in s else "")
                   + "%.1f LUFS%s, peak %.1f dBTP%s" % (s["lufs"], " (wants %g%s)" % (N["loudness"][1], ", for one channel" if s.get("channels") == 1 and not N.get("own_loudness") else "") if N.get("loudness") else "", s["true_peak_db"], ", %s" % R["stereo"] if R.get("stereo") else ""))
    if R.get("effect"):
        q = R["effect"]
        high = "%s, around %d Hz" % ("low" if q["centre_hz"] < 400 else "high" if q["centre_hz"] > 2500 else "middle", q["centre_hz"])
        out.append("EFFECT a steady sound without a hit, " + high if q["hits_at"] is None else "EFFECT hits at %.2f s, rings on for %.2f s, %s. %s" % (
            q["hits_at"], q["rings_s"], high, "To hit on a cut, start it %.2f s before" % q["hits_at"] if q["hits_at"] >= .03 else "Put it right on the cut"))
    if v:
        out.append(voice_line(R, v))
    if read:
        out += ["STORY" + (" of the music from %s to %s" % (clock(R["part"][0]), clock(R["part"][1])) if R.get("part") else "")] + story(R)
    if R["music"]:
        t = "MUSIC " + ("plays " + ", ".join("%s-%s" % (clock(a), clock(b)) for a, b in R["plays"][:12]) + (" ..." if len(R["plays"]) > 12 else "") + ("." if R.get("stretches") else ". ") if R.get("plays") else "")
        if R.get("stretches"):
            t += "\n".join([""] + ["%s-%s  %s, %s, feels %s%s" % (clock(q["t0"]), clock(q["t1"]), "%.0f bpm%s" % (q["bpm"], "" if q["steady"] else ", moving") if q["bpm"] else "no beat", q["key"] or "key unclear", q["feels"], ", sounds like " + ", ".join(q["names"]) if q["names"] else "")
                                        for q in R["stretches"][:12]])
        elif not read:
            t += "Too short to read its beat and key"
        else:
            t += cap("%.1f bpm%s, %d beats a bar%s" % (p["bpm"], " steady" if p["steady"] else ", moves between %d and %d" % tuple(p["moves"]) if p["moves"][1] > 1.04 * p["moves"][0] else ", breathes a little like live playing", p["meter"], ", can be felt at %.0f" % p["also"] if p["also"] else "") if p else "no beat to tap to")
            if k["clear"]:
                t += ". %s (%s %s). Chords %s%s" % (k["name"], "same notes as" if k["same_notes"] else "or", k["or"], R["chords"]["loop"], " stays there" if R["chords"]["loop_bars"] == 1 else ", %d-bar loop" % R["chords"]["loop_bars"] if R["chords"]["loop_bars"] else " ... no fixed loop")
            elif k["modal"]:
                t += ". One melodic line, no chords: home note %s (Sa), notes of %s (a scale match, not a raga claim)" % (k["modal"]["home"], k["modal"]["notes_of"])
            else:
                t += ". Key unclear (closest %s)" % k["name"]
        out.append(t)
        if read and R["groove"]:
            out.append("DRUMS " + "  ".join("%s %s" % (WORD[q].split("/")[0], g) for q, g in R["groove"]["pattern"].items()) + ("  " + ", ".join(R["groove"]["feel"]) if R["groove"]["feel"] else ""))
    if pic:
        t = "PICTURE %d changes, %d of them hard cuts" % (pic["changes"], pic["hard"]) if pic["changes"] else "PICTURE no cuts or slide changes"
        if "key_frame_every_s" in pic:
            t = "PICTURE seen by its key frames, one every %.1f s: %s. Black and held pictures in between are looked for too, cuts are not timed (--every-frame does, slowly)" % (pic["key_frame_every_s"], "at least %d changes" % pic["changes"] if pic["changes"] else "no change")
        if pic.get("still_share", 0) >= .5:
            t += ", stands still %d%% of the time (slides, a screen or a cover?)" % (100 * pic["still_share"])
        if "on_beat" in pic and pic["changes"] > 2:
            t += ". On the beat %s (chance %s)" % (pic["feels_on_beat"], pic["by_chance"])
        if pic.get("moments"):
            no = [m for m in pic["moments"] if m[3] != "together"]
            t += ". Big moments the picture answers: %d/%d" % (len(pic["moments"]) - len(no), len(pic["moments"])) + (", not at " + ", ".join(clock(m[0]) for m in no[:5]) if no else "")
        out.append(t)
    if read:
        f, n = R["feel"], R["names"]
        t = "GUESS feels %s (energy %.0f/10 fair, mood %.0f/10 weak)" % (f["reads_as"], f["energy"], f["mood"])
        if n and (n["instruments"] or n["style"]):
            t += ". Sounds like %s%s" % (", ".join("%s" % q[0] for q in n["instruments"][:3] + n["style"][:2]), ", weak with the voice on top" if R["names_through_voice"] else "")
        if n and n["singing"] >= .3 and not R["singer"] and not v:
            t += ". Maybe singing"
        out.append(t)
    out += ([R["land"]] if "land" in R else []) + R.get("want", [])
    if full and read:
        out += for_musicians(R, p, k, ph, pic)
    if R["your_ear"]:
        out += ["YOUR EAR"] + ["%s %s" % (clock(t), w) for t, w in R["your_ear"]]
    no = (["words and pronunciation", "how natural the voice is"] if v else []) + (["whether the music suits the story"] if R["music"] and (v or pic) else ["whether the music is any good"] if R["music"] else [])
    out += (["NOT JUDGED " + ", ".join(no)] if no else []) + (["MAP " + R["image"]] if "image" in R else [])
    return "\n".join(out)


def progress(q):
    """One line on what a repair did, against the older version."""
    n = {k: sum(p["n"] for p in q[k]) for k in ("repaired", "left", "new")}
    t = "SINCE %s  " % q["file"] + ("%d of %d repaired" % (n["repaired"], n["repaired"] + n["left"]) if n["repaired"] + n["left"] else "nothing was wrong there")
    t += (", %d new: %s" % (n["new"], ", ".join(p["what"] for p in q["new"])) if n["new"] else ", nothing new") + ". %s became %s" % tuple(clock(s) for s in q["dur"])
    return t + (", %.1f LUFS became %.1f" % tuple(q["lufs"]) if None not in q["lufs"] else "")


def voice_line(R, v):
    u, room = v["under"], v.get("room")
    t = "VOICE talks %d%% of the time" % (100 * v["share"]) + (", longest pause %.1f s at %s" % (v["longest_pause"][1], clock(v["longest_pause"][0])) if v["longest_pause"] and v["longest_pause"][1] >= .5 else "")
    if v.get("pitch"):
        t += ", pitch %d Hz moving %d to %d" % (v["pitch"]["f0_hz"], *v["pitch"]["f0_p10_p90"])
    far = v["voice_minus_music_db"] if v.get("voice_minus_music_db") is not None and (v["voice_minus_music_db"] < 22 or "under_db" not in u) else u.get("under_db")
    if R["music"] and far is not None:
        t += ", %.0f dB over the music%s" % (far, " (%.0f on a phone)" % u["under_db_phone"] if u.get("under_db_phone", 0) >= 22 else "")
        t += "" if v.get("music_steps_back_db") is None else ", music steps back at least %.0f dB while they talk" % v["music_steps_back_db"]
    if room or not R["music"]:
        u = room or u
        t += ". Between the words%s: %s" % (", away from the music" if room else "", {"silence": "silence", "hum": "mains hum"}.get(u["kind"], "no notes, just noise" + (" %.0f dB under" % u["under_db"] if "under_db" in u else "")))
    return t


def for_musicians(R, p, k, ph, pic):
    """What --full adds: the score, and everything a musician would ask."""
    e, out = R["ending"], ["SCORE  bars, time, layers Kick Snare Hats Bass Chords Air, energy per bar, chords"] + score_rows(R)
    if k["clear"] and (k["scale"] or abs(k["tuning_cents"]) >= 15):
        out.append("SCALE " + ("%s / %s" % tuple(k["scale"]) if k["scale"] else "") + (" tuned %+d cents from standard" % k["tuning_cents"] if abs(k["tuning_cents"]) >= 15 else ""))
    out.append("TONE %s" % ", ".join(R["tone"]["words"]))
    if R["names"]:
        out.append("NAMES " + ", ".join("%s %.2f" % tuple(q) for q in R["names"]["instruments"] + R["names"]["style"]))
    if R["skin"]:
        out.append("GOOSEBUMPS maybe at " + "; ".join("%s %s" % (clock(t), w) for t, w in R["skin"]))
    out.append("PHONE loses %.0f dB of this mix%s" % (ph["lost_db"], "; the big moment jumps %+.0f dB on speakers, %+.0f dB on a phone" % (ph["moment_full_db"], ph["moment_phone_db"]) if "moment_full_db" in ph else ""))
    if "loop" in e:
        out.append("LOOP " + e["loop"])
    if pic:
        for t, kind, g, how in pic.get("moments", []):
            out.append("MEETS %s %s: %s" % (clock(t), kind, "picture changes with it" if how == "together" else "picture is %d ms %s" % (abs(g), "late" if g > 0 else "early") if how == "close miss" else "nothing changes on screen"))
        if "on_beat" in pic:
            out.append("CUTS within 50 ms of a beat %s, usual offset %+d ms" % (pic["on_beat"], pic["usual_offset_ms"]))
        if "moves_with_music" in pic:
            out.append("MOVES with the music's energy %+.2f (1 together, 0 unrelated)" % pic["moves_with_music"])
    return out


# ------------------------------------------------------------------ the map: one picture of the whole track
GLYPH = dict(zip(" #%+-./0123456789:>ABCDEFGHIJKLMNOPQRSTUVWXYZmsxb,'\"?!();", (
    "0000000000 147F147F14 2313086462 08083E0808 0808080808 0060600000 2010080402 3E5149453E 00427F4000 4261514946 2141454B31 1814127F10 2745454539 3C4A494930 0171090503 "
    "3649494936 064949291E 0036360000 0041221408 7E1111117E 7F49494936 3E41414122 7F4141221C 7F49494941 7F09090901 3E4149497A 7F0808087F 00417F4100 2040413F01 7F08142241 "
    "7F40404040 7F020C027F 7F0408107F 3E4141413E 7F09090906 3E4151215E 7F09192946 4649494931 01017F0101 3F4040403F 1F2040201F 3F4038403F 6314081463 0708700807 6151494543 "
    "7C04180478 4854545420 4428102844 7F48444438 0050300000 0005030000 0007000700 0201510906 00005F0000 001C224100 0041221C00 0056360000").split()))
PLAIN = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2013": "-", "\u2014": "-", "\u2026": "..."})
HEAT = np.array([[52, 66, 92], [58, 96, 130], [66, 134, 140], [120, 160, 100], [206, 168, 70], [232, 118, 58], [226, 70, 62]], float)


def heat(v):
    v = np.clip(np.asarray(v, float), 0, 1) * (len(HEAT) - 1)
    i = np.minimum(v.astype(int), len(HEAT) - 2)
    return HEAT[i] + (HEAT[i + 1] - HEAT[i]) * (v - i)[..., None]


def letters(I, px, y, s, c=(205, 210, 220), k=1, box=None):
    """Writes on a picture held as numbers, in capitals of five by seven points. k makes them larger, box is where they have to stop."""
    px = int(px)
    for ch in s.translate(PLAIN):
        g = GLYPH.get(ch) or GLYPH.get(ch.upper())
        if g and px + 5 * k < I.shape[1] and (box is None or px + 5 * k < box):
            for j in range(5):
                for i in range(7):
                    if int(g[2 * j:2 * j + 2], 16) >> i & 1:
                        I[y + i * k:y + (i + 1) * k, px + j * k:px + (j + 1) * k] = c
        px += 6 * k


def saved(I, out):
    p = subprocess.run([FFMPEG, "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (I.shape[1], len(I)), "-i", "-", "-frames:v", "1", out], input=I.tobytes(), capture_output=True, **QUIET)
    return p.returncode == 0


def drawn(folder, R, S, lev, o, L, *more):
    """The map as map.png in this folder, put there in one go."""
    out, tmp = os.path.join(folder, "map.png"), os.path.join(folder, "map-%d-%d.png" % (os.getpid(), threading.get_ident()))
    if not draw_map(R, S, lev, o, L, tmp, *more):
        return {}
    os.replace(tmp, out)
    return dict(image=out)


def draw_map(R, S, lev, o, L, out, film=None, cuts=(), rate=FPS):
    """Top to bottom on one time axis: film frames, moments, sections, loudness with beats and cuts, layers, chords and notes.
    A voice without music shows its spectrum in place of the layers."""
    W, X0, dur = 1400, 62, R["dur"]
    fh, full, spans = film.shape[0] + 6 if film is not None else 0, bool(R.get("bars")), R.get("plays") or []
    I = np.zeros((fh + (392 if full else 120 if S is None else 212) + 14 * bool(spans), W, 3), np.uint8)
    I[:] = (17, 19, 24)
    x = lambda t: X0 + (np.asarray(t, float) / dur * (W - X0 - 8))
    cols = np.arange(X0, W - 8)
    at = lambda v, rate: v[np.clip(((cols - X0) / (W - X0 - 8) * dur * rate).astype(int), 0, len(v) - 1)]
    text = lambda *a, **k: letters(I, *a, **k)
    if film is not None:
        w = min(film.shape[1], W - X0 - 8)
        I[:film.shape[0], X0:X0 + w] = film[:, :w]
        text(4, 8, "FILM")
    y = fh + 4                                        # moments
    text(4, y + 6, "EVENTS" if full else "")
    lastx = -99
    for m in R["moments"]:
        px, c = int(x(m["t"])), dict(drop=(240, 90, 70), lift=(240, 180, 80), stop=(230, 230, 235), hit=(250, 220, 120), build=(130, 190, 240)).get(m["kind"], (140, 150, 165))
        if m["kind"] == "build":
            I[y + 24:y + 27, px:int(x(m["t"] + m["len"]))] = c
        I[y + 16:y + 30, px:px + 2] = c
        text(px, y if px - lastx > 44 else y + 9, m["kind"].upper(), c)
        lastx = px
    y += 32 if full else -26                    # sections
    text(4, y + 9, "PART" if full else "")
    for s in R["sections"]:
        a, b = int(x(s["t0"])), int(x(s["t1"]))
        I[y:y + 24, a:max(a + 1, b - 2)] = heat(s["energy"] / 10) * .75
        text(a + 5, y + 5, "%s %d" % (s["role"].upper(), s["energy"]), (255, 255, 255), 2, b - 4)
    y += 30                                           # loudness
    text(4, y + 4, "LOUD")
    v = np.clip(1 + at(smooth(lev, 9) if rate == FPS else lev, rate) / 36, 0, 1)
    for k, (c, h) in enumerate(zip(cols, v)):
        I[y + 84 - int(84 * h):y + 84, c] = heat(h) * .8
    if o is not None:
        for t, p in zip(o["b"], o["pos"]):
            px = int(x(t))
            I[y + 84:y + (92 if p == 0 else 87), px] = (170, 175, 190)
            if p == 0 and (W - X0) / max(1, len(L)) > 14:
                I[y:y + 84:4, px] = (66, 72, 86)
    for c in cuts:
        I[y:y + 84:2, int(x(c))] = (255, 255, 255)
    text(4, y + 84, "BEATS" if o is not None else "")
    y += 98                                           # layers
    if S is None:
        y -= 92
    elif not full:
        text(4, y - 6, "SOUND")
        q = np.linspace(0, S["n"], W - X0 - 7).astype(int)
        c = np.cumsum(np.vstack([np.zeros(S["E"].shape[1]), S["E"]]), 0)
        v = db((c[np.maximum(q[1:], q[:-1] + 1).clip(0, S["n"])] - c[q[:-1]]) / np.maximum(np.diff(q), 1)[:, None])
        I[y - 10:y + 74, X0:W - 8] = (heat(np.clip(1 + (v - np.percentile(v, 99.5)) / 62, 0, 1))[:, ::-1][:, (np.arange(84) * v.shape[1] / 84).astype(int)].transpose(1, 0, 2) * .9)
    B = R.get("bars")
    for k in ("kick", "snare", "hat", "bass", "chords", "air") if B else ():
        text(4, y + 3, WORD[k].split("/")[0].upper())
        for a, b, s, g in zip(L[:-1], L[1:], B["lane"][k], B["on"][k]):
            q = np.clip(1 + s / 24, 0, 1)
            I[y:y + 12, int(x(a)):max(int(x(a)) + 1, int(x(b)) - 1)] = heat(.25 + .6 * q) if g else np.array((38, 42, 52)) + 24 * q
        y += 14
    y += 0 if B else 78
    if R["voice"]:
        text(4, y + 1, "VOICE")
        for a, b in R["voice"]["phrases"]:
            I[y:y + 9, int(x(a)):int(x(b)) + 1] = (214, 130, 220)
    if spans:
        y += 14
        text(4, y + 1, "MUSIC")
        for a, b in spans:
            I[y:y + 9, int(x(a)):int(x(b)) + 1] = (120, 200, 170)
    y += 14                                           # chords and notes
    text(4, y + 2, "CHORD" if B else "")
    run = R["chords"]["runs"] + [[dur, "-"]] if B else []
    for (a, n), (b, _) in zip(run[:-1], run[1:]):
        if x(b) - x(a) > 6 * len(n) + 1 and n != "-":
            text(x(a) + 1, y + 2, n, (255, 235, 170))
    y += 12 if B else -108
    T = np.sqrt(unit(S["T"])) if B else None
    for q in range(12) if B else ():
        r = 11 - q
        I[y + r * 9:y + r * 9 + 9, X0:W - 8] = heat(np.clip((at(T[:, q], FPC) - .25) / .75, 0, 1)) * .9 * np.clip(at(T[:, q], FPC) * 1.4, .15, 1)[:, None]
        text(34, y + r * 9 + 1, NOTES[q], (150, 156, 170) if "#" in NOTES[q] else (215, 220, 230))
    y += 110                                          # clock
    step = next(s for s in (1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 1200, 3600) if dur / s <= 14 or s == 3600)
    for t in np.arange(0, dur, step):
        I[y - 2:y + 3, int(x(t))] = (190, 195, 205)
        text(x(t) + 3, y, "%d:%02d" % (t // 60, t % 60))
    return saved(I, out)


# ------------------------------------------------------------------ run
def land(R, at):
    """Where to start the music so that its big moment falls on this second of the video."""
    if not R.get("big"):
        return "No drop or lift in this music to land on %.2f s." % at
    g = R["big"]["t"] - at
    return "To land the %s on %.2f s of the video: %s." % (R["big"]["kind"], at, "start the music file at %.2f s" % g if g >= 0 else "start the music %.2f s after the video starts" % -g)


def wanted(text, R):
    """Compare a track with its brief: bpm=92,key=Am,hit=12.4,end=30."""
    out = []
    for part in text.split(","):
        k, _, v = part.partition("=")
        k, v = k.strip().lower(), v.strip()
        if k == "bpm":
            g = R["pulse"]["bpm"] if R["pulse"] else None
            ok = g and min(abs(g / float(v) / q - 1) for q in (1, 2, .5)) < .02
            out.append("Brief bpm %s: %s, got %s" % (v, "ok" if ok else "NO", "%.1f" % g if g else "no beat"))
        elif k == "key":
            r = v[0].upper() + v[1:]
            want = r[:-1] + " minor" if r.endswith("m") else r + " major"
            out.append("Brief key %s: %s, got %s" % (v, "ok" if want == R["key"]["name"] else "same notes, other home" if want == R["key"]["or"] else "NO", R["key"]["name"]))
        elif k == "hit":
            m = [q for q in R["moments"] if q["kind"] in ("drop", "lift", "hit")]
            b = min(m, key=lambda q: abs(q["t"] - float(v))) if m else None
            out.append("Brief hit at %s s: %s" % (v, "NO big moment in the track" if b is None else "%s, nearest is a %s at %.2f s (%+d ms)" % ("ok" if abs(b["t"] - float(v)) <= .12 else "NO", b["kind"], b["t"], 1000 * (b["t"] - float(v)))))
        elif k == "end":
            out.append("Brief end %s s: %s, sound ends at %.2f s and %s" % (v, "ok" if abs(R["ending"]["at"] - float(v)) < .6 else "NO", R["ending"]["at"], R["ending"]["how"]))
    return out


class Nothing(Exception):
    """There is nothing to read, and why. known: what could be measured all the same."""
    def __init__(self, why, known=None):
        super().__init__(why)
        self.known = known or {}


def frames(where, n):
    """Stretches in seconds as one yes or no per frame."""
    m = np.zeros(n, bool)
    for a, b in where:
        m[int(a * FPS):int(np.ceil(b * FPS))] = True
    return m


def effect(x):
    """A sound effect in a few numbers: when it hits, how long it rings on, how high it is. A steady sound, as rain or a tone, has no hit."""
    k = SR // 200
    r = np.sqrt((x[:len(x) // k * k].reshape(-1, k) ** 2).mean(1)) + 1e-9
    i, on = int(r.argmax()), r[r > r.max() * .03]
    hit = r[i] > 2 * np.median(on) or len(on) * k < .25 * SR and on[-1] < .5 * r[i]
    after = np.flatnonzero(r[i:] < r[i] * .1)         # 20 dB down
    P = np.abs(np.fft.rfft(x[:SR * 20])) ** 2
    hz = (P * np.fft.rfftfreq(min(len(x), SR * 20), 1 / SR)).sum() / (P.sum() + 1e-12)
    return dict(hits_at=round(i * k / SR, 2) if hit else None, rings_s=round(float(after[0] if len(after) else len(r) - i) * k / SR, 2) if hit else None, centre_hz=int(round(float(hz), -1)))


def shift(R, by):
    """The music was read from the middle of the file: put its times back on the clock of the file."""
    mv, p, e = lambda t: round(float(t) + by, 3), R["pulse"], R["ending"]
    if p:
        p.update(first=mv(p["first"]), one=p["one"] if p["one"] is None else mv(p["one"]), beats=p["beats"] and [round(t + by, 2) for t in p["beats"]])
    for q in R["sections"]:
        q.update(t0=round(q["t0"] + by, 2), t1=round(q["t1"] + by, 2))
    for q in R["moments"] + ([R["big"]] if R["big"] else []):
        q["t"] = round(q["t"] + by, 2)
    R["chords"]["runs"], R["skin"], R["bars"]["t"], e["at"] = [[round(t + by, 2), c] for t, c in R["chords"]["runs"]], [[round(t + by, 2), q] for t, q in R["skin"]], [round(t + by, 2) for t in R["bars"]["t"]], round(e["at"] + by, 2)
    if R["voice"] and R["voice"].get("weakest"):
        R["voice"]["weakest"][0] = round(R["voice"]["weakest"][0] + by, 2)


def listen(f, opt=None, eyes=None, outdir=None):
    """Everything about the sound in one dict. opt: ss, t, song, voice. eyes: a running thread whose get() says what is on screen."""
    opt, w = opt or {}, load_ears()
    ss, t = float(opt.get("ss") or 0), float(opt["t"]) if opt.get("t") else None
    with ThreadPoolExecutor(2) as two:
        st, x16 = two.map(lambda r: decode(f, r, 2, ss, t), (SR, 16000))
    if not len(st):
        raise Nothing("no sound track")
    if opt.get("one_channel"):                        # ffmpeg puts one channel on both sides and takes 3 dB off. Every level in dB would be that much too low
        st *= 2 ** .5
    if float(np.abs(st).max()) < 1e-4:
        raise Nothing("the sound track is there but silent")
    x, side, lr = st.mean(1), (st[:, 0] - st[:, 1]) / 2, np.sqrt([mean_square(st[:, 0].copy()), mean_square(st[:, 1].copy())]) + 1e-9
    against = mean_square(x) < .02 * mean_square(side)
    if against:                                       # left and right cancel: a mono phone speaker plays nothing. Listen to one side instead
        x = st[:, 0].copy()
    width, size, st, side = float(np.sqrt(mean_square(side)) / (np.sqrt(mean_square(x)) + 1e-9)), len(st), None, None                                        # ten minutes of stereo are 100 MB
    half = x[:len(x) // (SR // 2) * (SR // 2)].reshape(-1, SR // 2) if len(x) >= SR // 2 else x[None]
    sec = x[:max(1, len(x) // SR) * SR] if len(x) >= SR else np.pad(x, (0, SR - len(x)))
    known = dict(curve=[int(q) for q in np.maximum(-90, 10 * np.log10((sec.reshape(-1, SR) ** 2).mean(1, dtype=np.float64) + 1e-12)).round()], edges=edges(x), one_side=None if max(lr) < 10 * min(lr) else "left" if lr[0] > lr[1] else "right", stereo="mono" if width < .03 else "narrow" if width < .15 else "wide" if width > .55 else "normal",
                 cancels=bool(against or width > 1.05 and max(lr) < 10 * min(lr)), rms_db=round(float(10 * np.log10(mean_square(x) + 1e-12)), 1),
                 floor_db=round(float(10 * np.log10((half ** 2).mean(1, dtype=np.float64).min() + 1e-12)), 1))
    if size < 2 * SR:
        raise Nothing("a short sound", dict(known, effect=effect(x)))
    n, talk, x16, singer = len(x) // HOP + 1, None, x16[:, 0] if against else x16.mean(1), None
    if has(w, "voice"):
        p = speech(x16, w)
        talk = phrases(p, n)
        if sum(b - a for a, b in talk[1]) < 1 and not opt.get("voice"):                          # half a second of "voice" is a synth
            talk = None
        elif talk[0].mean() > .04 and not opt.get("voice") and (opt.get("song") or not talking(x, p, talk[0])):
            singer, talk = dict(share=round(float(talk[0].mean()), 2), phrases=[[round(a, 1), round(b, 1)] for a, b in talk[1]]), None
        elif not t and len(p) > 8 and p[-3:].min() > .5 and talk[1] and size < MAX_S * SR - SR:        # somebody is still talking when the file stops
            e = np.sqrt((x[-SR // 25:] ** 2).mean())
            known["cut_off"] = round(len(x) / SR, 2) if e > .35 * np.sqrt((x[int(talk[1][-1][0] * SR):] ** 2).mean()) else None
    S = back = where = room = part = o = None
    only = False
    if talk and talk[0].mean() >= .05:
        back, where = beneath(x, talk[0]), plays(x, talk[0])
        where = [q for q in where if beneath(x, talk[0], frames([q], n))["kind"] in ("music", "drums")]                                        # a fan or a hum has lines too
        on = frames(where, n)
        if .03 < on.mean() < .97:                     # music comes and goes: judge the two kinds of stretches apart
            a, b = beneath(x, talk[0], on), beneath(x, talk[0], ~on)
            if a["kind"] in ("music", "drums") and b["kind"] not in ("music", "drums"):
                back, room = a, b
        where = where if room else None
        only = back["kind"] not in ("music", "drums")
        if only and back["kind"] == "noise" and back["hits"] >= .8:                                                                            # drums so sparse that they pass for noise
            S = analyse(x, talk)
            o = pulse(S)
            only = not (o is not None and o["steady"] and o["beat"] >= .6)
        if where:
            part = max(where, key=lambda p: p[1] - p[0])
            part = None if on.mean() >= .85 or len(where) == 1 and on.mean() >= .7 else part
    if only or part:
        S = S or levels(x, talk)
    elif S is None:
        S = analyse(x, talk)
        o = pulse(S)
    if not back and o is None and (S["live"] < LIVE or beneath(x, np.zeros(n, bool))["kind"] in ("noise", "hum")):
        raise Nothing("one held tone" if S["live"] < LIVE else "no notes, no beat: a texture, noise or a sound effect", dict(known, effect=effect(x)))
    R = dict(known, file=os.path.basename(f), dur=round(S["dur"], 2), ears=has(w, "voice"), music=True, voice=None, cut_short=bool(not t and size >= MAX_S * SR - SR))
    if back:
        R["voice"] = dict(spoken(S, np.zeros(n, bool) if only else frames(where, n) if where else np.ones(n, bool)), under=back, **({"room": room} if room else {}))
    lev, Q, L = db(S["E"].sum(1)), None, None
    lev = np.maximum(lev - np.percentile(lev, 95), -60)
    if where:
        R["plays"] = where
    if only or part and part[1] - part[0] < 8:        # only talking, or too little music to read: naming a tempo or a key now would be making it up
        R.update(music=not only, pulse=None, sections=[], moments=[], **({} if only else {"unread": True}))
        o = None
    elif part:                                        # read the longest stretch by itself
        i, j = int(part[0] * FPS), int(part[1] * FPS)
        cut = (talk[0][i:j + 1], [[max(a - part[0], 0), min(b, part[1]) - part[0]] for a, b in talk[1] if a < part[1] and b > part[0]], talk[2][i:j + 1])
        y = x[i * HOP:j * HOP]
        P = analyse(y, cut)
        o = pulse(P)
        L, o = music(R, P, x16[int(part[0] * 16000):int(part[1] * 16000)], w, cut if P["vm"] is not None else None, o, singer, opt)[1:3]
        R["part"] = part
        shift(R, i / FPS)
        T = np.zeros((len(x) // HC + 2, 12), np.float32)                                         # its notes, at their place on the map of the whole file
        a = int(round(i / FPS * FPC))
        T[a:a + len(P["T"])] = P["T"][:len(T) - a]
        S["T"] = T
        L = [q + i / FPS for q in L]
        o = o and dict(o, b=o["b"] + i / FPS)
    else:
        Q, L, o, lev = music(R, S, x16, w, talk, o, singer, opt)
    if R["music"] and not back:
        R["seam"] = seam(x, o)
    see = eyes.get() if eyes is not None else None
    if see:
        seen, mom = see["cuts"] + see["soft"], R["moments"]
        far = "key_frame_every_s" in see["facts"]     # seen by its key frames: when a picture changes is then not known well enough to hold against a beat
        R["picture"] = picture(see["cuts"], see["soft"], None if far else see["move"], S, None if far else o, [] if far else [m for m in mom if not opens(R, m)], lev, part)
        R["picture"].update(see["facts"], at=sorted(seen)[:60])
    if outdir:
        R.update(drawn(outdir, R, S, lev, o, L, see and see["film"], see["cuts"] if see else ()))
    return R


def long(f, opt, eyes, dur, outdir):
    """A file over ten minutes, ten minutes at a time: the voice all the way, the music where it plays. No bar by bar score."""
    at, got, ss = [float(q) for q in np.arange(0, dur, MAX_S)], [], float(opt.get("ss") or 0)
    if len(at) > 1 and dur - at[-1] < 5:
        at.pop()
    for i, a in enumerate(at):
        end = {} if i == len(at) - 1 and not opt.get("t") else {"t": min(MAX_S, dur - a)}
        try:
            r = listen(f, dict(opt, ss=ss + a, **end))
        except Nothing as e:
            r = dict(e.known, music=False, voice=None, note=str(e), dur=min(MAX_S, dur - a))
        got.append((a, r))
    heard = [(a, r) for a, r in got if r.get("edges")]
    if not heard:
        raise Nothing("the sound track is there but silent")
    w = np.array([max(r["dur"], .1) for _, r in heard])
    R = dict(ears=heard[0][1].get("ears", True), long=True, edges=[round(heard[0][0] + heard[0][1]["edges"][0], 2), round(heard[-1][0] + heard[-1][1]["edges"][1], 2)],
             one_side=heard[0][1]["one_side"] if len({r["one_side"] for _, r in heard}) == 1 else None, stereo=max((r["stereo"] for _, r in heard), key=[r["stereo"] for _, r in heard].count),
             cancels=any(r["cancels"] for _, r in heard), rms_db=round(float(10 * np.log10((w * 10 ** (np.array([r["rms_db"] for _, r in heard]) / 10)).sum() / w.sum())), 1), floor_db=min(r["floor_db"] for _, r in heard),
             curve=[q for a, r in got for q in (r.get("curve") or [-90] * int(r["dur"]))], cut_off=heard[-1][1].get("cut_off") and round(dur, 2), pulse=None, sections=[], moments=[], unread=True, voice=None, singer=next((r["singer"] for _, r in heard if r.get("singer")), None))
    mv = lambda rows, a: [[round(q[0] + a, 2)] + list(q[1:]) for q in rows]
    talk, plays, parts = [(a, r["voice"], r) for a, r in heard if r["voice"]], [], []
    for a, r in heard:
        if r["music"]:
            plays += [[round(p + a, 2), round(q + a, 2)] for p, q in r.get("plays") or [[0, r["dur"]]]]
            if not r.get("unread"):
                p, k = r["pulse"], r["key"]
                parts.append(dict(t0=round(a + r["part"][0], 1) if r.get("part") else a, t1=round(a + r["part"][1], 1) if r.get("part") else round(a + r["dur"], 1), bpm=p and p["bpm"], steady=p and p["steady"], key=k["name"] if k["clear"] else None,
                                  feels=r["feel"]["reads_as"], energy=r["feel"]["energy"], names=[q[0] for q in (r["names"] or {}).get("instruments", [])[:3]], big=r["big"] and dict(t=round(r["big"]["t"] + a, 2), kind=r["big"]["kind"]),
                                  over=(r["voice"] or {}).get("voice_minus_music_db")))
    joined = []
    for p, q in plays:
        if joined and p - joined[-1][1] < 2:
            joined[-1][1] = q
        else:
            joined.append([p, q])
    R.update(music=bool(joined), plays=joined, stretches=parts)
    if talk:
        ph = [[round(p + a, 2), round(q + a, 2)] for a, v, _ in talk for p, q in v["phrases"]]
        gaps = [(round(c - b, 2), b) for (_, b), (c, _) in zip(ph, ph[1:])]
        on, off = [v["under"] for _, v, r in talk if r["music"]], [v.get("room") or v["under"] for _, v, r in talk if v.get("room") or not r["music"]]
        rank = lambda u: ({"hum": 0, "noise": 1}.get(u["kind"], 2), u.get("under_db", 99))
        over = [(v["voice_minus_music_db"], a, v) for a, v, _ in talk if v.get("voice_minus_music_db") is not None]
        R["voice"] = dict(share=round(sum(v["share"] * r["dur"] for _, v, r in talk) / dur, 2), phrases=ph, levels=[q for a, v, _ in talk for q in mv(v["levels"], a)], pauses=[q for a, v, _ in talk for q in mv(v["pauses"], a)],
                          crowded=[[round(p + a, 2), round(q + a, 2), g] for a, v, _ in talk for p, q, g in v.get("crowded", [])],
                          longest_pause=list(max(gaps))[::-1] if gaps else None, under=max(on, key=lambda u: u.get("under_db_phone", 0)) if on else min(off, key=rank))
        if off:
            worst = R["voice"]["room" if on else "under"] = dict(min(off, key=rank))
            worst["where"] = [[a, round(a + r["dur"], 1)] for a, v, r in talk for u in [v.get("room") or v["under"]] if (v.get("room") or not r["music"]) and u["kind"] == worst["kind"] and u.get("under_db", 99) <= worst.get("under_db", 99) + 6]
        if over:
            g, a, v = min(over, key=lambda q: q[0])
            R["voice"].update(voice_minus_music_db=g, music_steps_back_db=v.get("music_steps_back_db"), weakest=v.get("weakest") and [round(v["weakest"][0] + a, 2), v["weakest"][1]])
    see = eyes.get() if eyes is not None else None
    if see:
        R["picture"] = picture(see["cuts"], see["soft"], None, None, None, [], None)
        R["picture"].update(see["facts"], at=sorted(see["cuts"] + see["soft"])[:60])
    c = np.array(R["curve"], float)
    R.update(drawn(outdir, dict(R, dur=dur), None, np.maximum(c - np.percentile(c, 97), -60), None, None, see and see["film"], see["cuts"] if see and len(see["cuts"]) < 400 else (), 1.0))
    return R


def opens(R, m):
    """A lift that only starts a build is a promise, not the payoff."""
    return m["kind"] == "lift" and any(q["role"] == "build" and abs(q["t0"] - m["t"]) < .4 for q in R["sections"])


def music(R, S, x16, w, talk, o, singer, opt):
    """The music: beats, harmony, parts, moments, layers, feel. Written into R."""
    on_top = bool(talk and talk[0].mean() > .5)       # somebody talks most of the time: names for the instruments would describe the voice
    under = S["vm"] is not None
    naming = ThreadPoolExecutor(1).submit(tags, x16, w, talk[0] if talk else None) if has(w, "names") and not on_top else None              # slow, so it runs beside the rest
    L = bar_lines(S, o)
    Hm = harmony(S, o, L)
    fixed = loop_text(Hm, bar_chords(Hm, len(L) - 1, o["meter"] if o else 4))[0]
    arc, cut = o is not None and (not o["steady"] or not under and not fixed and S["dur"] <= 90), []      # music written to scenes: it changes with the story, not every 8 bars
    if arc:
        cut = mood_parts(S, o["b"], Hm["key"] % 12, 7 if under else 12 if o["steady"] else 10)
        if cut and o["_L"] is not None:               # a new part opens on "one"
            early = np.full(len(o["b"]), 12.0 if o["steady"] else 5.0)
            early[cut] = -3 if under else -8
            o["pos"] = count(o["_L"], o["b"], early)
            L = bar_lines(S, o)
            Hm = harmony(S, o, L)
    Q = per_bar(S, L, o)
    sg = sections(Q)[0]
    if arc:
        k = sorted({int(np.abs(np.array(L) - o["b"][q]).argmin()) for q in cut} - {0, len(L) - 1})
        sg = list(zip([0] + k, k + [len(L) - 1]))
    T1, T2, over = naming.result() if naming else ({}, {}, 0.0)
    pres = present(S, Q, sum(T1[q] for q in ("drums", "beat", "beats", "techno")) if T1 and not over > .5 else None)
    weigh(Q, sg, pres)
    lev, air = curves(S)
    mom = moments(S, Q, L, sg, o, pres, lev, air)
    feel = feel_of(S, Q, o, Hm, pres, T1, T2)
    sec = name_sections(Q, L, sg, mom, .35 + .065 * feel["energy"], [colour(S, L[a], L[b], Hm["key"] % 12) for a, b in sg])
    meter = o["meter"] if o else 4
    chd = bar_chords(Hm, len(L) - 1, meter)
    fl_ = flats(Hm["key"])
    chd, Hm["runs"] = [spell(c, fl_) for c in chd], [[t_, spell(c, fl_)] for t_, c in Hm["runs"]]
    loop, text = loop_text(Hm, chd)
    big = max((m for m in mom if m["kind"] in ("drop", "lift")), key=lambda m: m["size"], default=None)
    k, alt = Hm["key"], Hm["alt"]
    same = (k < 12) != (alt < 12) and (k % 12 - alt % 12) % 12 == (3 if k < 12 else 9)
    clear = bool(Hm["sure"] >= .06 and Hm["key_gap"] >= .02)
    (sc, west, ind, use), gap = scale_of(S["T"], k % 12, k >= 12)
    raga = modal(S["T"]) if not clear and T1 and (singer or max(T1[q] for q in ("flute", "violin", "sitar", "solo", "indian", "vocal")) >= .15) and not pres["hat"] else None
    words, dev = tone_of(Q)
    R["sections"] = sec
    E = Q["e"][:, (S["fc"] > 900) & (S["fc"] < 4400)].sum(1)                                    # loudness jumps here go with chills (Nagel 2008)
    skin = []
    for m in mom:
        if m["kind"] in ("drop", "lift", "hit") and not opens(R, m):
            i = int(np.clip(np.searchsorted(L, m["t"] + .05) - 1, 1, len(E) - 1)) if len(E) > 1 else 0
            g = float(db(E[i:i + 2].mean()) - db(E[max(0, i - 2):i].mean())) if i else 0
            skin.append((m["size"] + np.clip(g, 0, 15) / 15, m["t"], m["why"]))
    b = o["b"] if o else []
    gaps = np.diff(b)
    R.update(pulse=dict(bpm=round(o["bpm"], 2), steady=o["steady"], moves=None if o["steady"] else [int(round(60 / q)) for q in np.percentile(gaps, [85, 15])], beats=None if o["steady"] else [round(float(q), 2) for q in b],
                        meter=o["meter"], first=round(float(b[0]), 3), period=round(60 / o["bpm"], 5), one=round(float(b[o["pos"] == 0][0]), 3) if (o["pos"] == 0).any() else None, grip=round(o["beat"], 2), sure_of_one=round(o["sure"], 2),
                        also=round(o["bpm"] * 2) if o["bpm"] < 82 else round(o["bpm"] / 2) if o["bpm"] > 145 else None) if o else None,
             key=dict(name=key_name(k), same_notes=bool(same), clear=clear, sure=round(min(1.0, Hm["key_gap"] * 3), 2), scale=[west, ind] if clear and gap > .12 and sc > .9 else None, modal=dict(home=NOTES[raga[0]], notes_of=raga[2], western=raga[1]) if raga else None,
                      tuning_cents=int(round(100 * S["tune"])), **{"or": key_name(alt)}),
             chords=dict(loop_bars=loop, loop=text, sure=round(Hm["sure"], 2), runs=Hm["runs"]), moments=mom, groove=groove(S, Q, L, o, pres), feel=feel, names=named(T1, T2), tone=dict(words=words, bands=dev), singer=singer,
             phone=on_phone(S, Q, L, sg, big), ending=ending(S, Q, Hm, L, o, lev), skin=[[t, why] for _, t, why in sorted(skin, reverse=True)[:3]], big=big and dict(t=big["t"], kind=big["kind"]),
             names_through_voice=bool(over > .3), names_skipped=on_top, _first=int(Hm["bar_of"][Hm["starts"][0]]) if len(Hm["starts"]) else 0,
             bars=dict(t=[round(float(q), 2) for q in L[:-1]], chords=chd, energy=[round(float(q) * (.35 + .065 * feel["energy"]), 1) for q in Q["energy_bar"]], on={q: [bool(b) for b in v] for q, v in Q["on"].items()},
                       lane={q: [round(float(b), 1) for b in np.clip(Q["lanes"][q], -40, 9)] for q in WORD}))
    if R["voice"]:
        R["voice"].update(under_voice(S, Q, L) or {})
    return Q, L, o, lev


def babble(sr, dur=12):
    """A made-up voice: no words, but a pitch that falls, vowels that change and short breaths. The speech detector takes it for a person."""
    r, x, t = np.random.default_rng(1), np.zeros(int(dur * sr)), .1
    vowels = np.array([(730, 1090, 2440), (530, 1840, 2480), (270, 2290, 3010), (570, 840, 2410), (300, 870, 2240), (640, 1190, 2390)], float)
    while t < dur - 2.5:
        m = int(r.integers(5, 10))
        edge = np.r_[0, np.cumsum(r.uniform(.13, .24, m))]
        mid, mouth, n = (edge[:-1] + edge[1:]) / 2, vowels[r.integers(0, 6, m)], np.arange(int(edge[-1] * sr)) / sr
        f = 120 * (1.12 - .22 * n / n[-1]) * (1 + .05 * np.sin(14.5 * n))
        y = sum(sum(w / (1 + ((f * h - np.interp(n, mid, mouth[:, j])) / b) ** 2) for j, (w, b) in enumerate(((1, 70), (.5, 90), (.25, 140)))) / h ** .35 * np.sin(2 * np.pi * h * np.cumsum(f) / sr + h) for h in range(1, 40))
        y = y * np.interp(n, np.sort(np.r_[edge, mid]), [.12 if i % 2 == 0 else 1 for i in range(2 * m + 1)])
        x[int(t * sr):int(t * sr) + len(y)] += y[:len(x) - int(t * sr)]
        t += len(y) / sr + r.uniform(.3, .6)
    return x / np.abs(x).max() * .5


def selftest(tmp):
    """Writes a song with known answers and checks they come back: 100 bpm, Am F C G, a stop, a drop at 12.0 s. Then a voice alone, which must not become music."""
    import wave
    sr, beat, r = 22050, .6, np.random.default_rng(1)
    x = np.zeros(int(sr * 60 * beat) + sr // 2)
    chord = [(57, 60, 64), (53, 57, 60), (48, 52, 55), (55, 59, 62)]
    hz = lambda n: 440 * 2 ** ((n - 69) / 12)

    def put(t, y):
        i = int(t * sr)
        x[i:i + len(y)] += y[:len(x) - i]
    for bar in range(15):
        n = np.arange(int(4 * beat * sr)) / sr
        env = np.minimum(1, np.minimum(n * 20, (n[-1] - n) * 20))
        put(bar * 4 * beat, sum(np.sin(2 * np.pi * hz(p + 12 * o) * n) * .06 / (o + 1) for p in chord[bar % 4] for o in (0, 1)) * env)
        if bar < 5:
            continue
        for q in range(8):
            t, u = (bar * 4 + q / 2) * beat, np.arange(int(.25 * sr)) / sr
            put(t, r.standard_normal(len(u)) * np.exp(-u * 90) * .05)
            put(t, np.sin(2 * np.pi * hz(chord[bar % 4][0] - 24) * u) * np.exp(-u * 6) * .22)
            if q % 2 == 0:
                put(t, np.sin(2 * np.pi * (48 * u + 3 * (1 - np.exp(-u * 38)))) * np.exp(-u * 12) * .6 + r.standard_normal(len(u)) * np.exp(-u * 260) * .15)
            if q in (2, 6):
                put(t, r.standard_normal(len(u)) * np.exp(-u * 22) * .25)
    x[int(19.5 * beat * sr):int(20 * beat * sr)] = 0
    def write(name, x):
        with wave.open(os.path.join(tmp, name), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(sr)
            w.writeframes((np.clip(x / np.abs(x).max() * .8, -1, 1) * 32767).astype("<i2").tobytes())
        return os.path.join(tmp, name)
    R = listen(write("song.wav", x), {}, None, tmp)
    ev = {m["kind"]: m["t"] for m in R["moments"] if m["kind"] in ("drop", "stop")}
    bad = [] if R["pulse"] and abs(R["pulse"]["bpm"] - 100) < .2 else ["tempo %s, want 100" % (R["pulse"] and R["pulse"]["bpm"])]
    bad += [] if R["key"]["name"] == "A minor" or R["key"]["or"] == "A minor" else ["key %s, want A minor" % R["key"]["name"]]
    bad += [] if R["chords"]["loop"] == "Am | F | C | G" else ["chords %s, want Am | F | C | G" % R["chords"]["loop"]]
    bad += [] if abs(ev.get("drop", 0) - 12) < .06 else ["drop %s, want 12.0" % ev.get("drop")]
    bad += [] if abs(ev.get("stop", 0) - 11.7) < .08 else ["stop %s, want 11.7" % ev.get("stop")]
    bad += [] if R.get("image") and os.path.getsize(R["image"]) > 5000 else ["no map image"]
    if R["ears"]:
        V = listen(write("voice.wav", babble(sr)))
        bad += [] if V["voice"] and not V["music"] and V["voice"]["share"] > .4 else ["a voice alone was read as music"]
    if bad:
        return False, "; ".join(bad)
    return True, "music ear ok: tempo, key, chords, stop and drop all read right. A voice is told from music" + ("" if R["ears"] else " ONLY WITH voice.npz, and that is missing") + ("" if R["names"] else ". Without names.npz: no instrument names")
