# Reading the report, in depth

Contents: 1 words in the report, 2 when something looks odd, 3 only talking or music, 4 under a voice, 5 Indian music, 6 how good it is, 7 `--json` fields, 8 where the limits come from, 9 for whoever edits the code.

## 1. Words in the report

**STORY**, one line per part, plus one per event.

| Words | Meaning |
|---|---|
| Opens | First part, thinner than what comes later |
| Tension builds | The part climbs into the next one: hiss and brightness rise, or it gets louder |
| STOP | Everything cuts out, 0.1 to 2.2 seconds |
| DROP | The low end lands with full energy after a build, a stop or a bare part. Needs drums. Without drums it is a lift |
| Full sound / Groove / Soft part | Loud with most layers / drums going but not the peak / no drums or low energy |
| Pulls back / Winds down | Layers leave in the middle / at the end |
| Turns bright, turns dark | Minor to major over the same home note, or back |
| One steady bed | Nothing changes from start to end |
| HIT | One sound that stands 4 dB or more over everything in the 4 seconds before it |
| In / Out | Layers that join or leave |
| Same music as 0:15.0 | This part repeats an earlier one |
| Ends clean, rings out, fades out, stops dead | "On the home chord" sounds finished, "not home" feels open |

Energy 0 to 10 mixes loudness, layers and how busy it is, inside this one track. Two songs with energy 8 are not equally loud.

**MUSIC.** "Steady": one grid fits the whole track, cut to `first + k * period`. "Moves between 84 and 96": each part keeps its own tempo, as in music written to scenes, so cut to the beats listed in `--json`. "Can be felt at 140": slow and double-time are both fair. "Same notes as E minor" is no doubt, both keys share every note. "Or Eb major" is doubt: say both.

**DRUMS.** 16 steps per bar (12 in 3/4), averaged over the busiest bars. Steps 1, 5, 9, 13 are the beats. `x` clear, `o` soft or only sometimes.

**PICTURE.** On the beat counts cuts the way people feel it: sound up to 45 ms early or 125 ms late. Chance is what random cuts would score.

**`--full`** adds SCORE (bars, layers K S H B C A for kick, snare, hats, bass, chords, air, energy per bar, chords), SCALE, TONE, NAMES with their confidence (under 0.3 is a whisper), GOOSEBUMPS, PHONE, LOOP, and each big moment against the picture.

## 2. When something looks odd

| You see | Likely | Do |
|---|---|---|
| Tempo half or double of what the user says | Both are countable | Use theirs. Beats still line up |
| `no beat to tap to` on a track with a beat | Loud voice on top | Run it on the music file alone |
| Bars start one beat off | "One" is unclear in the music, `sure_of_one` in the JSON is low | Trust beats, not bar starts |
| Key reads as the relative or a fifth away | The loop has no clear home | Give both names |
| A singer is treated as a speaker, or the reverse | The guess missed | `--song` or `--voice` |
| "No music" although there is some | A bare, sparse drum loop, or a bed with no notes (wind, rain, noise) | Trust the user |
| "Music in places" and a place is missing or too long | The speaker hardly pauses there, and the pauses are where it listens | Take the borders as rough, or run that stretch with `--ss --t` |
| Wrong rules in the first line | The guess at the purpose missed | `--for`, or an `earmark.json` in the project |
| Drums listed on a solo instrument | Hard plucks or hand claps | Say it is unsure |
| Bars look wrong on a loop of one or two bars | Too short to tell where "one" is | Loop it to 15 seconds or more and run that |

## 3. Only talking, or music under it

In the pauses between words, notes leave lines in the spectrum and drums leave sharp hits. A room leaves neither. That decides between music, drums, mains hum, noise and silence, and how far it sits under the voice. Then:

