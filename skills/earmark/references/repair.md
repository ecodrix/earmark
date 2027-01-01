# Repair: what `--repair` does, and the plan for an editing program

Contents: 1 project or file, 2 what it repairs, 3 what it leaves, 4 the music as a file, 5 the files it writes, 6 the plan as JSON, 7 how good it is.

## 1. Project or file

A finished file is the last resort. Where the project is at hand (a timeline, a script that renders the film, the raw takes), repair it there: nothing is encoded twice, and every track is still on its own. `--plan` says what to do, with seconds and dB. Then render and check with `--since`.

`--repair` is for a file that is all there is. It writes a new one, reads that too, and prints what is gone and what is left.

```bash
python3 "$E" film.mp4 --repair                         # film-repaired.mp4 next to it
python3 "$E" film.mp4 --repair --music song.mp3        # may turn the music under the voice down as well
python3 "$E" takes/ --repair=clean/                    # a whole folder into another one
python3 "$E" film.mp4 --plan --json                    # only the plan
```

A pause, a black picture or a loud line can be meant. When in doubt show the plan first, and leave things out with `--ignore dead_air,black`.

## 2. What it repairs

| Fix | What happens |
|---|---|
| `dead_air`, `late_start`, `silent_end` | The hole is cut out of picture and sound together. A short pause stays: 0.3 s in a reel, 0.9 s in a podcast, 1.4 s in an audiobook. With music on both sides whole beats go, so that it stays in step |
| `black` | Goes with a hole it lies in |
| `loudness`, `peak`, `odd_one` | Gain, then a limiter that looks between the samples. A single knock is pressed as far as it takes. Peaks that come again and again are pressed by 8 dB at most: such a file stays quieter than asked, and the report says by how much |
| `two_levels`, `line_level` | Every line that is more than 3.5 dB off goes to the level of the others |
| `hum` | Learned in the pauses, overtone by overtone, and taken off. No filter, so the voice stays whole |
| `noise` | A steady one goes down by up to 12 dB, 20 for an audiobook's noise floor |
| `one_side`, `cancels` | The good side on both, or the phase of one side turned |
| `join` | The loop is cut to whole bars, or its end melted into its start |
| `off_beat`, `missed_moment` | Without a voice the sound slides to the picture |
| `music_loud`, `music_lost` | With `--music` only, see 4 |

After that the loudness is measured again and set right, for cuts and gains change it.

## 3. What it leaves, and why

Each of these stands in the reading of the new file with "Not repaired" and the reason.

- Speech cut off at the end, a frozen picture, a big moment that is only bass, the wrong shape or length: something would have to be made or decided.
- A black picture while somebody talks: a picture has to go in there.
- Music over the voice, and a line at the wrong level with music under it, without `--music`: the music would go up and down with the voice.
- Music that has to move while somebody talks. Move it in the project.
- The echo of a room. It sounds like noise and dies down with every word, so it would only go with the voice.

## 4. The music as a file

`--music FILE` wants the very piece that plays in the film: same version, same speed. Level, tone, fades and where it starts may differ. earmark lays it under the film to the sample and reads off how loud it is there. Two things follow:

- The level under every sentence is measured and not estimated. `voice.over` holds [[from, to, dB], ...].
- `--repair` takes just enough of the music away under the sentences that drown, down to 15 dB under the voice. The voice and all other seconds stay as they are. When a line is raised or lowered, the music under it stays where it was.

Another song is refused. What is left of the music after that carries small errors, which the voice covers. They are heard when the voice is taken out again, so do not use the result as material for another mix.

## 5. The files it writes

