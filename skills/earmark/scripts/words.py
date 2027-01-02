"""Words: a script against what a speech-to-text program heard, the words of a script laid onto the voice without any such program, and captions moved onto
the voice. earmark knows no language. It compares what is written, and it knows where somebody speaks. Loaded by earmark.py, which hands itself over as E."""
import difflib
import os
import re
import unicodedata

import numpy as np

CONS = "kkggn" "ccjjn" "ttddn" "ttddn" "n" "ppbbm" "y" "rr" "lll" "v" "sss" "h"                   # the 37 consonants that nine scripts of India keep in the same order, from Devanagari to Malayalam
LATIN = (("sch", "sk"), ("tch", "\1"), ("ch", "\1"), ("sh", "s"), ("th", "t"), ("dh", "d"), ("bh", "b"), ("ph", "p"), ("kh", "k"), ("gh", "g"), ("jh", "j"), ("ce", "se"), ("ci", "si"), ("cy", "sy"), ("c", "k"), ("\1", "c"), ("wh", "v"), ("w", "v"), ("z", "j"), ("qu", "kv"), ("q", "k"), ("x", "ks"), ("f", "p"))
STOPS, HALTS = ".!?\u0964\u0965\u2026", ",;:\u2014\u2013"                                           # what ends a sentence, and what only lets the voice breathe
READ, FAST, SHOWN, LINE = 20, 30, .7, 5               # letters a second that guides for subtitles allow at most, and that nobody keeps up with. The shortest time a line is seen, and words in a line made here


def words_of(text):
    """The words of a text, without what stands around them. A word in Telugu or Hindi keeps its vowel signs."""
    t = unicodedata.normalize("NFC", text).replace("\u2019", "'")
    t = "".join("" if unicodedata.category(c) == "Cf" else " " if unicodedata.category(c)[0] in "PSZC" and c != "'" else c for c in t)           # the invisible joiners of Indian scripts part no word
    return [w.strip("'") for w in t.split() if w.strip("'")]


def key(word):
    """What a word sounds like, roughly, whatever it is written in: its consonants, and those that sound alike made one. "cheyyali", "cheyali" and the same
    word in Telugu letters give the same. Scripts that are neither Latin nor Indian stay as they are."""
    w = "".join(c for c in unicodedata.normalize("NFC", word).casefold() if c != "'" and unicodedata.category(c) != "Cf")
    for a, b in LATIN:
        w = w.replace(a, b)
    w = re.sub(r"m(?![aeioumy])|\u0c2e\u0c4d(?!\u0c2e)|\u092e\u094d(?!\u092e)", "n", w)            # an m that closes a syllable is written as a dot in Indian scripts, and that dot is also n
    w, out = "".join(c for c in unicodedata.normalize("NFD", w) if c.isascii() or not unicodedata.combining(c) or 0x900 <= ord(c) < 0xD80), []
    for c in w:
        o, k = ord(c), ord(c) & 0x7F
        if 0x900 <= o < 0xD80:
            out.append(CONS[k - 0x15] if 0x15 <= k <= 0x39 else "kkgjdrpy"[k - 0x58] if 0x58 <= k <= 0x5F else "n" if k in (1, 2) else "a" if 0x05 <= k <= 0x14 and not out else "")
        elif c in "aeiou":
            out.append("" if out else "a")            # a vowel counts only where a word begins with it
        else:
            out.append(c)
    k = re.sub(r"(.)\1+", r"\1", re.sub(r"(?<=.)y", "", "".join(out)))                             # a y inside a word is a glide: some write it, some do not
    return (k[:-1] + "n" if len(k) > 1 and k[-1] == "m" else k) or w


def plain(a, b):
    """Are two short words spelled the same, but for what people double or not? "lo" and "loo", "mi" and "mee" are. "in" and "on" are not."""
    once = lambda w: re.sub(r"(.)\1+", r"\1", w)
    a, b = a.casefold(), b.casefold()
    return once(a) == once(b) or once(a.replace("ee", "i").replace("oo", "u")) == once(b.replace("ee", "i").replace("oo", "u"))


