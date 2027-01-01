# earmark

Ears and eyes for agents, scripts and apps. Give it a sound or video file, get back what to repair and when.

```
$ earmark reel.mp4
EARMARK reel.mp4  0:31.2  voice over music. Checked as short (a guess, --for changes it)
FIX
1 PICTURE MISSES THE DROP at 0:09.6. Move the music 0.22 s later: then 4/5 on beat, 1/1 big moments together.
SOUND -14.5 LUFS (wants -14), peak -1.9 dBTP, mono
VOICE talks 39% of the time, longest pause 2.7 s at 0:22.4, 13 dB over the music (23 on a phone)
STORY
0:00.0  Opens, 4 bars, energy 6. Heard: kick, bass, chords.
0:09.3  STOP. Everything cuts out for 0.28 s.
0:09.6  DROP, 6 bars, energy 7. Low end lands, +4 dB, after a stop. Heard: kick, snare/clap, bass, chords, shimmer.
0:24.0  Winds down, 3 bars, energy 5. Out: snare/clap, shimmer. Same music as 0:00.0.
MUSIC 100.0 bpm steady, 4 beats a bar. A minor (same notes as C major). Chords Am | F | C | G ...
YOUR EAR
0:09.6 music peaks here, does the picture answer?
0:21.0 voice is closest to the music here, is every word clear?
```

![The same file as one picture: film frames, events, parts, loudness, drums, voice, chords and notes on one time axis](docs/map.png)

It runs on your machine with ffmpeg and numpy. Nothing is uploaded, no key is needed.

## It adapts to the file

Two seconds of silence are a fault in a reel and normal in an audiobook. Say what the file is for, or let earmark guess:

`short` `video` `podcast` `audiobook` `tv` `tv-us` `song` `take` `loop` `sound` `study`

```bash
earmark episode.mp3 --for podcast
earmark takes/                       # a whole folder, one line per file, and which one stands out
```

Your own rules go into an `earmark.json` in the project:

```json
{ "for": "podcast", "loudness": [-18, -15], "pause": 4, "ignore": ["two_levels"] }
```

What it finds: loudness, peaks, dead air, late starts, speech cut off at the end, hum, noise, music that crowds the voice or is lost on a phone, two people at two levels, sound on one side only, black or frozen pictures, cuts beside the beat, a drop the picture misses, loops that do not join. [Every purpose, setting and fix](skills/earmark/references/purposes.md)

## Install

It needs Python 3.8 or newer, numpy and ffmpeg, on Linux, Mac or Windows. What is missing, `earmark setup` fetches into a private folder. While this repository is private, the ways below work for people who have access to it.

| For | Do |
|---|---|
| Claude Code | `/plugin marketplace add ecodrix/earmark`, then `/plugin install earmark@ecodrix-earmark` |
| Claude app | Upload `earmark.skill` as a skill: from the [releases](../../releases), or packed from here with `cd skills && zip -r ../earmark.skill earmark` |
| Codex, Cursor and other agents | `npx skills add ecodrix/earmark` |
| A terminal | `pipx install "earmark[ffmpeg] @ git+https://github.com/ecodrix/earmark"` |
| Inside your app | Next section |

Once per machine: `earmark selftest`.

## Put it in an app

```bash
python3 skills/earmark/scripts/earmark.py bundle path/to/app/vendor
```

makes one folder that needs nothing else from here, and tests the copy. The app starts it and reads JSON:

```ts
const { stdout } = await run("python3", ["-I", "vendor/earmark/earmark.py", file, "--json", "--for", "short"]);
const { fix, your_ear } = JSON.parse(stdout);
// fix[0] = { id: "missed_moment", at: 9.6, what: "PICTURE MISSES THE DROP at 0:09.6", do: "Move the music 0.22 s later ...", move_s: 0.22 }
```

Every fix has an id and the numbers to act on, for a button or for another language. [All of it, with Python, exit codes and what to ship](skills/earmark/references/apps.md)

## What it cannot do

- Hear words or pronunciation. Use speech-to-text for that.
- Say whether it is good, natural or right for the story. It gives a person the few seconds to listen to.
- Know what you meant. Black, silence and a held picture can be on purpose.

How often it is right, measured on files with a known answer: [test scores](skills/earmark/references/music.md#6-how-good-it-is).

## Work on it

```bash
python -m unittest discover tests     # about a minute, every test sound is made from formulas
```

The folder `skills/earmark` is the whole program and what gets installed. The rest of the repository is for people who change it.

A new version: raise `VERSION` in `earmark.py` and `version` in `.claude-plugin/plugin.json`, write it into `CHANGELOG.md`, then `git tag v3.1 && git push --tags`. GitHub packs `earmark.skill` and makes the release.

## Licence

© 2027 ECODrIx. No licence has been chosen yet, so all rights are reserved for now. The two small models inside have licences of their own: [LICENSES.md](skills/earmark/scripts/LICENSES.md).
