"""Rewrites README.md for the page on PyPI, where a link like docs/map.png leads nowhere: every link into this repository gets its full address.
The publish workflow runs it before the build. Run by hand it changes README.md in place, so do not commit the result."""
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW, PAGE = "https://raw.githubusercontent.com/ecodrix/earmark/main/", "https://github.com/ecodrix/earmark/blob/main/"


def full(text):
    place = lambda p: p if re.match(r"[a-z]+:|#|//", p) else (RAW if re.search(r"\.(png|svg|jpg|gif|webp)$", p.split("#")[0]) else PAGE) + p
    text = re.sub(r'\b(src|srcset|href)="([^"]+)"', lambda m: '%s="%s"' % (m.group(1), place(m.group(2))), text)
    return re.sub(r"(\]\()([^)\s]+)(\))", lambda m: m.group(1) + place(m.group(2)) + m.group(3), text)


if __name__ == "__main__":
    p = os.path.join(ROOT, "README.md")
    with open(p, encoding="utf-8") as fh:
        text = fh.read()
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(full(text))
