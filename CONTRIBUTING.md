# Contributing

Bug reports, wrong readings and pull requests are welcome.

## It said something wrong about my file

That is the most useful report there is. Open an issue with the form "Wrong reading" and add the line earmark printed and what a person hears there. If you can share the file or a few seconds of it, attach them. If not, say what kind of file it is.

## Changing the code

```bash
git clone https://github.com/ecodrix/earmark && cd earmark
pip install numpy imageio-ffmpeg            # or an ffmpeg of your own
python -m unittest discover tests           # about four minutes
python skills/earmark/scripts/earmark.py FILE
```

- The program is eight files in `skills/earmark/scripts`: `earmark.py` runs things and reads the picture, `listen.py` is the ear, `needs.py` holds every rule about right and wrong, `repair.py` repairs, `build.py` mixes and plans cuts, `words.py` compares and times words, `serve.py` is the tool server, `view.py` shows it (`view.html` is the page of `--view`, in one piece, with its font inside). [More on how it is put together](skills/earmark/references/music.md#9-for-whoever-edits-the-code).
- Only numpy and ffmpeg. It has to run with Python 3.8, numpy 1.24 and ffmpeg 4.1, on Linux, Mac and Windows, without a network.
- A new finding needs a test with a sound made from formulas (`tests/sounds.py`), and a number for how often it is wrong on good files. A false alarm costs more than a miss.
- A new repair needs a test that the fault is gone, that nothing new is called, and that what was not wrong is as it was. It never writes over a file.
- Apps read the JSON. Keys and fix ids may be added, none may be renamed or removed.

## The website

The pages are in `site/`, one HTML file each. `python3 site/build.py` writes them into `docs/`, which GitHub Pages serves. Style, script, fonts and sound are in `docs/` itself. The printed readings in `site/readings` are real ones: print them again when the output changes.

`docs/view/` is the page of `--view` with a small ad in it, built from the same `view.html` and the reading in `site/view.json`. The pictures of the README come from `python3 site/pictures.py` (needs `pip install fonttools brotli`): the waves and seconds in them are real too, from `site/pictures.json`.

## A new version

Raise `VERSION` in `earmark.py` and `version` in `.claude-plugin/plugin.json`, write it into `CHANGELOG.md`, then publish a release with the tag `v` and that number. GitHub packs `earmark.skill` and adds it to the release.

The same tag builds the package for PyPI and checks it. It is sent there only when the repository variable `PYPI` is `on`: the two steps for that are at the top of `.github/workflows/pypi.yml`.