def syllables(word):
    """How long a word takes to say, counted in syllables. Rough, and good enough to share out a sentence."""
    n = 0
    for c in unicodedata.normalize("NFC", word):
        k = ord(c) & 0x7F
        if 0x900 <= ord(c) < 0xD80:
            n += 1 if 0x05 <= k <= 0x14 or 0x15 <= k <= 0x39 or 0x58 <= k <= 0x5F else -1 if k == 0x4D else 0
    if n:
        return max(1, n)
    w = word.casefold()
    if any(c.isdigit() for c in w):
        return 2 * sum(c.isdigit() for c in w) + len(re.findall(r"[aeiouy]+", w))
    n = len(re.findall(r"[aeiouy]+", w)) if w.isascii() else sum(1 for c in w if not unicodedata.combining(c))
    return max(1, n - (1 if w.isascii() and n > 1 and re.search(r"[^aeiouyl]e$", w) else 0))


def heard_of(E, path, dur=None):
    """What a speech-to-text program wrote down, word by word: [[from, to, word], ...], from its JSON, from captions, or from plain text, which has no times."""
    if not os.path.isfile(path):
        raise E.Stop("not found: " + path)
    with open(path, encoding="utf-8-sig", errors="replace") as fh:
        text = fh.read()
    low = path.lower()
    try:
        rows = E.timed(E.json.loads(text)) if low.endswith(".json") else E.cues_of(text) if low.endswith((".srt", ".vtt")) else None
    except ValueError:
        raise E.Stop("%s is no JSON that can be read" % os.path.basename(path))
    if rows is None:
        return [[None, None, w] for w in words_of(text)]
    rows = sorted(r for r in rows if r[2] and r[1] >= r[0])
    if rows and dur and rows[-1][1] > 3 * dur + 5:    # some programs count in thousandths without saying so
        rows = [[a / 1000, b / 1000, w] for a, b, w in rows]
    out = []
    for a, b, line in rows:                           # a line becomes words, each as long as it is written
        parts = words_of(line)
        n, k = sum(len(w) + 1 for w in parts), 0
        for w in parts:
            out.append([round(a + (b - a) * k / n, 3), round(a + (b - a) * (k + len(w)) / n, 3), w])
            k += len(w) + 1
    if not out:
        raise E.Stop("no words with times in %s: SRT, VTT, JSON with a start, an end and a text for each word or line, or plain text" % os.path.basename(path))
    return out


def compare(E, script, heard):
    """A script against what was heard. Returns a dict: how many words each has, how many are the same, and fix: the places where they part, each with the
    second, the words of the script and the words heard. Spelling, capitals and the script a word is written in do not count, numbers in digits are left out."""
    clock, A, B = E.part("needs").clock, words_of(script), [r for r in heard if r[2]]
    if not A or not B:
        raise E.Stop("there are no words in the %s" % ("script" if not A else "transcript"))
    ka, kb = [key(w) for w in A], [key(r[2]) for r in B]
    twin = lambda i, j: not (A[i].isascii() and B[j][2].isascii() and max(len(A[i]), len(B[j][2])) <= 3) or plain(A[i], B[j][2])           # "in" and "on" have the same key, and are not the same word
    alike = lambda i, j: twin(i, j) and (ka[i] == kb[j] or len(ka[i]) > 2 and len(kb[j]) > 2 and difflib.SequenceMatcher(None, ka[i], kb[j], autojunk=False).ratio() >= .72)
    same, parts, skipped = 0, [], 0
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, ka, kb, autojunk=False).get_opcodes():
        if tag == "equal":
            odd = [k for k in range(i2 - i1) if not twin(i1 + k, j1 + k)]
            same += i2 - i1 - len(odd)
            parts += [dict(i=i1 + k, j=j1 + k, a=[A[i1 + k]], b=[B[j1 + k][2]]) for k in odd]
            continue
        if any(c.isdigit() for w in A[i1:i2] + [r[2] for r in B[j1:j2]] for c in w):             # "82" and "eighty two" cannot be told apart here: left out, and said so
            skipped += max(i2 - i1, 1)
            continue
        i, j, run = i1, j1, None                      # inside a stretch that differs: word by word while both have one, and what sounds alike is no fault
        while i < i2 or j < j2:
            if i < i2 and j < j2 and alike(i, j):
                same, run, i, j = same + 1, None, i + 1, j + 1
                continue
            if run is None:
                run = dict(i=i, j=j, a=[], b=[])
                parts.append(run)
            if i < i2:
                run["a"].append(A[i])
                i += 1
            if j < j2:
                run["b"].append(B[j][2])
                j += 1
    fix = []
    for q in parts:
        i, j, a, b = q["i"], q["j"], q["a"], q["b"]
        at = B[j][0] if j < len(B) and b else B[j - 1][1] if j else B[0][0] if B else None
        say = lambda words: '"%s"' % " ".join(words)
        near = lambda: "%s [%s] %s" % (" ".join(A[max(0, i - 3):i]), " ".join(a), " ".join(A[i + len(a):i + len(a) + 3]))
        id, what, do = ("word_missing", "WORDS MISSING%s: %s" % ("" if at is None else " at " + clock(at), say(a)), "The script says: %s. Say the line again, or take the words out of the script" % near().strip()) if not b else \
                       ("word_added", "WORDS ADDED%s: %s" % ("" if at is None else " at " + clock(at), say(b)), "They are not in the script, after %s. Cut them, or write them in" % say(A[max(0, i - 3):i])) if not a else \
                       ("word_other", "OTHER WORDS%s: %s, the script says %s" % ("" if at is None else " at " + clock(at), say(b), say(a)), "Say the line again if the script is right, or correct the script")
        fix.append(dict({"id": id, "what": what, "do": do, "script": " ".join(a), "heard": " ".join(b)}, **({} if at is None else {"at": round(at, 2)})))
    return dict(script_words=len(A), heard_words=len(B), same=same, share=round(same / max(1, len(A)), 3), left_out=skipped, fix=fix)


