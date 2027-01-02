#!/usr/bin/env python3
"""Builds the website: site/*.html goes into docs/, which GitHub Pages serves. Run it after changing a page: python3 site/build.py

A page starts with lines of "key: value" up to the first empty line. In the text, {{reading NAME}} puts in a printed reading from site/readings,
{{code LANGUAGE}} ... {{end}} a block with a copy button, {{plain}} ... {{end}} one without. With --check it only says whether docs/ is up to date."""
import glob, html, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SITE = "https://ecodrix.github.io/earmark/"
REPO = "https://github.com/ecodrix/earmark"


def read(*p):
    with open(os.path.join(ROOT, *p), encoding="utf-8") as fh:
        return fh.read()


VERSION = re.search(r'^VERSION = "(.+?)"', read("skills", "earmark", "scripts", "earmark.py"), re.M).group(1)
MARK = re.sub(r'<svg [^>]*>', '<svg viewBox="0 0 32 32" aria-hidden="true">', read("docs", "icon.svg").strip()).replace("#ffd84a", "var(--paper)").replace("#171d4f", "var(--ink)")


BAR = """<nav class="bar" aria-label="Pages">
<a class="name" href="{{home}}">{{mark}}earmark</a>
<a href="{{home}}#guides">Guides</a>
<a class="less" href="{{home}}#install">Install</a>
<a href="{{repo}}">GitHub</a>
</nav>"""


def page(path):
    head, body = read("site", path).split("\n\n", 1)
    m = dict(q.split(": ", 1) for q in head.splitlines())
    m["slug"] = "" if path == "index.html" else path[:-5] + "/"
    m["body"] = body
    return m


def block(m):
    kind, text = m.group(1), html.escape(m.group(2).strip("\n"), quote=False)
    return '<div class="code%s"><pre><code>%s</code></pre></div>' % (" has-copy" if kind.startswith("code") else "", text)


def filled(p, pages):
    b = re.sub(r"\{\{((?:code|plain)[^}]*)\}\}\n?(.*?)\{\{end\}\}", block, p["body"], flags=re.S)
    b = re.sub(r"\{\{reading ([\w-]+)(?: (\d+))?\}\}", lambda m: '<div class="sheet read"><pre><code>%s</code></pre></div>' % html.escape("\n".join(read("site", "readings", m.group(1) + ".txt").strip().splitlines()[:int(m.group(2) or 99)]), quote=False), b)
    guides = [q for q in pages if q["slug"] and q["slug"] != p["slug"]]
    b = b.replace("{{guides}}", '<ul class="links">\n%s\n</ul>' % "\n".join('<li><a href="{{up}}%s">%s <span>%s</span></a></li>' % (q["slug"], q["short"], q["about"]) for q in guides))
    return b.replace("{{bar}}", BAR).replace("{{home}}", "../" if p["slug"] else "./").replace("{{version}}", VERSION).replace("{{repo}}", REPO).replace("{{mark}}", MARK)


def facts(p):
    """What the page is, for search engines."""
    us = {"@type": "Organization", "name": "ECODrIx", "url": "https://ecodrix.com"}
    tool = {"@type": "SoftwareApplication", "@id": SITE + "#earmark", "name": "earmark", "description": p["description"], "url": SITE, "applicationCategory": "MultimediaApplication", "operatingSystem": "Windows, macOS, Linux",
            "softwareVersion": VERSION, "license": "https://opensource.org/license/mit", "isAccessibleForFree": True, "offers": {"@type": "Offer", "price": 0, "priceCurrency": "USD"}, "downloadUrl": REPO + "/releases", "sameAs": [REPO], "author": us}
    if not p["slug"]:
        return [tool]
    return [{"@type": "TechArticle", "headline": p["heading"], "description": p["description"], "url": SITE + p["slug"], "datePublished": p["date"], "dateModified": p["date"], "author": us, "publisher": us, "about": {"@id": SITE + "#earmark"}},
            {"@type": "BreadcrumbList", "itemListElement": [{"@type": "ListItem", "position": 1, "name": "earmark", "item": SITE}, {"@type": "ListItem", "position": 2, "name": p["short"], "item": SITE + p["slug"]}]}]


