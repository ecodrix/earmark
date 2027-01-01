# earmark: check audio and video files, know what to repair and at which second

[![tests](https://github.com/ecodrix/earmark/actions/workflows/test.yml/badge.svg)](https://github.com/ecodrix/earmark/actions/workflows/test.yml) [![MIT licence](https://img.shields.io/badge/licence-MIT-171d4f)](LICENSE) [![release](https://img.shields.io/github/v/release/ecodrix/earmark?color=171d4f)](https://github.com/ecodrix/earmark/releases)

Ears and eyes for AI agents, scripts and creators. Give earmark a sound or video file and it lists what is wrong: dead air, music over the voice, loudness (LUFS), hum, noise, black frames, cuts beside the beat. It also tells the music as a story: tempo, key, chords, where the drop is. It works as a skill in Claude Code, Codex and Cursor, as a command, and inside your own app. Everything runs on your machine with ffmpeg and numpy.

[![A waveform with four flags on the seconds where something is wrong](docs/og.png)](https://ecodrix.github.io/earmark/)

**[Hear it on a clip with four mistakes](https://ecodrix.github.io/earmark/)**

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

## Install

| For | Do |
|---|---|
| Claude Code | `/plugin marketplace add ecodrix/earmark`, then `/plugin install earmark@ecodrix-earmark` |
| Codex, Cursor and other agents | `npx skills add ecodrix/earmark` |
| A terminal | `pipx install "earmark[ffmpeg] @ git+https://github.com/ecodrix/earmark"` |
| Claude app | Add `earmark.skill` from the [releases](https://github.com/ecodrix/earmark/releases) as a skill |
| Your own app | [One command copies it in](#put-it-in-an-app) |

It needs Python 3.8 or newer, numpy and ffmpeg, on Linux, Mac or Windows. What is missing, `earmark setup` fetches into a private folder. Once per machine: `earmark selftest`.

## What it finds

| In | Faults it names, with the second |
|---|---|
| Voice | Dead air, a late start, speech cut off at the end, one line or one person quieter than the rest, mains hum, noise |
| Voice and music | Music that crowds the voice, all the way or under one sentence. Music that is lost on a phone |
| Level | Loudness in LUFS or dB RMS, true peak, sound on one side only, left and right that cancel out |
| Music | Loops that do not join, big moments that are only bass |
| Picture | Black frames, frozen pictures, cuts beside the beat, a drop the picture misses, the wrong size or length |
| A folder | One line per file, and the one that is louder or quieter than the others |

It ends with up to four places where a person should listen, and says what it did not judge.

## It adapts to the file

Two seconds of silence are a fault in a reel and normal in an audiobook. Say what the file is for, or let earmark guess:

`short` `video` `podcast` `audiobook` `tv` `tv-us` `song` `take` `loop` `sound` `study`

```bash
earmark episode.mp3 --for podcast      # -16 LUFS, voices at one level, no long gaps
earmark chapter-01.wav --for audiobook # the ACX rules: RMS, peak, noise floor, room tone
earmark takes/                         # a whole folder, one line per file
earmark reel.mp4 --fixes               # after a repair: only what is still wrong
```

Your own rules go into an `earmark.json` in the project:

```json
{ "for": "podcast", "loudness": [-18, -15], "pause": 4, "ignore": ["two_levels"] }
```

[Every purpose, setting and fix](skills/earmark/references/purposes.md)

## Guides

- [Can Claude listen to audio or watch video?](https://ecodrix.github.io/earmark/can-claude-listen-to-audio/)
- [Check a podcast episode before you publish: LUFS, dead air, uneven voices](https://ecodrix.github.io/earmark/podcast-loudness-check/)
- [ACX check: is your audiobook chapter ready?](https://ecodrix.github.io/earmark/acx-audiobook-check/)
- [Find black frames, frozen pictures and silence in a video](https://ecodrix.github.io/earmark/black-frames-freeze-silence/)
- [How loud should music be under a voice?](https://ecodrix.github.io/earmark/music-under-voice-level/)
- [Do your cuts land on the beat?](https://ecodrix.github.io/earmark/cuts-on-the-beat/)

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

Every fix has an id and the numbers to act on, for a button or for another language. In a build, `--strict` ends with code 3 when something needs repair. [All of it, with Python, exit codes and what to ship](skills/earmark/references/apps.md)

## How fast, how right

| File | Time on two small cores |
|---|---|
| A line of voice-over | under 1 s |
| A 36-second reel in 1080p | 4 s |
| A 42-minute podcast | 26 s |
| An hour of 1080p video | 66 s |
| The same file again | 0.1 s |

Measured on files with a known answer: 176 songs, voices in Telugu, Hindi and English, hundreds of mixes. [Test scores, the weak ones too](skills/earmark/references/music.md#6-how-good-it-is)

One picture of the whole file comes with every reading, film frames, events, loudness, drums, voice, chords and notes on one time axis:

![The same reel as one picture: film frames, events, parts, loudness, drums, voice, chords and notes on one time axis](docs/map.png)

## What it cannot do

- Hear words or pronunciation. Use speech-to-text for that.
- Say whether it is good, natural or right for the story.
- Know what you meant. Black, silence and a held picture can be on purpose.

## Work on it

It said something wrong about your file? [Tell us](https://github.com/ecodrix/earmark/issues/new/choose), that helps most. Code, tests and how a version is made: [CONTRIBUTING.md](CONTRIBUTING.md). The website is in `site/`.

## Licence

[MIT](LICENSE), © 2027 [ECODrIx](https://ecodrix.com). You may use it at work, change it and sell what you build with it. The two small models inside have licences of their own, MIT and ISC. The one that guesses instruments learned from music collections with their own terms, so a product you sell can leave it out with `--no-names`: [LICENSES.md](skills/earmark/scripts/LICENSES.md). The typeface of the website is Recursive, under the [SIL Open Font License](docs/fonts/OFL.txt). The voice in its demo clip is Kokoro, the music is made from formulas.

This is not the Elixir Markdown parser of the same name.
