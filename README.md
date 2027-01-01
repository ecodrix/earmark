# earmark: check audio and video files, know what to repair and at which second

[![tests](https://github.com/ecodrix/earmark/actions/workflows/test.yml/badge.svg)](https://github.com/ecodrix/earmark/actions/workflows/test.yml) [![MIT licence](https://img.shields.io/badge/licence-MIT-171d4f)](LICENSE) [![release](https://img.shields.io/github/v/release/ecodrix/earmark?color=171d4f)](https://github.com/ecodrix/earmark/releases)

Ears and eyes for AI agents, scripts and creators. Give earmark a sound or video file and it names what is wrong, and at which second: dead air, music over the voice, loudness (LUFS), hum, noise, black frames, cuts beside the beat. It works as a skill in Claude Code, Codex and Cursor, as a command, and inside your own app. Everything runs on your machine with ffmpeg and numpy.

https://github.com/user-attachments/assets/657a2244-f5e0-4d59-ba48-c9990a3f5d5e

That is the page you get with `--view`, for any sound or video file. **[Try it yourself, with the same film](https://ecodrix.github.io/earmark/view/)**

## Install

**Claude Code**

```
/plugin marketplace add ecodrix/earmark
/plugin install earmark@ecodrix-earmark
```

**Codex, Cursor and other agents**

```bash
npx skills add ecodrix/earmark
```

**A terminal**

```bash
pipx install "earmark[ffmpeg] @ git+https://github.com/ecodrix/earmark"
```

**Claude app:** add `earmark.skill` from the [releases](https://github.com/ecodrix/earmark/releases) as a skill. **Your own app:** [one command copies it in](#put-it-in-an-app).

It needs Python 3.8 or newer, numpy and ffmpeg, on Linux, Mac or Windows. What is missing, `earmark setup` fetches into a private folder. Once per machine: `earmark selftest`.

## How it works

<p><picture>
  <source media="(max-width: 700px)" srcset="docs/pictures/how-it-works-phone.svg">
  <img src="docs/pictures/how-it-works.svg" width="100%" alt="Three steps. earmark puts four flags on a film. An agent is told: repair all four. earmark compares both versions: four of four repaired.">
</picture></p>

This is what your agent reads, the worst fault first:

```
$ earmark tea-ad.mp4
EARMARK tea-ad.mp4  0:13.3  voice over music. Checked as short (a guess, --for changes it)
FIX
1 DEAD AIR 1.8 s at 0:06.1. Close the gap, or let the music carry it.
  after "every glass is empty.", before "So, set your alarm."
2 NOTHING TO HEAR FOR THE FIRST 1.5 s. Trim it, start on the first word or note.
  before "First chai, at six."
3 BLACK PICTURE 1.5 s at 0:06.2. If it is not planned, something did not load there.
  after "every glass is empty.", before "So, set your alarm."
4 MUSIC CROWDS THE VOICE at 0:04.0, about 3 dB apart there. Take the music down about 12 dB under that sentence. 15 to 20 apart is comfortable.
  "By nine, every glass is empty."
SOUND -14.0 LUFS (wants -14), peak -1.8 dBTP, narrow
...
YOUR EAR
0:04.0 is every word clear over the music?
0:06.1 dead air, or a pause on purpose?
0:10.3 does the ending feel finished?
```

And this after the repair:

```
$ earmark tea-ad-2.mp4 --since tea-ad.mp4
EARMARK tea-ad-2.mp4  0:10.0  voice over music. Checked as short (a guess, --for changes it)
SINCE tea-ad.mp4  4 of 4 repaired, nothing new. 0:13.3 became 0:10.0, -14.0 LUFS became -14.1
FIX nothing found
```

The sentences come from captions or a transcript next to the file, here `tea-ad.srt`. `--words FILE` takes them from elsewhere.

## What it finds

<p>
<a href="https://ecodrix.github.io/earmark/black-frames-freeze-silence/"><img src="docs/pictures/dead-air.svg" width="410" alt="Dead air: voice and music are both empty for 1.8 seconds between two sentences"></a>
<a href="https://ecodrix.github.io/earmark/music-under-voice-level/"><img src="docs/pictures/music-over-voice.svg" width="410" alt="Music over the voice: in one sentence the music is as tall as the voice and covers it, 3 dB apart"></a>
<a href="https://ecodrix.github.io/earmark/podcast-loudness-check/"><img src="docs/pictures/quiet-voice.svg" width="410" alt="One voice too quiet: the guest of a podcast is 9 dB quieter than the host"></a>
<a href="https://ecodrix.github.io/earmark/black-frames-freeze-silence/"><img src="docs/pictures/black-picture.svg" width="410" alt="Black picture: 1.5 seconds of black in a strip of film pictures"></a>
<a href="https://ecodrix.github.io/earmark/cuts-on-the-beat/"><img src="docs/pictures/beside-the-beat.svg" width="410" alt="Cut beside the beat: the picture changes 0.22 seconds after the strong beat"></a>
<a href="https://ecodrix.github.io/earmark/podcast-loudness-check/"><img src="docs/pictures/loudness.svg" width="410" alt="Too quiet or too loud: a podcast at -20.7 LUFS, the target is -16, so raise it 5 dB"></a>
</p>

All of it, in words:

| In | Faults it names, with the second |
|---|---|
| Voice | Dead air, a late start, speech cut off at the end, one line or one person quieter than the rest, mains hum, noise |
| Voice and music | Music that crowds the voice, all the way or under one sentence. Music that is lost on a phone |
| Level | Loudness in LUFS or dB RMS, true peak, sound on one side only, left and right that cancel out |
| Music | Loops that do not join, big moments that are only bass |
| Picture | Black frames, frozen pictures, cuts beside the beat, a drop the picture misses, the wrong size or length |
| A folder | One line per file, and the one that is louder or quieter than the others |

It ends with up to four places where a person should listen, and says what it did not judge.

## Look closer

| Add | And you get |
|---|---|
| `--view` | The page from the film above: player, tracks, sound waves, a flag on every fault. Press a flag to hear it. One file, works offline, easy to send |
| `--close` | One picture for your agent: the frames before, in and after every fault, and how voice and music stand there |
| `--since OLD_FILE` | What a repair did: what is gone, what is left, what is new. With `--view` both versions are on one page |

![What --close draws: a row per fault, each with four film frames and the waves of voice and music, the bad stretch in red](docs/close.png)

## It adapts to the file

Two seconds of silence are a fault in a reel and normal in an audiobook. Say what the file is for, or let earmark guess.

<p><picture>
  <source media="(max-width: 700px)" srcset="docs/pictures/purposes-phone.svg">
  <img src="docs/pictures/purposes.svg" width="100%" alt="Loudness it accepts and the longest silence, for each purpose. short: -16 to -12 LUFS, 0.8 s. video: -16 to -12 LUFS, 2 s. podcast: -17 to -14 LUFS, 3 s. tv: -23 LUFS, 3 s. tv-us: -24 LUFS, 3 s. audiobook: -23 to -18 dB RMS, 4 s.">
</picture></p>

There are rules for a `song`, a `take`, a `loop` and a `sound` too.

```bash
earmark episode.mp3 --for podcast      # -16 LUFS, voices at one level, no long gaps
earmark chapter-01.wav --for audiobook # the ACX rules: RMS, peak, noise floor, room tone
earmark takes/                         # a whole folder, one line per file
earmark reel.mp4 --fixes               # only what is wrong, for a quick second look
```

Your own rules go into an `earmark.json` in the project:

```json
{ "for": "podcast", "loudness": [-18, -15], "pause": 4, "ignore": ["two_levels"] }
```

[Every purpose, setting and fix](skills/earmark/references/purposes.md)

## It hears the music too

Tempo, key, chords, where the drop is, whether a loop joins. Told as a story, so that an agent can cut a film to it:

```
STORY
0:00.0  Opens, 4 bars, energy 6. Heard: kick, bass, chords.
0:09.3  STOP. Everything cuts out for 0.28 s.
0:09.6  DROP, 6 bars, energy 7. Low end lands, +4 dB, after a stop. Heard: kick, snare/clap, bass, chords, shimmer.
0:24.0  Winds down, 3 bars, energy 5. Out: snare/clap, shimmer. Same music as 0:00.0.
MUSIC 100.0 bpm steady, 4 beats a bar. A minor (same notes as C major). Chords Am | F | C | G ...
```

The same reel as one picture, which comes with every reading:

![Film frames, events, parts, loudness, drums, voice, chords and notes of a reel on one time axis](docs/map.png)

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

Every fix has an id and the numbers to act on, for a button or for another language. With `--view=FOLDER/` the app gets the editor page as files it can show. In a build, `--strict` ends with code 3 when something needs repair. [All of it, with Python, exit codes and what to ship](skills/earmark/references/apps.md)

## How fast, how right

<p><picture>
  <source media="(max-width: 700px)" srcset="docs/pictures/speed-phone.svg">
  <img src="docs/pictures/speed.svg" width="100%" alt="How long you wait against how long the file is. A 36-second reel in 1080p: 4 s. A 42-minute podcast: 26 s. An hour of film in 1080p: 66 s.">
</picture></p>

That is on two small cores. A line of voice-over takes less than a second, the same file again 0.1 s.

Measured on files with a known answer: 176 songs, voices in Telugu, Hindi and English, hundreds of mixes. [Test scores, the weak ones too](skills/earmark/references/music.md#6-how-good-it-is)

## What it cannot do

- Hear words or pronunciation. Use speech-to-text for that, and give earmark the transcript.
- Say whether it is good, natural or right for the story.
- Know what you meant. Black, silence and a held picture can be on purpose.

## Work on it

It said something wrong about your file? [Tell us](https://github.com/ecodrix/earmark/issues/new/choose), that helps most. Code, tests and how a version is made: [CONTRIBUTING.md](CONTRIBUTING.md). The website and the pictures here are made in `site/`.

## Licence

[MIT](LICENSE), © 2027 [ECODrIx](https://ecodrix.com). You may use it at work, change it and sell what you build with it. The two small models inside have licences of their own, MIT and ISC. The one that guesses instruments learned from music collections with their own terms, so a product you sell can leave it out with `--no-names`: [LICENSES.md](skills/earmark/scripts/LICENSES.md). The typeface is Recursive, under the [SIL Open Font License](docs/fonts/OFL.txt). The tea ad is drawn and composed in code for this page, the voice in it is Kokoro, an open speech model. Its four mistakes are on purpose.

This is not the Elixir Markdown parser of the same name.
