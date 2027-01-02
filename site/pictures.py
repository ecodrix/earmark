#!/usr/bin/env python3
"""Draws the pictures of the README into docs/pictures. Run it after changing something here: python3 site/pictures.py

Waves, seconds and limits are real: site/pictures.json holds stretches of readings that earmark made, the limits come from needs.py. The letters
become outlines, so a picture looks the same everywhere. Needs fontTools and brotli (pip install fonttools brotli)."""
import html, importlib.util, json, math, os, re, sys

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, "docs", "pictures")
INK, LANE, CLIP, LINE, VOICE, MUSIC, RED, DIM, TEXT, GOOD = "#0e1233", "#171d4f", "#26307a", "#2b3374", "#ffd84a", "#8e9cff", "#ff5a6c", "#abb3e8", "#f2f3ff", "#63dca8"
with open(os.path.join(HERE, "pictures.json"), encoding="utf-8") as fh:
    D = json.load(fh)
spec = importlib.util.spec_from_file_location("needs", os.path.join(ROOT, "skills", "earmark", "scripts", "needs.py"))
NEEDS = importlib.util.module_from_spec(spec)
spec.loader.exec_module(NEEDS)


def face(name, weight=None):
    f = TTFont(os.path.join(ROOT, "docs", "fonts", name + ".woff2"))
    return instantiateVariableFont(f, {"wght": weight}) if weight else f


FACES = {"head": face("head"), "text": face("text", 400), "bold": face("text", 650)}


def width(text, size, font="bold"):
    f = FACES[font]
    return sum(f["hmtx"][f.getBestCmap().get(ord(c), ".notdef")][0] for c in text) * size / f["head"].unitsPerEm


LETTERS = {}                                          # each letter is drawn once per picture and used where it stands


def say(text, x, y, size, fill=TEXT, font="bold", anchor="start"):
    f, k = FACES[font], size / FACES[font]["head"].unitsPerEm
    x -= {"start": 0, "middle": .5, "end": 1}[anchor] * width(text, size, font)
    glyphs, names, out, at = f.getGlyphSet(), f.getBestCmap(), "", 0
    for c in text:
        g = names.get(ord(c), ".notdef")
        key = "%s%x" % (font[0], ord(c))
        if c != " ":
            if key not in LETTERS:
                pen = SVGPathPen(glyphs, lambda v: str(int(round(v))))
                glyphs[g].draw(TransformPen(pen, (1, 0, 0, -1, 0, 0)))
                LETTERS[key] = pen.getCommands()
            out += '<use href="#%s"%s/>' % (key, ' x="%d"' % at if at else "")
        at += f["hmtx"][g][0]
    return '<g fill="%s" transform="translate(%s %s) scale(%s)">%s</g>' % (fill, n(x), n(y), ("%.4f" % k).lstrip("0"), out)


def n(v): return ("%.1f" % v).rstrip("0").rstrip(".")


def wave(values, x0, x1, mid, half, fill, power=1.12):
    """A mirrored wave between two places."""
    step = (x1 - x0) / max(1, len(values) - 1)
    top = ["%s %s" % (n(x0 + i * step), n(mid - max(.7, v ** power * half))) for i, v in enumerate(values)]
    low = ["%s %s" % (n(x0 + i * step), n(mid + max(.7, v ** power * half))) for i, v in reversed(list(enumerate(values)))]
    return '<path fill="%s" d="M%sz"/>' % (fill, "L".join(top + low))


