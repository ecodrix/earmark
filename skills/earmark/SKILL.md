---
name: "earmark"
description: "Ears and eyes for any audio or video file: says what to repair and at which second. Use it whenever a sound or video file is made, changed, compared or handed over, and whenever somebody wants one heard, listened to, watched, checked, reviewed or synced: reel, video, podcast, audiobook, voice take, song, loop, sound effect. Measures loudness (LUFS), peaks, dead air, music against voice, hum, noise, black and frozen pictures, cuts against beats, tells the music as a story (beat, drop, tempo, key, chords, mood), and marks the few seconds a person should hear. Adapts to the purpose of the file. Also for building these checks into an app. Local ffmpeg and numpy, nothing uploaded."
license: MIT
---

# earmark

You cannot hear or watch. This measures what can be measured and marks the seconds a person has to hear. Run it before you write "I cannot check the sound".

## Run it

```bash
E="<this skill's folder>/scripts/earmark.py"
python3 "$E" FILE                  # a song, a voice take, a video, an episode, a sound effect
python3 "$E" FILE --for podcast    # with the rules for that purpose
python3 "$E" FOLDER                # one line per file, and which one stands out
python3 "$E" NEW --since OLD       # after a repair: what is gone, what is left, what is new
```

A few seconds and about 20 lines to read, for an hour of video a minute or two. The same file again is free. Once per machine: `python3 "$E" selftest`. If it says that numpy or ffmpeg is missing: `python3 "$E" setup` fetches a private copy.

## Say what the file is for

What is a fault in a reel is normal in an audiobook. When you know the purpose, pass it: `short`, `video`, `podcast`, `audiobook`, `tv`, `tv-us`, `song`, `take` (a raw voice recording), `loop`, `sound` (an effect), `study` (somebody else's file to learn from, nothing to repair). Without it earmark guesses, and the first line says what it took.

Rules that differ from these belong in an `earmark.json` in the project, for example `{"for": "podcast", "pause": 4, "ignore": ["two_levels"]}`. When the user says a finding is fine with them, offer to put it there. All purposes, settings and fixes: `references/purposes.md`.

| For | Add |
|---|---|
| See the faults: frames and waves around each of them in one picture | `--close`, then Read the picture it names |
| Let the user see and hear them | `--view`, then send the page it names. See below |
| Captions or a transcript with times that lie elsewhere | `--words FILE` (SRT, VTT, JSON) |
| Only what is wrong, nothing else | `--fixes` |
| Bar by bar table, phone and loop test, exact offsets | `--full` |
| One stretch, times then count from 0:40 | `--ss 40 --t 10` |
| The music's big moment on second 12.4 of the video (give it the music file) | `--land 12.4` |
| A composed track against its brief | `--want bpm=92,key=Am,hit=12.4,end=30` |
| It took a singer for a speaker, or the reverse | `--song` or `--voice` |
| Cuts against the beat in a video over ten minutes, which is otherwise read by its key frames | `--every-frame`, slow |
| A script or an app reading it | `--json`, and `--strict` for exit code 3 when there is something to repair |

## Read it

| Line | Holds | Trust |
|---|---|---|
| FIX | What is wrong, worst first, and what to do. Start here. With captions or a transcript next to the file, also the words said there | Measured |
| SOUND, VOICE | Loudness, peak. How much talk, longest pause, how far the voice sits over the music, what is behind it | Measured |
| STORY | The music as a listener would retell it: opens, tension builds, STOP, DROP, pulls back, turns bright or dark, how it ends. Energy 0 to 10 inside this track | High for music alone. Under a voice, part borders are approximate |
| MUSIC, DRUMS | Where it plays, tempo, bars, key, chord loop. 16 steps per bar, `x` clear, `o` soft | High for music alone. Kick row is the roughest. Where it plays between talk: to about 2 s |
| EFFECT | When a sound effect hits, how long it rings, how high it is | Measured |
| PICTURE | Cuts on the beat against chance, big moments the picture answers | Measured |
| GUESS | Mood and instruments | A hint. Say "guess" when you pass it on |
| YOUR EAR | At most 4 places to listen | Pass on as they are |
| MAP | One picture of the whole file on a time axis. Open it once, only when a line needs explaining | |

Music on its own gives the cleanest reading. A finished mix works too: it finds the voice and reads the music around and under it.

## Show it

`--view` writes one page that looks and works like video editing software: player, pictures, voice and music on tracks, a flag on every fault. A click plays it. The page holds everything it needs, so it can be sent as it is. With `--since OLD` it holds both versions, and a switch between them.

- Send it whenever there are two or more faults, or when the user wants to see, hear or decide for themselves. After a repair, send the one with both versions.
- On the page they can mark a fault as "On purpose" and copy the rest as a list for you. Take that list as the order, and leave the marked ones alone.
- `--view=FOLDER/` makes a page with the film and pictures as files of their own, for a website.

## Tell the user

- Fixes first, in plain words and in their language, each with its second. Then the story in one or two lines.
- Never "sounds good", "natural voice", "the music fits" or "I heard". Write "the reading shows a drop at 0:22.5".
- Give the YOUR EAR seconds, not "please listen to it all". Close with what was not judged.

```
episode-12.mp3, checked as a podcast: 2 fixes.
1. Guest is 7 dB quieter than you, from 3:12 on. Raise that voice.
2. 5 seconds of silence at 14:21.
Music at the start and the end only, calm, 92 bpm, A minor.
Listen: 0:12 (is every word clear over the music?)
Not judged: pronunciation, how natural the voices are.
```

## Turn it into an edit

- Reveal on the DROP or the strongest lift, other cuts on bar starts. Sound may lead the picture by 45 ms or trail it by 125 ms before people notice.
- "Move the music 0.20 s later": one slide, not ten moved cuts. Then run it again with `--since`.
- A black picture or a hole next to a title may be planned. Look at it with `--close` before you ask.
- Put an effect so that its hit, not its start, falls on the cut: EFFECT gives the seconds.
- Voice 15 to 20 dB over the music is comfortable. Under 10 crowds it, 28 on a phone is no music at all.
- Reference track to brief: tempo, key, order of parts with bars, where the drop falls, drum pattern, voice level. Copy the shape, never the tune.

## Single measurements, one line of JSON each

| Job | Run |
|---|---|
| Two takes of one voice: what did the change do | `ab PLAIN.wav SHAPED.wav` |
| Captions against the voice alone | `captions VOICE.wav SUBS.srt` |
| A beat grid for a script | `beats MUSIC.mp3 [VIDEO.mp4]` |
| The numbers of one file without judgement | `check FILE` |

Keys, limits and what to do without the script: `references/measure.md`. Odd results, Indian scales, test scores, every field: `references/music.md`. To build it into an app, `python3 "$E" bundle DIR`, then `references/apps.md`.

## What it cannot do

- Words and pronunciation: run speech-to-text on the voice and compare it with the script.
- Say whether it is good, natural or right for the story. Name a song, a raga or a sound effect. Write out a melody.
- Know intent. Black, silence or a held frame may be planned: ask before calling it a bug.

An audio model in the cloud can give an opinion on tone, but that uploads the sound: only when the user says yes for that file, and never with other people's private recordings.

Never Read or cat a media file, never paste ffmpeg logs. Results sit in `~/.cache/earmark`, safe to delete.