- No music: no tempo, no key, no story is made up. The report is about the voice.
- Music in places, as in a podcast with a tune at both ends: MUSIC lists where it plays, the longest stretch is read as music, and noise and hum are judged only where no music plays.
- Music 28 dB or more under the voice on a phone speaker: "likely lost on a phone". When that is 6 dB worse than on good speakers, the bed is mostly low notes, and turning it up would muddy the voice.
- Hum at 50 or 60 Hz less than 40 dB under the voice, or noise less than 20 dB under it: a fix. Lower than that nobody hears the hum.
- Music that fits on the whole but drowns a sentence or two: a fix, with the seconds. It compares each sentence of 1.5 s or more with the others: how deep the sound falls between syllables, and how loud the bass is.
- A line 6 dB or more louder or quieter than the other lines: a fix. When the lines fall into two clear groups 6 dB or more apart, it is called two levels of voice: two people, two microphones or two takes.
- Speech that is still going when the file stops: a fix. So is sound on one side only, and a long silence at the start or the end.

Files over ten minutes are read ten minutes at a time: the voice all the way, music stretch by stretch with its tempo, key and mood. There is no bar by bar story for them. For that take one stretch with `--ss --t`.

## 4. Under a voice

It reads the music from the gaps, the quiet moments between syllables, the deep lows that speech cannot fake, and other repeats of the same bars. "Voice 17 dB over the music" looks only at the range where speech lives, so it reads about 5 dB higher than the plain level gap. "Music steps back at least 6 dB" means ducking was found. No such line does not prove there is none.

Talking and not singing is decided when two of three hold: the speech detector is very sure, no long held notes, the voice sits 5 dB or more above the rest.

## 5. Indian music

- A clear major or minor key also gives its Carnatic scale name in `--full`, for example "major / Sankarabharanam".
- One melodic line without chords prints "home note C# (Sa), notes of Abhogi (a scale match, not a raga claim)". Pass on that last part. A raga is also phrases, slides and rests, and nothing here reads those.
- Fifteen scales are known: Sankarabharanam, Natabhairavi, Keeravani, Kharaharapriya, Harikambhoji, Hanumatodi, Kalyani, Mayamalavagowla, Vakulabharanam, Gowrimanohari, Mohanam, Suddha Dhanyasi, Abhogi, Hindolam, Hamsadhwani.
- Tala is read only as beats per bar (3, 4, 5 or 7). Tabla and mridangam strokes land in the kick, snare and hat rows by their sound, a loose fit.
- Tested on one real varnam (Abhogi, read right) and one tabla loop. That is thin.

## 6. How good it is

Everything below was measured on files with a known answer. Songs: 47 pop songs with a full band, 45 on piano, 84 made tracks (dance, trap, cinema, pop, lo-fi, waltz, corporate). A bit over a third were used while building it, the scores are from the rest, except lines marked "tuned".

| Songs | Music alone | Voice 10 dB over | 15 dB over | 20 dB over |
|---|---|---|---|---|
| Tempo within 3% | 100% with drums, 92% piano | 100% | 100% | 89% |
| Beats in the right place (0 to 1) | 0.98 to 1.00, piano 0.97 | 0.93 | 0.98 | 0.81 |
| Which beat is "one" (0 to 1) | 0.88 to 0.99, piano 0.77 | 0.87 | 0.86 | 0.74 |
| Chord, moment by moment | 82 to 93% | 85% | 84% | 80% |
| Key in the two names given | 86 to 100% | 94% | 94% | 94% |
| Part changes found | 100% | 60% | 62% | 43% |
| Kick, snare, hats, bass right, bar by bar (tuned) | 96 to 100% | 84 to 93% | 83 to 91% | 77 to 88% |

Drops: 40 of 40, none invented, 10 ms off at worst. Stops: 8 of 8, 4 extra called. Builds: 20 of 24. Endings: 60 of 60.

| Music written to the scenes of a film, mood by mood, 36 films (tuned) | Music alone | Under Telugu, Hindi and Indian English voices |
|---|---|---|
| Tempo within 3% | 100% | 75%, 81% with half and double |
| Beats in the right place | 0.97 | 0.71 |
| Chord, moment by moment | 96% | 73% |
| Home note | 100% | 94% |
| Changes of mood found, and right when called | 82%, 81% | 41%, 40% |
| Major or minor per part | 100% | 92% |

