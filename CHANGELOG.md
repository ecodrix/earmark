# Changes

## 3.4

Now it makes things too: the mix, the cuts, the captions.

- `earmark mix VOICE MUSIC`: the finished sound from a voice and its music, by one rule. The voice stands 17 dB over the music, the music dips where it swells under a sentence, comes up in a pause and leaves by a fade, then loudness and peaks for the purpose. Also for a film: the picture is copied as it is. Effects with `--sfx FILE@SECOND`. `--plan` gives the gain of the music as a line of seconds and dB, for a program that mixes on its own tracks.
- `earmark shots VOICE MUSIC`: where the cuts go in a film that is not made yet. A shot for every sentence, on the beat when one lies in the pause before it, on the drop, none longer than a viewer stays with.
- `earmark words VOICE --script FILE`: with `--heard TRANSCRIPT` the words that are missing, added or other, each with its second. The letters do not count, so Telugu or Hindi typed in English letters is compared with its own script. With `--write FILE.srt` captions from the script alone, in any language, with no speech-to-text.
- `earmark captions VOICE FILE.srt`: every fault has an id now, as in a review: early or late as a whole, nobody speaking, too fast, on top of each other, missing. `--repair` writes the lines again, on the voice. The old keys are as they were.
- `earmark mcp`: a tool server for Codex, Gemini CLI, Cursor, Claude Code and others that speak the Model Context Protocol, with and without the handshake.
- A GitHub Action: `uses: ecodrix/earmark@v3.4`. The faults stand in the summary of the run.
- From Python: `earmark.mix()`, `earmark.shots()`, `earmark.words()`.

## 3.3

Now it repairs what it finds.

- `--repair`: writes a repaired copy next to the file and checks it. Holes are cut out of picture and sound together, loudness and peaks are set, quiet lines raised, hum and steady noise taken out, a sound on one side put on both. Captions next to the film move along. The old file is never touched, and nothing is written over.
- What it cannot repair it says, each with the reason: a cut-off word, a frozen picture, the echo of a room.
- `--plan`: the same edits with seconds and dB, and nothing written. For an agent or an editing program that repairs on its own tracks, also as JSON.
- `--music FILE`: give it the music of the film as a file of its own. Then the level under every sentence is measured and not estimated, and `--repair` can turn the music down under the sentences that drown, without touching the voice.
- A folder with `--repair`: every file that needs it, also the one that is quieter than the others.
- With `--view` the page shows the file before and after.
- Hum counts as a fault up to 40 dB under the voice. Lower than that nobody hears it.
- From Python: `earmark.repair()` and `earmark.plan()`.
- Fixed: a bare `.aac` file was read with a length that ffmpeg only guesses.
- Fixed: `earmark.view()` and `earmark.close()` could not be reached from the installed package, only from the script.

## 3.2

Now you can see what it hears.

- `--view`: the reading as a page that looks and works like video editing software. Player, pictures, voice and music on tracks, a flag on every fault, and a click plays it. One file to send, nothing to install. What is meant to be so can be marked, and the rest copied as a list for your agent.
- `--since OLDER_FILE`: what a repair did. Which faults are gone, which are left, which are new. With `--view` both versions are on one page, and every sentence slides to its new place.
- Words: with captions or a transcript next to the file, every fault names the sentence. `--words FILE` takes them from elsewhere.
- `--close`: one picture with the frames and waves around every fault, for agents that read pictures.
- For apps: lines that are too quiet come with all their places now, up to 400 instead of 60.
- Fixed: a hole of two seconds in voice and music passed as a "stop" in the music. Under a voice a stop may now last half a bar, without one a whole bar.
- Fixed: when two chords came equally often in a loop, chance named one of them. Now a file reads the same every time.

## 3.1

Open source under the MIT licence, and a good deal faster.

- New: music that fits on the whole but drowns a sentence or two. It names the seconds and how far to go down. None of 4,087 good sentences was called in the tests.
- Videos over ten minutes are read by their key frames. An 11-minute 1080p video went from 90 s to 14 s on two small cores, an hour takes 66 s. Black and held pictures between two key frames are still found. `--every-frame` reads every picture as before.
- Short videos take a quarter less time: 4.1 s instead of 5.3 s for a 36-second reel in 1080p.
- A folder is read several files at once, one per core.
- Ten minutes of voice over music need half the memory, and a third less time.
- `--fixes` prints only what to repair, for a second look after an edit.
- Audiobooks: at most 120 minutes a file and 5 seconds of room tone at each end, as ACX asks now.
- Fixed: files with one channel were read 3 dB too quiet in RMS, so the check of a mono audiobook chapter was off by that much.
- Files with one channel get a loudness target 3 lower, -19 LUFS for a podcast. That plays as loud as -16 in stereo.

## 3.0

The first version as a project of its own.

- Knows what a file is for: 11 purposes with their own limits, guessed from the file or given with `--for`. A project's rules go into `earmark.json`.
- Music in places: a podcast with a tune at both ends, or a bed that stops, is read as that. Before, such a file was called "no music" or got a tempo it does not have.
- Files over ten minutes are read to the end.
- New findings: sound on one side only, speech cut off at the end, late start, silent end, two people at two levels, length and picture size, loops that do not join, noise floor for audiobooks.
- Sound effects: when they hit, so that the hit falls on the cut.
- A whole folder at once, with the file that stands out.
- For apps: `bundle`, an id and numbers on every fix, `--strict`, a Python package, safe with two calls at once.
- Works with ffmpeg alone, without ffprobe, from version 4.1 to 9. `setup` fetches ffmpeg as well.
- Fixed: a video without a single cut could not be read with ffmpeg 7 and newer.
- Two to three times faster on songs and long talk, half the memory.
- The voice model and the instrument names are two files now. The second can be left out.