class Stretch:
    """A piece of a reading laid on the picture from left to right."""
    count = 0

    def __init__(self, d, x0, x1, a=None, b=None):
        self.d, self.x0, self.x1, self.a, self.b = d, x0, x1, d["a"] if a is None else a, d["b"] if b is None else b

    def x(self, t): return self.x0 + (t - self.a) / (self.b - self.a) * (self.x1 - self.x0)

    def piece(self, row, a, b):
        v, rate = self.d["rows"][row], len(self.d["rows"][row]) / (self.d["b"] - self.d["a"])
        i, j = int((a - self.d["a"]) * rate), int((b - self.d["a"]) * rate)
        return v[max(0, i):max(i + 2, j)]

    def clip(self, row, a, b, y, h, color, name="", size=14):
        a, b = max(a, self.a), min(b, self.b)
        x0, x1 = self.x(a) + 1, self.x(b) - 1
        head = size + 9 if name else 6
        mid, half = y + head + (h - head - 6) / 2, (h - head - 8) / 2
        s = '<rect x="%s" y="%s" width="%s" height="%s" rx="6" fill="%s" stroke="%s" stroke-opacity=".5"/>' % (n(x0), n(y), n(x1 - x0), n(h), CLIP, color)
        inner = '<clipPath id="%s"><rect x="%s" y="%s" width="%s" height="%s" rx="6"/></clipPath>'
        Stretch.count += 1
        key = "c%d" % Stretch.count
        s += inner % (key, n(x0), n(y), n(x1 - x0), n(h)) + '<g clip-path="url(#%s)"><g opacity=".45">%s</g>%s' % (key, wave(self.piece(row + 1, a, b), x0, x1, mid, half, color), wave(self.piece(row, a, b), x0, x1, mid, half, color))
        if name:
            while name and width(name, size) > x1 - x0 - 16:
                name = name[:-2].rstrip(" ,.") + "\u2026" if len(name) > 3 else ""
            s += say(name, x0 + 9, y + size + 4, size, color)
        return s + "</g>"


def zone(x0, x1, y0, y1):
    return '<g class="z"><rect x="%s" y="%s" width="%s" height="%s" fill="%s" fill-opacity=".24"/><rect x="%s" y="%s" width="%s" height="%s" fill="url(#h)"/></g>' % ((n(x0), n(y0), n(x1 - x0), n(y1 - y0), RED) + (n(x0), n(y0), n(x1 - x0), n(y1 - y0)))


def flag(x, y0, y1, text, color=RED, ink="#2b0410", size=17):
    w = width(text, size) + 34
    return '<g class="f"><rect x="%s" y="%s" width="2.5" height="%s" fill="%s"/><path d="M%s %sh%sl-9 %sl9 %sh-%sz" fill="%s"/>%s</g>' % (n(x), n(y0), n(y1 - y0), color, n(x), n(y0), n(w), n((size + 11) / 2), n((size + 11) / 2), n(w), color, say(text, x + 12, y0 + size + 1.5, size, ink))


def picture(name, w, h, body, title, sweep=None, late=0.0, head=None):
    """Writes one file. head: a title over the drawing. sweep: the place where the line that runs through meets the fault, as a share of the
    width. Then zone and flag appear."""
    css = ""
    if sweep is not None:
        meet = 6 + 38 * sweep
        css = ("<style>.p{animation:p 9s linear %.1fs infinite}.z,.f{animation:z 9s ease-out %.1fs infinite}.f{transform-box:fill-box;transform-origin:0 0}"
               "@keyframes p{0%%,6%%{transform:translateX(0);opacity:0}7%%{opacity:1}43%%{opacity:1}44%%,100%%{transform:translateX(%dpx);opacity:0}}"
               "@keyframes z{0%%{opacity:1}3%%,%.1f%%{opacity:0;transform:translateY(0)}%.1f%%{opacity:1}100%%{opacity:1}}"
               "@media (prefers-reduced-motion:reduce){.p{display:none}.z,.f{animation:none}}</style>") % (-late, -late, w, meet, meet + 2)
        body += '<rect class="p" x="0" y="34" width="2.5" height="%s" fill="#fff" opacity="0"/>' % n(h - 50)
    if head:
        body, h = say(head, 20, 43, 27, TEXT, "head") + '<g transform="translate(0 48)">%s</g>' % body, h + 48
    letters = "".join('<path id="%s" d="%s"/>' % q for q in LETTERS.items())
    LETTERS.clear()
    s = ('<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d" role="img" aria-label="%s"><title>%s</title>%s<defs><pattern id="h" width="9" height="9" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="1.6" height="9" fill="%s" fill-opacity=".55"/></pattern>%s</defs>'
         '<rect width="%d" height="%d" rx="16" fill="%s"/>%s</svg>\n') % (w, h, w, h, title, title, css, RED, letters, w, h, INK, body)
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, name + ".svg"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(s)
    print("%-16s %5.1f KB" % (name, len(s) / 1e3))