def told(E, q, names=("", "")):
    """What compare() returns, as text."""
    head = "WORDS %s  %d words in the script, %d heard, %d%% of the script is there" % (" against ".join(n for n in names if n), q["script_words"], q["heard_words"], round(100 * q["share"]))
    rows = ["%d %s. %s." % (k + 1, x["what"], x["do"]) for k, x in enumerate(q["fix"][:40])] + (["... and %d more" % (len(q["fix"]) - 40)] if len(q["fix"]) > 40 else [])
    return "\n".join([head, "FIX"] + rows if rows else [head, "FIX nothing found"]) + "\nNOT JUDGED how the words are pronounced%s" % (", %d numbers written in digits" % q["left_out"] if q["left_out"] else "")


def timer(talk, text):
    """The words of a script laid onto the voice, with no program that knows the language: [[from, to, word], ...], and for every word whether a line ends after
    it. The words are shared out over the time somebody speaks, by their syllables, and where the script has a full stop or a comma and the voice a pause, the two
    are pinned together. talk: the stretches of speech, as a review hears them."""
    W = []                                            # word, syllables, how strongly the text breaks after it
    for chunk in unicodedata.normalize("NFC", text).split():
        ws = words_of(chunk)
        for n, w in enumerate(ws):
            W.append([w, syllables(w) + .5, (2 if any(c in STOPS for c in chunk) else 1 if any(c in HALTS for c in chunk) else 0) if n == len(ws) - 1 else 0])
        if not ws and W and any(c in STOPS + HALTS for c in chunk):
            W[-1][2] = max(W[-1][2], 2 if any(c in STOPS for c in chunk) else 1)
    talk = [q for q in talk if q[1] > q[0]]
    if not W or not talk:
        return []
    for q in W:                                       # the last syllable before a break is drawn out, in every language
        q[1] += (0, .9, 1.5)[q[2]]
    heavy, long = np.cumsum([w[1] for w in W]), np.cumsum([b - a for a, b in talk])                   # the script in syllables, the voice in seconds of speech
    total, edge, i0, p0 = float(long[-1]), [], 0, 0.0   # edge: up to which word, at which second of speech
    for k in range(len(talk) - 1):                    # every pause of the voice looks for its full stop or comma
        v, left = float(long[k]), heavy[-1] - (heavy[i0 - 1] if i0 else 0)
        rate = (total - p0) / max(left, 1e-9)
        best = None
        for j in range(i0, len(W) - 1):
            if W[j][2]:
                miss = abs(p0 + (heavy[j] - (heavy[i0 - 1] if i0 else 0)) * rate - v) - (.25 if W[j][2] == 2 else 0)
                if best is None or miss < best[0]:
                    best = (miss, j)
        if best and best[0] <= max(.6, .4 * (v - p0)):
            edge.append((best[1], v))
            i0, p0 = best[1] + 1, v
    edge.append((len(W) - 1, total))
    at, i0, p0 = np.zeros(len(W) + 1), 0, 0.0
    for j, v in edge:                                 # between two pins the words share the time by their syllables
        w = np.cumsum([q[1] for q in W[i0:j + 1]])
        at[i0 + 1:j + 2] = p0 + (v - p0) * w / w[-1]
        i0, p0 = j + 1, v
    start = np.concatenate([[0], long[:-1]])

    def real(p, end=False):                           # a second of speech, as a second of the file
        k = int(min(len(talk) - 1, np.searchsorted(long, p, "left" if end else "right")))
        return round(float(talk[k][0] + min(p - start[k], talk[k][1] - talk[k][0])), 3)
    return [[real(at[n]), max(real(at[n]), real(at[n + 1], True)), W[n][0], W[n][2]] for n in range(len(W))]