- `NAME-repaired.EXT` next to the old file. `--repair=FILE` or `--repair=FOLDER/` puts it elsewhere. The old file is never touched, and nothing is written over except an earlier copy made from the same file.
- Captions next to the film under its name (`.srt`, `.vtt`), or given with `--words`, are written again with the new times.
- Same kind as before: mp4, mov, mkv, webm, mp3, m4a, wav, flac, ogg, opus, aiff, with cover and tags. Other films become mp4, other sounds m4a.
- Without a cut the picture is copied as it is. With one it is written again at a quality nobody tells apart, which takes up to half as long as the film lasts in 1080p on two small cores. 10 bit colour needs an ffmpeg with libx265.
- With several sound tracks only the one that was checked is kept, and the report says so.
- The seconds where a cut is now are in YOUR EAR: a person should listen there.

## 6. The plan as JSON

`--plan --json`, or `earmark.plan(file, reading)`. All seconds count in the file as it is now, also after a cut before them.

```json
{"plan": {
  "edits": [
    {"do": "cut",   "from": 6.1, "to": 7.8667, "for": ["dead_air", "black"], "say": "Cut 1.8 s, 0:06.1 to 0:07.9: dead air, black picture"},
    {"do": "gain",  "track": "music", "db": -15.1, "from": 3.97, "to": 5.82, "for": ["music_loud"], "needs": "music", "say": "..."},
    {"do": "level", "lufs": -14, "peak_db": -1.5, "for": ["loudness"], "say": "..."}],
  "left": [{"id": "still", "what": "PICTURE STANDS STILL 3.7 s at 0:06.2", "why": "it needs another picture or movement"}]}}
```

| `do` | Means | Numbers |
|---|---|---|
| `cut` | Take this stretch out of all tracks and close up. Cross-fade the sound over 20 ms | `from`, `to` |
| `gain` | This track louder or softer there. Ramps of 0.05 s for a voice, 0.3 s for music | `track` (`voice`, `music`), `db`, `from`, `to` |
| `move` | The music later, or earlier when negative | `by`, seconds |
| `dehum` | Take these tones out | `hz` |
| `denoise` | Steady noise down | `db`, at most |
| `copy_side`, `flip_side` | One side on both, or its phase turned | `side` |
| `melt` | The end of a loop into its start | `s` |
| `level` | The whole mix, last of all | `lufs` or `rms_db`, and `peak_db`. After a repair `short_db` when the peaks did not allow all of it |

`needs` says what the edit takes that a finished file does not have: `music`, the music as a file of its own, or `project`, the tracks. In an editing program both are there, so ignore it. Cuts on frames: with a picture `from` and `to` already sit on them. Carry out cuts from the back to the front, or all at once.

`--repair --json` returns the reading of the old file with `repair`: `file` (null when there was nothing it could do), `done`, `left`, `captions`, and `now`, the whole reading of the new file with its `since`.

## 7. How good it is

Measured where the right answer is known.

- Picture and sound: 17 kinds of film with a flash on every beep, among them a phone's uneven frame rate, 10 bit HDR and a turned one. After two cuts they sit together as before: within 2 thousandths of a second in 16 of them, within 9 in an MPEG-2 file.
- Hum: seven recordings of people with hum 19 to 32 dB under the voice. After it 38 to 55 dB. On four voices to which a hum was added, also one that wanders with the grid: what changed in the voice lies 39 to 51 dB under it. With narrow filters it was 15.
- Noise: 28 voices with a room, a fan or a street behind them. In the pauses it went down by 12 dB. What that did to the voice lies 37 dB under it in the middle case and 23 in the worst, a fan close to the microphone. So listen to the first sentence afterwards: YOUR EAR names it.
- Music: 36 voices over songs with 50 drowned sentences. Found with the song at hand: 45. The other five stood 10 dB and more over the music, which is no fault. Good sentences turned down: none. After it the voice stood 13 dB over the music in the middle case, and its own level had moved by 0.2 dB at most.
- 92 files of all kinds: 59 had faults. 85 faults were repaired, 34 were left with a reason, and 2 new ones were called afterwards, both in made-up mixes: a louder file showed a line the ear had missed before.

Weak spots: a cut in the middle of a held note or of applause can be heard. Two people who talk over each other share one level. Noise that changes from second to second, as traffic close by, is only partly taken down.
