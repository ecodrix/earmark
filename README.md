# earmark: check audio and video files, know what to repair and at which second

[![tests](https://github.com/ecodrix/earmark/actions/workflows/test.yml/badge.svg)](https://github.com/ecodrix/earmark/actions/workflows/test.yml) [![MIT licence](https://img.shields.io/badge/licence-MIT-171d4f)](LICENSE) [![release](https://img.shields.io/github/v/release/ecodrix/earmark?color=171d4f)](https://github.com/ecodrix/earmark/releases) [![PyPI](https://img.shields.io/pypi/v/earmark?color=171d4f)](https://pypi.org/project/earmark/) [![sponsor](https://img.shields.io/badge/sponsor-on_GitHub-171d4f)](https://github.com/sponsors/dhanesh1232)

Ears and eyes for AI agents, scripts and creators. Give earmark a sound or video file and it names what is wrong, and at which second: dead air, music over the voice, loudness (LUFS), hum, noise, black frames, cuts beside the beat. Then it repairs what a finished file lets it repair, and checks its own work. It also makes things: a voice mixed with its music, cuts on the beat, captions from a script. It works as a skill in Claude Code, Codex and Cursor, as a command, and inside your own app. Everything runs on your machine with ffmpeg and numpy.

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
pipx install "earmark[ffmpeg]"
```

**Claude app:** add `earmark.skill` from the [releases](https://github.com/ecodrix/earmark/releases) as a skill. **Your own app:** `pip install earmark`, or [one command copies it in](#put-it-in-an-app).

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

## Let it repair the file

An agent with the project at hand repairs there and renders again. When the file is all there is, earmark does it. It writes a new file next to yours, moves the captions along and checks what it made:

```
$ earmark tea-ad.mp4 --repair --music music.wav
...
REPAIRED tea-ad-repaired.mp4
The old file is as it was. Done:
- Cut 1.8 s, 0:06.1 to 0:07.9: dead air, black picture
- Cut 1.4 s, 0:00.0 to 0:01.4: nothing to hear yet
- Music 15 dB down, 0:04.0 to 0:05.8: it crowds the voice
- Loudness to -14 LUFS. Peaks at most -1.5 dBTP
CAPTIONS moved along: tea-ad-repaired.srt
EARMARK tea-ad-repaired.mp4  0:10.1  voice over music. Checked as short
SINCE tea-ad.mp4  4 of 4 repaired, nothing new. 0:13.3 became 0:10.1, -14.0 LUFS became -14.1
FIX nothing found
```

| It repairs | How |
|---|---|
| Dead air, a late start, a silent end, black in a hole | Cut out of picture and sound together, on whole frames. They stay in sync |
| Loudness, peaks, a file quieter than the others | Gain and a limiter, measured again after every other repair |
| A quiet line, a quiet guest | Each line goes to the level of the others |
| Mains hum | Learned in the pauses and subtracted. No filter cuts into the voice |
| Steady noise | Down by up to 12 dB, for an audiobook's noise floor up to 20 |
| Sound on one side, sides that cancel | Put right |
| Music over the voice | With `--music FILE`, the music of the film as a file of its own: only the music goes down, only under that sentence |

Your file is never touched and nothing is written over. What a finished file does not let it repair, it names with the reason: a word that is cut off, a picture that froze, the echo of a room. And where it cut, it tells you the second to listen to.

`--plan` prints the same edits and writes nothing, as text or as JSON, for an agent or an editing program that repairs on its own tracks. [What it does, and how well it does it](skills/earmark/references/repair.md)

## Let it make the mix, the cuts and the captions

<p><picture>
  <source media="(max-width: 700px)" srcset="docs/pictures/make-phone.svg">
  <img src="docs/pictures/make.svg" width="100%" alt="A mix made by earmark. Four film pictures change on the beat before each sentence, each caption begins with its sentence, and the music lies 17 dB under the voice, comes up by 8 dB in the pause and fades out at the end.">
</picture></p>

One voice, one song and one script went in. This came out:

```
$ earmark mix voice.wav song.mp3 --for short
MIXED voice-mixed.wav
The files you gave are as they were. Done:
- Music under the voice, 0:00.0 to 0:12.6, turned down 13 dB: the voice stands 17 dB over it
- Music 8 dB up where nobody speaks: 0:07.2 to 0:09.3
- Music fades out, 0:11.3 to 0:12.6
- Loudness to -14 LUFS. Peaks at most -1.5 dBTP
EARMARK voice-mixed.wav  0:12.6  voice over music. Checked as short
FIX nothing found
```

| You have | Run | You get |
|---|---|---|
| A voice, or a film with a voice, and a song | `earmark mix VOICE SONG` | The finished sound by one rule: the voice 17 dB over the music, lower where the song swells, up in the pauses, out by a fade, loudness for the purpose. `--plan` gives the gain line for your own tracks |
| A voice and a song, and no pictures yet | `earmark shots VOICE SONG` | Where the cuts go: a shot for every sentence, on the beat and on the drop |
| A voice and its script, in any language | `earmark words VOICE --script S.txt --write C.srt` | Captions, with no speech-to-text. Each line begins where its sentence begins |
| A script and a transcript | `earmark words VOICE --script S.txt --heard T.json` | Words that are missing, added or other, with the second. Telugu typed in English letters is compared with Telugu |
| Captions that do not fit | `earmark captions VOICE C.srt --repair` | What is wrong with them, and the same lines again, on the voice |

[What each one does, and how well](skills/earmark/references/make.md)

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
| `--since OLD_FILE` | What a repair did: what is gone, what is left, what is new. With `--view` both versions are on one page, after `--repair` too |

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
earmark takes/ --repair=clean/         # a repaired copy of every file that needs one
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

Every fix has an id and the numbers to act on, for a button or for another language. `--plan --json` turns them into edits for your own timeline: cut from here to there, this track 7 dB up. With `--view=FOLDER/` the app gets the editor page as files it can show. [All of it, with Python, exit codes and what to ship](skills/earmark/references/apps.md)

**As tools for an agent.** `earmark mcp` is a tool server for programs that speak the Model Context Protocol, on your machine, with no port open:

```bash
claude mcp add earmark -- earmark mcp      # Claude Code
codex mcp add earmark -- earmark mcp       # Codex
gemini mcp add earmark earmark mcp         # Gemini CLI
```

Cursor and others take `{"mcpServers": {"earmark": {"command": "earmark", "args": ["mcp"]}}}`.

**In a build.** The job fails when a sound or video file needs repair, and says where:

```yaml
- uses: ecodrix/earmark@v3.4
  with:
    files: public/audio
    for: podcast
```

## How fast, how right

<p><picture>
  <source media="(max-width: 700px)" srcset="docs/pictures/speed-phone.svg">
  <img src="docs/pictures/speed.svg" width="100%" alt="How long you wait against how long the file is. A 36-second reel in 1080p: 4 s. A 42-minute podcast: 26 s. An hour of film in 1080p: 66 s.">
</picture></p>

That is on two small cores. A line of voice-over takes less than a second, the same file again 0.1 s. To check, repair and check again takes about three times as long. Where a film is cut its picture is written anew, and that takes up to half as long as the film lasts.

Measured on files with a known answer: 176 songs, voices in Telugu, Hindi and English, hundreds of mixes. [Test scores, the weak ones too](skills/earmark/references/music.md#6-how-good-it-is)

## What it cannot do

- Hear words. Make a transcript with speech-to-text and earmark compares it with your script. Pronunciation it cannot judge.
- Say whether it is good, natural or right for the story.
- Know what you meant. Black, silence and a held picture can be on purpose.
- Repair what is not in the file: a word that is cut off, a picture that froze, the echo of a room.

## Work on it

It said something wrong about your file? [Tell us](https://github.com/ecodrix/earmark/issues/new/choose), that helps most. Code, tests and how a version is made: [CONTRIBUTING.md](CONTRIBUTING.md). The website and the pictures here are made in `site/`.

## Support it

earmark is free. If it saves you an evening of listening for faults, you can [sponsor the work on GitHub](https://github.com/sponsors/dhanesh1232), once or every month. A star helps others find it.

## Licence

[MIT](LICENSE), © 2027 [ECODrIx](https://ecodrix.com). You may use it at work, change it and sell what you build with it. The two small models inside have licences of their own, MIT and ISC. The one that guesses instruments learned from music collections with their own terms, so a product you sell can leave it out with `--no-names`: [LICENSES.md](skills/earmark/scripts/LICENSES.md). The typeface is Recursive, under the [SIL Open Font License](docs/fonts/OFL.txt). The tea ad is drawn and composed in code for this page, the voice in it is Kokoro, an open speech model. Its four mistakes are on purpose.

This is not the Elixir Markdown parser of the same name.