So under a voice, trust the key, the chords and the bright or dark colour. Take the exact second of a mood change as a hint, or run the music file alone.

- Only talking, no music (tuned): 79 of 79 takes read right, real and synthetic voices, with room noise, a fan, hum, a street. Music under a voice noticed: 131 of 137. The misses were sparse drum loops and a bed with no notes. Three English readings, a cat, a whale and a dog it had never seen: all right.
- A beat invented on a bed without one, under a voice: 5 of 40 fresh ones. Pieces under 24 seconds are judged more strictly: invented in 9% at 8 seconds and 1% at 18, and about one real beat in three is missed. Give it the whole file when you can.
- Music in places (half of it tuned): 64 files where music comes and goes around talk. 96% of all seconds right. Borders are 1.7 s off in the middle case, and a gap of 8 seconds in the music is often missed when the speaker never pauses. On 78 takes without music and 222 with music all the way: no false "in places".
- One sentence drowned by music in a mix that is fine elsewhere: 400 made mixes and 84 plain ones. 6 in 10 found among sentences of 1.5 s or more with less than 5 dB between voice and music, none of 4,087 good sentences called. The dB it names is off by 2 in the middle case.
- Two people at two levels: never called up to 3 dB apart, called in 6 of 10 cases at 8 to 10 dB. It needs at least three longer lines of each. Speech cut off at the end: 82 of 89 found, 5 of 89 complete takes called that end very tight.
- Loops cut to whole bars called clean: 50 of 56. Loops that were too long, too short or faded called clean: 10 of 168.
- Voice over the music: about 0 dB off on average, 2 dB spread.
- Printed drum pattern right to the step (tuned): snare 87 of 96, kick 64 of 96. A tom or cinema pattern is mostly missed.
- Long videos by their key frames: nine encodings of four test videos. Black gaps of 0.2 s or more found in 109 of 117 cases, held pictures of 3 s or more in 31 of 36, none invented. Every frame finds them all.
- Picture: exact cuts read 10 of 10 on the beat. The same video 200 ms late read as 200 ms late, and the suggested slide fixed it.

Not tested: loud commercial masters with a known answer. The test songs are cleaner than those.

## 7. `--json` fields

One line. Times are seconds from the start of the file, or of the `--ss` window.

| Key | Holds |
|---|---|
| `fix` | List of `id`, `at` (second or null), `what`, `do` and numbers to act on, worst first. See `purposes.md` |
| `your_ear` | Up to 4 `[second, question]` |
| `need` | The rules used: `for`, `guessed`, `settings` (the file they came from), and every limit |
| `music` | false when nothing but talk, noise or silence was found. `note` says why there is nothing to read |
| `plays` | [[from, to]] when music comes and goes. `part`: the stretch that was read as music. `unread`: true when it is too short, or the file too long, for a full reading |
| `stretches` | Files over ten minutes: `t0`, `t1`, `bpm`, `steady`, `key`, `feels`, `energy`, `names`, `big`, `over` per stretch of music |
| `sound` | `lufs`, `lra`, `true_peak_db`, `target`, `channels`, `silences`, `rms_db`, `floor_db` (the quietest half second), `curve` (dB RMS, one value per second) |
| `edges`, `cut_off`, `one_side`, `cancels`, `stereo` | First and last second with sound, speech running into the end, and how left and right go together |
| `voice` | `share`, `phrases`, `longest_pause`, `levels` [[second, dB]], `pauses` [[second, length, dB against the voice]], `under` (`kind` music, drums, hum, noise or silence, `under_db`, `under_db_phone`), `room` (the same where no music plays), `voice_minus_music_db`, `music_steps_back_db`, `weakest`, `crowded` [[from, to, dB]] when the music drowns single sentences, `over` [[from, to, dB]] for every sentence when the music was given as a file. Null without a voice |
| `effect`, `seam` | A sound without notes or beat: `hits_at` (null for a steady one), `rings_s`, `centre_hz`. Whether the end runs into the start: `how`, `bars`, `whole_s` |
| `pulse` | `bpm`, `steady`, `moves` [low, high], `beats` when not steady, `meter`, `first` beat, `period`, first `one`, `sure_of_one`, `also`. Null without a beat |
| `key`, `chords` | `name`, `or`, `same_notes`, `clear`, `scale`, `modal`. `loop_bars` (null when none), `loop`, `runs` [[time, chord]] |
| `sections` | `t0`, `t1`, `bars`, `role`, `same_as`, `energy`, `major` (1, -1, 0), `layers`, `heard` (share of it not hidden by speech) |
| `moments` | `t`, `kind` (drop, lift, fall, build, stop, hit), `size` 0 to 1, `why`, `len` |
| `bars` | `t`, `chords`, `energy`, `on` and `lane` per layer |
| `picture` | `changes`, `hard`, `at`, `black`, `still` (from one second up), `still_share`, `frame`, `fps`, `moments`, `on_beat`, `feels_on_beat`, `by_chance`, `slide_music_s`. `key_frame_every_s` when only key frames were read: then `changes` is a lowest number and nothing is said about beats |
| `groove`, `feel`, `names`, `tone`, `skin`, `phone`, `ending`, `image` | As printed |