def lines_of(timed, most=LINE):
    """Caption lines from timed words: a line ends where the script breaks, and a long stretch is split into even parts. [[from, to, text], ...]"""
    out, now = [], []
    for k, (a, b, w, ends) in enumerate(timed):
        now.append((a, b, w))
        if ends or k == len(timed) - 1:
            for part in np.array_split(np.arange(len(now)), -(-len(now) // most)):
                line = [now[q] for q in part]
                out.append([line[0][0], line[-1][1], " ".join(q[2] for q in line)])
            now = []
    return out


def stamp(t, comma=True):
    ms = int(round(t * 1000))
    return "%02d:%02d:%02d%s%03d" % (ms // 3600000, ms // 60000 % 60, ms // 1000 % 60, "," if comma else ".", ms % 1000)


def written(path, lines):
    """Caption lines as SRT or VTT, by the name of the file."""
    vtt = path.lower().endswith(".vtt")
    body = "\n".join("%s%s --> %s\n%s\n" % ("" if vtt else "%d\n" % (k + 1), stamp(a, not vtt), stamp(b, not vtt), t) for k, (a, b, t) in enumerate(lines))
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(("WEBVTT\n\n" if vtt else "") + body)
    return path


def letters(text):
    return sum(1 for c in text if not unicodedata.combining(c) and unicodedata.category(c) != "Mc")


def shift_of(cues, talk, most=5.0):
    """By how many seconds all the lines are late (or early, below zero): the shift at which lines begin where somebody begins to speak, and cover what is said.
    0 when no shift makes it clearly better."""
    if len(cues) < 3 or not talk:
        return 0.0
    a, b, s, e = np.array([q[0] for q in cues]), np.array([q[1] for q in cues]), np.array([q[0] for q in talk]), np.array([q[1] for q in talk])
    grid, step = np.arange(0, max(b.max(), e.max()) + 2 * most, .02), np.arange(-most, most + .01, .02)
    on = np.zeros(len(grid), bool)
    for x, y in zip(s, e):
        on[int((x + most) / .02):int((y + most) / .02)] = True
    seen = np.zeros(len(grid), bool)
    for x, y in zip(a, b):
        seen[int((x + most) / .02):int((y + most) / .02)] = True

    def score(d):
        k = int(round(d / .02))
        moved = np.roll(seen, -k)
        meet = np.exp(-(np.abs(s[:, None] - (a - d)[None, :]).min(1) / .15) ** 2).mean()           # how many beginnings of speech have a line that begins there
        return meet + (moved & on).sum() / max(1, (moved | on).sum())
    all_ = np.array([score(d) for d in step])
    best = float(step[all_.argmax()])
    if all_.max() < score(0.0) + .15:
        return 0.0
    near = [float(x) for x in (a - best - s[np.abs(s[None, :] - (a - best)[:, None]).argmin(1)]) if abs(x) < .2]                # and then as exactly as the lines allow
    return best + (float(np.median(near)) if len(near) >= 3 else 0.0)


def captions(E, media, sub, talk, dur):
    """Caption lines against the voice: what is wrong with them as a whole and line by line. talk: the stretches of speech. Returns the lines and a list of
    faults in the form of a review."""
    clock = E.part("needs").clock
    with open(sub, encoding="utf-8-sig", errors="replace") as fh:
        cues = [q for q in E.cues_of(fh.read()) if q[1] > q[0]]
    if not cues:
        raise E.Stop("no caption lines with times in " + os.path.basename(sub))
    starts, fix = np.array([a for a, _ in talk]), []
    off = shift_of(cues, talk)
    by_word = np.median([len(t.split()) for *_, t in cues]) <= 3 and np.median([b - a for a, b, _ in cues]) < .9      # one or two words at a time, as on reels: nobody reads those as lines
    add = lambda id, what, do, at=None, **more: fix.append(dict({"id": id, "what": what, "do": do}, **({} if at is None else {"at": round(at, 2)}), **more))
    if abs(off) > .15:
        add("captions_off", "CAPTIONS %d ms %s, all of them" % (abs(off) * 1000, "LATE" if off > 0 else "EARLY"), "Move them %.2f s %s" % (abs(off), "earlier" if off > 0 else "later"), by_s=round(-off, 3))
    spoken = lambda a, b: sum(max(0, min(b, d) - max(a, c)) for c, d in talk)
    mute = [[a, b] for a, b, _ in cues if spoken(a - off, b - off) < .3 * (b - a)]
    if mute and talk:
        add("caption_silent", "CAPTION WITH NOBODY SPEAKING, %s at %s" % ("%d lines" % len(mute) if len(mute) > 1 else "1 line", ", ".join(clock(a) for a, _ in mute[:6])), "Move the line onto its sentence, or take it out", mute[0][0], spots=mute)
    bare = []
    for c, d in talk:                                 # what is said between two captions, with a little patience at their edges
        for a, b in sorted([q[0] - off - .1, q[1] - off + .1] for q in cues) + [[1e9, 1e9]]:
            if min(a, d) - c >= .5:
                bare.append([round(c, 2), round(min(a, d), 2)])
            c = max(c, b)
            if c >= d:
                break
    if bare:
        add("speech_bare", "SPEECH WITHOUT A CAPTION, %.1f s in %d places, at %s" % (sum(d - c for c, d in bare), len(bare), ", ".join(clock(c) for c, _ in bare[:6])), "Write the lines that are missing", bare[0][0], spots=bare)
    fast = [[a, b] for a, b, t in cues if letters(t) / (b - a) > FAST and len(t.split()) > 1] if not by_word else []
    if fast:
        add("caption_fast", "CAPTION TOO FAST TO READ, %s at %s" % ("%d lines" % len(fast) if len(fast) > 1 else "1 line", ", ".join(clock(a) for a, _ in fast[:6])), "Over %d letters a second. Show it longer, or say less in it" % FAST, fast[0][0], spots=fast)
    over = [[a, b] for (a, b, _), (c, _, _) in zip(cues, cues[1:]) if b > c + .1]
    if over:
        add("caption_overlap", "CAPTIONS ON TOP OF EACH OTHER, %s at %s" % ("%d times" % len(over) if len(over) > 1 else "once", ", ".join(clock(a) for a, _ in over[:6])), "End each line before the next begins", over[0][0], spots=over)
    if cues[-1][1] > dur + .2:
        add("caption_late_end", "CAPTIONS RUN PAST THE END, by %.1f s" % (cues[-1][1] - dur), "End the last line with the file", cues[-1][0])
    return cues, fix, off, bool(by_word)


def retimed(cues, talk, dur, off, by_word):
    """The same lines on the voice: all moved by what they are off as a whole, each start on the beginning of speech when one is near, shown long enough to read,
    and none on top of the next."""
    starts, ends, out = np.array([a for a, _ in talk] or [0.0]), np.array([b for _, b in talk] or [dur]), []
    now = np.array([a - off for a, _, _ in cues])
    for k, (a, b, t) in enumerate(cues):
        a, b = a - off, b - off
        near = float(starts[np.abs(starts - a).argmin()])
        if a + off < .05 and off < -.15 and (starts <= a).any():                                # it was cut off at the start of the file: it belongs to the sentence before
            a = float(starts[starts <= a][-1]) if k else float(starts[0])
        elif abs(near - a) <= .25 and not by_word and np.abs(now - near).argmin() == k:          # one line for each beginning, the nearest
            a = near
        out.append([max(0.0, a, out[-1][0] + .1 if out else 0.0), b, t])
    for k, (a, b, t) in enumerate(out):
        nxt = out[k + 1][0] if k + 1 < len(out) else dur
        want = a + max(SHOWN, letters(t) / READ) if not by_word else b
        stop = ends[(ends >= b - .05).argmax()] + .3 if len(ends) and (ends >= b - .05).any() else b              # it may stay until the sentence is over, and a little longer
        out[k][1] = round(max(a + .1, min(max(b, min(want, stop)), nxt - .04, dur)), 3)
        out[k][0] = round(a, 3)
    return out