def lanes(w, *ys): return "".join('<rect x="0" y="%s" width="%d" height="%s" fill="%s"/>' % (n(y), w, n(h), LANE) for y, h in ys)


def scene(i):
    """One of the four pictures of the tea ad, as a symbol to use."""
    told = lambda m: say(html.unescape(m.group(2)), 0, 18, 62, m.group(1), "head", "middle")
    return '<symbol id="s%d" viewBox="0 0 1280 720" preserveAspectRatio="xMidYMid slice">%s</symbol>' % (i, re.sub(r'<text [^>]*fill="(#\w+)"[^>]*>(.*?)</text>', told, D["scenes"][i]))


def frame(i, x, y, w, h, r=6):
    """That picture on a film strip."""
    frame.count += 1
    return '<clipPath id="f%d"><rect x="%s" y="%s" width="%s" height="%s" rx="%s"/></clipPath><g clip-path="url(#f%d)"><use href="#s%d" x="%s" y="%s" width="%s" height="%s"/></g>' % (frame.count, n(x), n(y), n(w), n(h), r, frame.count, i, n(x), n(y), n(w), n(h))


frame.count = 0
def seconds(s, t0, t1, y, step=1): return "".join('<rect x="%s" y="%s" width="1.5" height="6" fill="%s" opacity=".6"/>%s' % (n(s.x(t)), n(y), DIM, say("%d:%02d" % (t // 60, t % 60), s.x(t) + 6, y + 9, 13, DIM, "text")) for t in range(math.ceil(t0), int(t1) + 1, step) if s.x(t) < s.x1 - 20)


W, H = 560, 236


def dead_air():
    s = Stretch(D["dead_air"], 16, W - 16)
    a, b = 6.1, 7.9
    body = lanes(W, (52, 74), (132, 74)) + "".join(s.clip(0, p, q, 55, 68, VOICE, t) for p, q, t in D["dead_air"]["said"]) + s.clip(2, 3.6, a, 135, 68, MUSIC, "Music") + s.clip(2, b, 9.9, 135, 68, MUSIC, "Music")
    picture("dead-air", W, H, body + zone(s.x(a), s.x(b), 52, 206) + flag(s.x(a), 14, 206, "1.8 s of nothing") + seconds(s, 4, 9.9, 213), "Two tracks, voice and music. Between two sentences both are empty for 1.8 seconds.", s.x(a) / W, 0, "Dead air")


def crowded():
    d, mid, half = D["crowded"], 116, 78
    k = len(d["rows"][1])
    step, out = (W - 48) / k, []
    x = lambda t: 24 + (t - d["a"]) / (d["b"] - d["a"]) * (W - 48)
    for i, (v, m) in enumerate(zip(d["rows"][1], d["rows"][3])):
        px = 24 + i * step
        for h, c in sorted(((v, VOICE), (m, MUSIC)), reverse=True):
            u = max(2.3, h ** 1.25 * half)
            out.append('<rect x="%s" y="%s" width="4.6" height="%s" rx="2.3" fill="%s"/>' % (n(px), n(mid - u), n(2 * u), c))
    a, b = 6.46, 9.95
    body = zone(x(a) - 3, x(b) + 4, 34, 198) + "".join(out) + flag(x(a) - 3, 14, 198, "3 dB apart") + say("clear", (x(4.2) + x(5.8)) / 2, 222, 17, VOICE, "bold", "middle") + say("drowned", (x(a) + x(b)) / 2, 222, 17, RED, "bold", "middle")
    picture("music-over-voice", W, H, body, "Voice in yellow, music in blue. In the second sentence the music is as tall as the voice and covers it.", x(a) / W, 3, "Music over the voice")


def quiet():
    d = D["episode"]
    s = Stretch(d, 16, W - 16)
    low = [q for q in next(f for f in d["fix"] if f["id"] == "two_levels")["spots"]]
    y, h, out = 62, 122, ""
    for p, q, _ in d["said"]:
        soft = any(abs(p - a) < .05 for a, _ in low)
        out += s.clip(0, p, q, y, h, VOICE)
        if soft:
            out += zone(max(16, s.x(p)), min(W - 16, s.x(q)), y, y + h)
    first = s.x(low[0][0])
    body = lanes(W, (58, 130)) + out + flag(first, 14, 188, "9 dB quieter") + say("Host", s.x(8.8), 216, 17, VOICE) + say("Guest", first + 2, 216, 17, RED) + say("Host", s.x(17.9), 216, 17, VOICE) + say("Guest", s.x(23.2), 216, 17, RED)
    picture("quiet-voice", W, H, body, "One track with two people in turn. The guest's waves are much smaller than the host's.", first / W, 6, "One voice too quiet")


def black():
    y, h = 64, 112
    w = h * 16 / 9
    x, out = 16 - w * .35, scene(1) + scene(2)
    at = 0
    for p, q in ((1, w), (1, w * .8), (None, 124), (2, w)):
        if p is None:
            at = x
            out += '<rect x="%s" y="%s" width="%s" height="%s" rx="6" fill="#000"/>' % (n(x), y, n(q), h)
        else:
            out += frame(p, x, y, q, h)
        x += q + 3
    body = lanes(W, (58, 124)) + '<clipPath id="all"><rect width="%d" height="%d" rx="16"/></clipPath><g clip-path="url(#all)">%s</g>' % (W, H, out) + zone(at, at + 124, 58, 182) + flag(at, 14, 182, "1.5 s of black")
    for i in range(6):
        body += '<rect x="%s" y="192" width="1.5" height="%d" fill="%s" opacity=".6"/>' % (n(34 + i * 100), 9 if i % 2 == 0 else 5, DIM)
    picture("black-picture", W, H, body, "A strip of film pictures. One of them is black.", at / W, 1.5, "Black picture")


def beat():
    b, y, h = D["beat"], 54, 84
    t0, t1 = 8.15, 11.3
    x = lambda t: 16 + (t - t0) / (t1 - t0) * (W - 32)
    cut, bar = b["cuts"][1], b["one"] + 12 * b["period"]
    w = h * 16 / 9
    left, right = scene(1), scene(2)
    px = x(cut) - 2
    while px > 0:
        px -= w
        left += frame(1, px, y, w - 2, h)
    px = x(cut) + 2
    while px < W:
        right += frame(2, px, y, w - 2, h)
        px += w
    body = lanes(W, (48, 96), (150, 40)) + left + right
    i = math.ceil((t0 - b["first"]) / b["period"])
    while b["first"] + i * b["period"] < t1:
        t = b["first"] + i * b["period"]
        main = abs((t - b["one"]) / b["period"] % 4) < .05 or abs((t - b["one"]) / b["period"] % 4 - 4) < .05
        body += '<rect x="%s" y="154" width="%s" height="%d" fill="%s"/>' % (n(x(t)), "3" if main else "1.5", 30 if main else 14, TEXT if main else DIM)
        i += 1
    body += zone(x(bar), x(cut), 48, 190) + flag(x(bar), 14, 190, "0.22 s beside the beat") + '<path d="M%s 204H%s" stroke="%s" stroke-width="2.5"/><path d="M%s 198l9 6l-9 6z" fill="%s"/>' % (n(x(bar)), n(x(cut) - 8), RED, n(x(cut) - 9), RED) + say("beat", x(bar) - 8, 209, 16, TEXT, "bold", "end") + say("cut", x(cut) + 8, 209, 16, TEXT)
    picture("beside-the-beat", W, H, body, "Two film pictures and a row of beats. The cut comes 0.22 seconds after the strong beat.", x(bar) / W, 4.5, "Cut beside the beat")


def loud():
    lo, hi, y = -28, -8, 104
    x = lambda v: 28 + (v - lo) / (hi - lo) * (W - 56)
    k = NEEDS.KINDS["podcast"]["loudness"]
    body = '<rect x="28" y="%d" width="%d" height="26" rx="13" fill="%s"/><rect x="%s" y="%d" width="%s" height="26" fill="%s"/>' % (y, W - 56, LANE, n(x(k[0])), y, n(x(k[2]) - x(k[0])), GOOD)
    body += "".join('<rect x="%s" y="%d" width="1.5" height="7" fill="%s" opacity=".6"/>' % (n(x(v)), y + 34, DIM) + say(str(v).replace("-", "\u2212"), x(v), y + 58, 15, DIM, "text", "middle") for v in range(-26, -8, 4))
    now, want = -20.7, k[1]
    body += say("your file", x(now), y - 20, 16, RED, "bold", "middle") + '<path d="M%s %dl-8 -11h16z" fill="%s"/>' % (n(x(now)), y - 2, RED) + say("target", x(want), y - 20, 16, GOOD, "bold", "middle") + '<path d="M%s %dl-8 -11h16z" fill="%s"/>' % (n(x(want)), y - 2, GOOD)
    body += '<path d="M%s %dH%s" stroke="%s" stroke-width="3"/><path d="M%s %dl11 7l-11 7z" fill="%s"/>' % (n(x(now)), y + 13, n(x(want) - 9), VOICE, n(x(want) - 11), y + 6, VOICE) + say("raise it 5 dB", (x(now) + x(want)) / 2, y + 86, 17, VOICE, "bold", "middle")
    picture("loudness", W, H, body, "A scale of loudness. The file sits at -20.7 LUFS, the target for a podcast is -16: raise it 5 dB.", head="Too quiet or too loud")


def editor(d, x, y, w, name, marks, good=False):
    """The tracks of the editor, small."""
    s, pw = Stretch(d, x + 10, x + w - 10), 42 * 16 / 9
    out = '<rect x="%d" y="%d" width="%d" height="196" rx="12" fill="%s" stroke="%s"/>' % (x, y, w, INK, LINE)
    shots = [0, 2.3, 4.6, 6.9, 10] if good else [0, 3.8, 6.23, 7.73, 10.2, 13.3]
    k = 0
    for i, (a, b) in enumerate(zip(shots[:-1], shots[1:])):
        x0, x1 = s.x(a) + 1, s.x(b) - 1
        if not good and i == 2:
            out += '<rect x="%s" y="%d" width="%s" height="42" rx="4" fill="#000"/>' % (n(x0), y + 38, n(x1 - x0))
            continue
        px, key = x0, "%s%d" % ("n" if good else "o", i)
        out += '<clipPath id="%s"><rect x="%s" y="%d" width="%s" height="42" rx="4"/></clipPath><g clip-path="url(#%s)">' % (key, n(x0), y + 38, n(x1 - x0), key)
        while px < x1:
            out += '<use href="#s%d" x="%s" y="%d" width="%s" height="42.5"/>' % (k, n(px), y + 38, n(pw + .5))
            px += pw
        out += "</g>"
        k += 1
    out += "".join(s.clip(0, p, q, y + 86, 46, VOICE) for p, q, _ in d["said"])
    spans = [[0, 10]] if good else [[1.5, 6.1], [7.9, 13.3]]
    out += "".join(s.clip(2, p, q, y + 138, 46, MUSIC) for p, q in spans)
    for a, b, rows, num, dx in marks:
        out += zone(s.x(a), s.x(b), y + rows[0], y + rows[1]) + '<rect x="%s" y="%d" width="1.8" height="%d" fill="%s"/><path d="M%s %dh23l-5 8.5l5 8.5h-23z" fill="%s"/>%s' % (n(s.x(a)), y + 12, rows[1] - 12, RED, n(s.x(a) + dx), y + 12, RED, say(num, s.x(a) + dx + 6, y + 26, 14, "#2b0410"))
    if good:
        out += '<path d="M%d %dh192l-7 10l7 10h-192z" fill="%s"/>%s' % (x + 10, y + 9, GOOD, say("4 of 4 repaired", x + 20, y + 24, 15, "#04301f"))
    return out


MARKS = [(0, 1.5, (86, 184), "2", 0), (3.97, 5.82, (86, 184), "4", 0), (6.1, 7.9, (86, 184), "1", 0), (6.23, 7.73, (38, 80), "3", 25)]
STEPS = "Three steps. earmark puts four flags on a film. An agent is told: repair all four. earmark compares both versions: four of four repaired."


def order(x, y):
    """What the agent is told."""
    return '<rect x="%d" y="%d" width="240" height="58" rx="13" fill="#fff"/>%s<rect x="%d" y="%d" width="40" height="40" rx="10" fill="#171d4f"/><path d="M%d %dv-15m-6.500 6.500l6.500 -6.500l6.500 6.500" fill="none" stroke="%s" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/>' % (
        x, y, say("Repair all four.", x + 17, y + 36, 20, "#171d4f"), x + 191, y + 9, x + 211, y + 37, VOICE)


def arrow(x, y, down=False):
    return '<g transform="translate(%d %d)%s"><path d="M0 0h20" stroke="%s" stroke-width="3.5" stroke-linecap="round"/><path d="M19 -9l13 9l-13 9z" fill="%s"/></g>' % (x, y, " rotate(90)" if down else "", DIM, DIM)


def flow():
    w, h, y = 1160, 326, 68
    films = "".join(map(scene, range(4)))
    body = films + editor(D["before"], 24, y, 408, "", MARKS) + editor(D["now"], 772, y, 364, "", [], True) + arrow(442, y + 75) + arrow(728, y + 75) + order(480, y + 46)
    for i, t in enumerate(("Claude Code, Codex,", "Cursor, your script")):
        body += say(t, 600, y + 134 + 22 * i, 17, DIM, "text", "middle")
    for x, t, side in ((24, "1. earmark flags it", "start"), (600, "2. Your agent repairs it", "middle"), (772, "3. earmark proves it", "start")):
        body += say(t, x, 44, 23, TEXT, "head", side)
    body += say("earmark tea-ad.mp4", 24, y + 228, 17, VOICE) + say("earmark tea-ad-2.mp4 --since tea-ad.mp4", 772, y + 228, 17, VOICE)
    picture("how-it-works", w, h, body, STEPS)
    w, y = 560, 64                                    # the same for a phone, from top to bottom
    films = "".join(map(scene, range(4)))
    body = films + say("1. earmark flags it", 20, 42, 27, TEXT, "head") + editor(D["before"], 20, y, 520, "", MARKS) + say("earmark tea-ad.mp4", 20, y + 228, 20, VOICE) + arrow(280, y + 250, True)
    y += 330
    body += say("2. Your agent repairs it", 20, y - 2, 27, TEXT, "head") + order(160, y + 24) + say("Claude Code, Codex, Cursor, your script", 280, y + 112, 20, DIM, "text", "middle") + arrow(280, y + 134, True)
    y += 214
    body += say("3. earmark proves it", 20, y - 2, 27, TEXT, "head") + editor(D["now"], 20, y + 20, 520, "", [], True) + say("earmark tea-ad-2.mp4 --since tea-ad.mp4", 20, y + 248, 20, VOICE)
    picture("how-it-works-phone", w, y + 274, body, STEPS)


def make():
    """One voice, one song and one script go in. The cuts, the captions and the music on its line come out. All of it as earmark made it."""
    d = D["make"]
    told = "A mix made by earmark: four film pictures that change on the beat before each sentence, a caption under each, the voice in yellow, and the music in blue under a line that is 17 dB down while somebody speaks, 8 dB higher in the pause, and fades out at the end."
    for name, w, size, y0 in (("make", 1160, 17, 20), ("make-phone", 560, 20, 20)):
        tall = name != "make"
        x0, x1 = (20, w - 20) if tall else (150, w - 24)
        s, fh, y, body = Stretch(d, x0, x1), 58 if tall else 92, y0, "".join(map(scene, range(4)))
        name_of = lambda t, at: say(t, 24, at, 18, DIM, "text") if not tall else ""
        over = lambda t, at: say(t, x0, at, size, DIM, "text") if tall else ""
        # the cuts
        body += over("Cuts, on the beat before each sentence", y + 16)
        y += 30 if tall else 6
        body += name_of("Cuts", y + fh / 2 + 6)
        for i, (a, b, _) in enumerate(d["shots"]):
            body += frame(i, s.x(a) + 1, y, s.x(b) - s.x(a) - 2, fh)
        y += fh + 8
        body += "".join('<rect x="%s" y="%s" width="2" height="%s" rx="1" fill="%s" opacity="%s"/>' % (n(s.x(t) - 1), n(y), 14 if any(abs(t - a) < .06 for a, *_ in d["shots"][1:]) else 7, VOICE if any(abs(t - a) < .06 for a, *_ in d["shots"][1:]) else DIM, 1 if any(abs(t - a) < .06 for a, *_ in d["shots"][1:]) else .6) for t in d["beats"])
        y += 30
        # the captions: each begins where its sentence begins
        body += over("Captions, timed from the script", y + 12)
        y += 24 if tall else 0
        high, starts = 44, [q[0] for q in d["said"]] + [1e9]
        body += name_of("Captions", y + high / 2 + 6)
        for k, ((a, _), (*_, t)) in enumerate(zip(d["said"], d["shots"])):
            p, words, rows, z = s.x(a), t.split(), [t], 15 if tall else 16
            room = min(s.x1, s.x(starts[k + 1]) - 5) - p - 14
            if width(t, z) > room:                    # in two lines, and smaller when it has to be
                cut = min(range(1, len(words)), key=lambda c: max(width(" ".join(words[:c]), z), width(" ".join(words[c:]), z)))
                rows = [" ".join(words[:cut]), " ".join(words[cut:])]
                while max(width(r, z) for r in rows) > room:
                    z -= .25
            q = p + max(width(r, z) for r in rows) + 14
            body += '<rect x="%s" y="%s" width="%s" height="%s" rx="5" fill="#fff" fill-opacity=".94"/>' % (n(p), n(y), n(q - p), high)
            body += "".join(say(r, p + 7, y + (27 if len(rows) == 1 else 18 + 17 * i), z, "#171d4f") for i, r in enumerate(rows))
        y += high + 16
        # the voice
        body += over("Voice, as it was", y + 12)
        y += 22 if tall else 0
        body += lanes(w, (y - 4, 82)) + name_of("Voice", y + 42) + "".join(s.clip(0, a, b, y, 74, VOICE) for a, b in d["said"])
        y += 92
        # the music and its line
        h = 118
        body += over("Music, and how loud it may be", y + 14)
        y += 24 if tall else 0
        body += lanes(w, (y - 4, h + 8)) + name_of("Music", y + 62) + s.clip(2, 0, d["b"], y, h, MUSIC)
        low, high = min(g for t, g in d["curve"] if t < d["done"][-1]["from"]), max(g for _, g in d["curve"])
        up = lambda g: min(y + h - 9, y + 58 + (low - g) * 2.6) if g < low else y + 58 - (g - low) / (high - low) * 38
        line = "L".join("%s %s" % (n(s.x(t)), n(up(g))) for t, g in d["curve"])
        body += '<path d="M%s" fill="none" stroke="#0e1233" stroke-width="7" stroke-linejoin="round" opacity=".55"/><path d="M%s" fill="none" stroke="#fff" stroke-width="3" stroke-linejoin="round" stroke-linecap="round"/>' % (line, line)
        lift = next(e for e in d["done"] if e["do"] == "lift")["where"][0]
        body += say("17 dB under the voice", s.x(.35), up(low) - 11, size - (2 if tall else 0), TEXT) + say("8 dB up", (s.x(lift[0]) + s.x(lift[1])) / 2, up(high) + 23, size - (2 if tall else 0), TEXT, "bold", "middle")
        body += say("fades out", s.x1 - 8, up(low) - 11, size - (2 if tall else 0), TEXT, "bold", "end")
        picture(name, w, int(y + h + 20), body, told)


def purposes():
    rows = [("short", "Reel, short, ad"), ("video", "YouTube, course"), ("podcast", "Podcast, interview"), ("tv", "European television"), ("tv-us", "American television"), ("audiobook", "ACX and Audible")]
    told = "For each purpose the loudness that is accepted and the longest silence: a short -14 LUFS and 0.8 seconds, a podcast -16 and 3 seconds, television -23 and -24, an audiobook -23 to -18 dB RMS."

    def scale(x0, x1, y0, y1, every, size):
        x = lambda v: x0 + (v + 28) / 18 * (x1 - x0)
        return x, "".join('<rect x="%s" y="%d" width="1" height="%d" fill="%s"/>' % (n(x(v)), y0, y1 - y0, LINE) + (say(str(v).replace("-", "\u2212"), x(v), y1 + 22, size, DIM, "text", "middle") if v % every == 0 else "") for v in range(-28, -9, 2))

    def row(k, x, p, y, size):
        q = dict(NEEDS.BASE, **NEEDS.KINDS[k])
        a, mid, b = q["loudness"] if q["loudness"] else (q["rms"][0], None, q["rms"][1])
        s = '<rect x="%s" y="%d" width="%s" height="18" rx="9" fill="%s" fill-opacity="%s"/>' % (n(x(a)), y - 9, n(x(b) - x(a)), MUSIC if mid is None else VOICE, ".75" if mid is None else ".4")
        s += say("dB RMS", x(b) + 9, y + 5, size - 3, MUSIC) if mid is None else '<circle cx="%s" cy="%d" r="9" fill="%s"/>' % (n(x(mid)), y, VOICE)
        return s + '<rect x="%s" y="%d" width="%s" height="18" rx="4" fill="%s"/>' % (n(p(0)), y - 9, n(p(q["pause"]) - p(0)), RED) + say("%g s" % q["pause"], p(q["pause"]) + 9, y + 6, size, TEXT)
    y0, each, p = 92, 50, lambda s: 880 + s / 4 * 220
    x, body = scale(430, 810, 68, y0 + 6 * each - 22, 4, 15)
    body += say("Say", 36, 50, 18, DIM, "text") + say("for", 176, 50, 18, DIM, "text") + say("Loudness it accepts, LUFS", x(-28), 50, 18, DIM, "text") + say("Longest silence", p(0), 50, 18, DIM, "text")
    for i, (k, about) in enumerate(rows):
        y = y0 + i * each
        body += say(k, 36, y + 6, 20, TEXT) + say(about, 176, y + 6, 18, DIM, "text") + row(k, x, p, y, 18)
    picture("purposes", 1160, y0 + 6 * each + 24, body, told)
    y0, each, p = 104, 76, lambda s: 392 + s / 4 * 104
    x, body = scale(28, 348, 66, y0 + 6 * each - 30, 4, 18)
    body += say("Loudness, LUFS", x(-28), 44, 20, DIM, "text") + say("Longest silence", p(0), 44, 20, DIM, "text")
    for i, (k, about) in enumerate(rows):
        y = y0 + i * each
        body += '<rect x="20" y="%d" width="520" height="30" fill="%s"/>' % (y - 24, INK) + say(k, 28, y - 2, 22, TEXT) + say(about, 28 + width(k, 22) + 14, y - 2, 20, DIM, "text") + row(k, x, p, y + 23, 20)
    picture("purposes-phone", 560, y0 + 6 * each + 12, body, told)


def speed():
    rows = [("A 36-second reel, 1080p", 36, 4.1, "4 s"), ("A 42-minute podcast", 2520, 26, "26 s"), ("An hour of film, 1080p", 3600, 66, "66 s")]
    told = "How long you wait against how long the file is: 4 seconds for a 36-second reel, 26 seconds for a 42-minute podcast, 66 seconds for an hour of film."
    for name, w, y0, each, x0, x1, size in (("speed", 1160, 44, 58, 330, 1040, 19), ("speed-phone", 560, 76, 92, 20, 540, 22)):
        body, tall = "", name != "speed"
        for i, (t, long, took, word) in enumerate(rows):
            y = y0 + i * each
            end, clock = x0 + max(7, (x1 - x0) * took / long), "%d:%02d:%02d" % (long // 3600, long // 60 % 60, long % 60) if long >= 3600 else "%d:%02d" % (long // 60, long % 60)
            body += say(t, 20 if tall else 36, y - 24 if tall else y + 7, size, TEXT) + '<rect x="%d" y="%d" width="%d" height="28" rx="5" fill="%s" stroke="%s"/><rect x="%d" y="%d" width="%s" height="28" rx="3" fill="%s"/>' % (x0, y - 14, x1 - x0, LANE, LINE, x0, y - 14, n(end - x0), VOICE)
            body += say(word, end + 12, y + 7, size, VOICE) + (say(clock, x1 - 12, y + 7, size - 2, DIM, "text", "end") if tall else say(clock, x1 + 14, y + 7, 18, DIM, "text"))
        picture(name, w, y0 + len(rows) * each - (48 if tall else 12), body, told)


if __name__ == "__main__":
    for draw in (dead_air, crowded, quiet, black, beat, loud, flow, make, purposes, speed):
        if len(sys.argv) < 2 or draw.__name__ in sys.argv[1:]:
            draw()