## 8. Where the limits come from

- Sound against picture, 45 ms early or 125 ms late: what viewers start to notice, ITU-R BT.1359.
- Goosebump spots: sudden loudness, entries and jumps between 920 and 4400 Hz go with chills (Nagel and others, 2008). A place to listen, not a promise.
- Energy guess fair, mood guess weak: sound explained 58% of arousal and 28% of valence in Yang and others, 2008.
- Voice over music: WCAG 1.4.7 asks for 20 dB. Reels usually sit at 12 to 20.
- Phone speakers fall off by about 12 dB per octave under roughly 500 Hz.

## 9. For whoever edits the code

- `earmark.py` holds the start-up, the review, the single measurements and the one pass over the picture. `listen.py` is the ear. `view.py` turns a reading into the editor page (`view.html`, which holds its own font) and the close-ups. `repair.py` plans a repair and writes the repaired file: it never decides what is wrong, it acts on the fixes. `needs.py` holds every rule about right and wrong, and nothing else does: measuring never depends on the purpose, so another purpose costs no new measurement. A change in what is measured needs a new `VERSION`, or old readings are served from disk. `voice.npz` and `names.npz` are two small models, see `LICENSES.md`.
- Apps read `--json`, `check`, `ab`, `captions` and `beats`. Names, keys and fix ids may be added, none may go.
- It must run with `python -I`, Python 3.8 and numpy 1.24, on Linux, Mac and Windows, with ffmpeg 4.1 and with ffmpeg alone, without ffprobe. The parts are loaded by path.
- A matrix product whose rows overlap in memory, as from a sliding window, runs 20 times slower than a copy of it. `np.ascontiguousarray` first.
- A file is decoded once for the picture. Anything new wanted from the picture belongs in that pass. The loop filter is skipped only for pictures that no other picture is built from. Skipping it everywhere saves another tenth, and makes a held picture flicker at every key frame.
- A running median goes through `nth()`, a sorting network: the same answer as `np.median` over a sliding window, ten times faster. Keep the pieces small enough for the cache.
- In `per_bar`, `shape` lanes drive parts and drops, `lanes` say what is playing. Feeding the clean drum lanes into the drop rule lost 2 of 20 drops and invented 5.
- `sway` decides between one grid and a beat that moves. An earlier rule compared how hard the beats hit: it helped music written to scenes and broke one steady song in four under a voice. Test both kinds.
- In `repair.py` sound and picture are cut by counting: frames for the picture, samples for the sound, both from the same list. Filters that work by time stamps drift by a frame in films with uneven frame rates. Hum is subtracted, not filtered: two narrow filters per overtone left the voice 15 dB over its own damage, subtraction 39 and more.
- After any change run `selftest` and the tests of the repository, then a song you know, a video, and a voice take without music.