def built(p, pages):
    up = "../" if p["slug"] else ""
    t = read("site", "layout.txt")
    for k, v in dict(title=html.escape(p["title"]), description=html.escape(p["description"]), url=SITE + p["slug"], body=filled(p, pages), mark=MARK, version=VERSION, repo=REPO, site=SITE,
                     kind="article" if p["slug"] else "website", facts=json.dumps({"@context": "https://schema.org", "@graph": facts(p)}, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")).items():
        t = t.replace("{{%s}}" % k, v)
    return t.replace("{{up}}", up)


LIVE = ("Open a film like in an editor: try earmark's view", "A film with four mistakes, opened with earmark --view: player, tracks, sound waves and a flag on every fault. Press a flag to hear it, switch to the repaired version.")


def live():
    """docs/view/: the page that --view makes, as the tool makes it, with a small ad in it (site/view.json). A visitor can try it there."""
    t = read("skills", "earmark", "scripts", "view.html").replace("{{title}} | earmark", html.escape(LIVE[0]))
    d = dict(json.loads(read("site", "view.json")), first=0, version=VERSION)
    head = """<meta name="description" content="%s">
<link rel="canonical" href="%sview/">
<meta property="og:type" content="website">
<meta property="og:site_name" content="earmark">
<meta property="og:title" content="%s">
<meta property="og:description" content="%s">
<meta property="og:url" content="%sview/">
<meta property="og:image" content="%sog.png">
<meta name="twitter:card" content="summary_large_image">
<style>
body { grid-template-rows: auto minmax(0, 1fr) auto auto auto; grid-template-areas: "top top" "screen list" "keys list" "board board" "about about"; }
.about { grid-area: about; padding: .55rem 1.1rem .8rem; color: var(--dim); font-size: .93rem; text-wrap: pretty; }
.about a { color: var(--voice); text-underline-offset: 3px; }
.about code { font: inherit; color: var(--text); }
@media (width < 56rem) { body { grid-template-rows: repeat(6, auto); grid-template-areas: "top" "screen" "keys" "board" "list" "about"; } .about { padding: 1rem 1rem 1.6rem; border-top: 1px solid var(--line); } }
</style>
</head>""" % (html.escape(LIVE[1]), SITE, html.escape(LIVE[0]), html.escape(LIVE[1]), SITE, SITE)
    about = '<footer class="about">One command makes this page for your own file: <code>earmark tea-ad-2.mp4 --since tea-ad.mp4 --view</code>. This ad is drawn for it, its four mistakes are on purpose. <a href="../#install">Install earmark</a></footer>\n'
    t = t.replace("</head>", head, 1).replace('<script type="application/json"', about + '<script type="application/json"', 1)
    return t.replace("{{data}}", json.dumps(d, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/"))


def main():
    pages = sorted((page(os.path.basename(f)) for f in glob.glob(os.path.join(HERE, "*.html"))), key=lambda p: int(p["order"]))
    out = {("docs/" + p["slug"] + "index.html"): built(p, pages) for p in pages}
    out["docs/view/index.html"] = live()
    out["docs/sitemap.xml"] = '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n%s\n</urlset>\n' % "\n".join("<url><loc>%s%s</loc><lastmod>%s</lastmod></url>" % (SITE, slug, date) for slug, date in [(p["slug"], p["date"]) for p in pages[:1]] + [("view/", pages[0]["date"])] + [(p["slug"], p["date"]) for p in pages[1:]])
    out["docs/llms.txt"] = "# earmark\n\n> %s\n\nCode, MIT licence: %s\nInstall in Claude Code: /plugin marketplace add ecodrix/earmark, then /plugin install earmark@ecodrix-earmark\nInstall for other agents: npx skills add ecodrix/earmark\nInstall in a terminal: pipx install \"earmark[ffmpeg]\"\nSee it at work on a film with four mistakes: %sview/\n\n## Guides\n\n%s\n\n## Handbooks\n\n%s\n" % (
        pages[0]["description"], REPO, SITE, "\n".join("- [%s](%s%s): %s" % (p["short"], SITE, p["slug"], p["about"]) for p in pages[1:]),
        "\n".join("- [%s](https://raw.githubusercontent.com/ecodrix/earmark/main/skills/earmark/%s)" % q for q in (("How to run it and read it", "SKILL.md"), ("Every purpose, setting and fix", "references/purposes.md"), ("What it repairs, and the plan for an editing program", "references/repair.md"), ("The mix, the cuts, the words and the captions", "references/make.md"), ("Inside an app, with the JSON", "references/apps.md"), ("Reading music, test scores, every field", "references/music.md"))))
    out["docs/.nojekyll"] = ""
    old = [f for f, t in out.items() if not os.path.isfile(os.path.join(ROOT, f)) or read(*f.split("/")) != t]
    if "--check" in sys.argv:
        sys.exit("docs/ is not up to date, run: python3 site/build.py (%s)" % ", ".join(old) if old else 0)
    for f in old:
        os.makedirs(os.path.dirname(os.path.join(ROOT, f)), exist_ok=True)
        with open(os.path.join(ROOT, f), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(out[f])
    print("%d pages, %d files changed" % (len(pages), len(old)))


if __name__ == "__main__":
    main()
