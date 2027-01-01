# Purposes, settings and fixes

What is right depends on what the file is for. Two seconds of silence are a fault in a reel and normal in an audiobook.

Contents: 1 purposes, 2 a project's own rules, 3 every fix and its id.

## 1. Purposes

`--for podcast`, or `"for": "podcast"` in the settings. Without it earmark guesses and says so in the first line.

| Purpose | For | Loudness | Peak | Silence inside / before / after | Held picture |
|---|---|---|---|---|---|
| `short` | Reel, short, story, ad, up to 3 minutes | -16 to -12 LUFS, aims at -14 | -1 | 0.8 / 0.5 / 1.5 s | 3 s |
| `video` | YouTube, course, film, screen recording | -16 to -12, aims at -14 | -1 | 2 / 2 / 5 s | 10 s |
| `podcast` | Podcast, interview, lecture | -17 to -14, aims at -16 | -1 | 3 / 2 / 5 s | any |
| `audiobook` | A read chapter, ACX rules, up to 120 minutes | -23 to -18 dB RMS, quietest half second -60 or lower | -3 | 4 / 5 / 5 s | any |
| `tv` | European television, EBU R 128 | -23.5 to -22.5, aims at -23 | -1 | 3 / 3 / 5 s | 10 s |
| `tv-us` | American television, ATSC A/85 | -26 to -22, aims at -24 | -2 | 3 / 3 / 5 s | 10 s |
| `song` | A finished track | any | -1 | any / 1 / 6 s | any |
| `take` | A raw voice recording, a line from a voice app | any | -1 | 1.2 / 1 / 2 s | any |
| `loop` | Music that repeats: game, app, waiting line | any | -1 | any / 0.05 / 0.05 s, and the end must run into the start | any |
| `sound` | Sound effect, jingle, notification | any | -1 | any / 0.05 / 1 s | any |
| `study` | Somebody else's file to learn from | nothing is judged, only told | | | |

Other names work too: reel, story, ad, youtube, course, film, screen, interview, lecture, acx, tv-eu, atsc, music, track, voice, vo, sfx, effect, jingle, reference.

The guess: a video up to 3 minutes is `short`, a longer one `video`. Voice alone up to 5 minutes is `take`, longer is `podcast`. Voice over music without a picture is `short` up to 3 minutes, then `podcast`. Music alone is `song`. What is neither is `sound`. The others are never guessed: say them.

A file with one channel plays 3 dB louder on two speakers than a meter shows. So its loudness target is 3 lower: -19 LUFS for a podcast, as loud as -16 in stereo. A `loudness` of your own is taken as it stands.

Cuts against beats are judged for `short` and `video` only. A picture that stands still most of the time counts as slides, a screen or a cover, not as a fault.

Videos over ten minutes, and very large ones, are read by their key frames: about twenty times faster. Black and held pictures between two key frames are still looked for, but cuts are not timed, so nothing is said about cuts and beats. `--every-frame` reads every picture, which takes minutes.

Where the numbers come from: Apple Podcasts asks for -16 LUFS within 1 dB and a peak of -1 at most. Spotify plays at -14. YouTube publishes no number and is measured at about -14. ACX, EBU R 128 and ATSC A/85 are the published rules for audiobooks and television. Silence and held-picture limits are working values, not standards: change them.

## 2. A project's own rules

Put an `earmark.json` in the project. It counts for every file in that folder and below. For one run use `--config FILE`, or the JSON itself: `--config '{"pause": 2}'`. The command line wins over the file, the file over the purpose.

```json
{
  "for": "podcast",
  "loudness": [-18, -15],
  "pause": 4,
  "length": [600, 5400],
  "ignore": ["two_levels"]
}
```

| Setting | Holds |
|---|---|
| `for` | One of the purposes |
| `ignore` | Ids of fixes you never want to hear about |
| `loudness` | LUFS. One number means 2 either side. Two are lowest and highest. Three are lowest, aim, highest |
| `peak` | Highest true peak, dBTP |
| `pause`, `start`, `end` | Longest silence inside, before and after the sound, seconds |
| `still` | Longest held picture, seconds |
| `over` | Voice over music, dB: at least, and at most on a phone |
| `noise` | dB that noise must sit under the voice |
| `line` | dB that one spoken line may stand off from the others |
| `length` | Longest, or shortest and longest, seconds |
| `frame` | `"1080x1920"` |
| `join` | true: the end must run into the start |
| `rms`, `floor` | Lowest and highest dB RMS, and the highest level of the quietest half second |

`null` switches a rule off. A name earmark does not know stops it with a sentence, so a typing mistake cannot pass unseen.

## 3. Every fix and its id

With `--json` every entry of `fix` has `id`, `at` (second, or null), `what`, `do`, and where it helps the numbers to act on. Worst first.

| Id | Says | Also holds |
|---|---|---|
| `no_sound` | No sound track, or a silent one | |
| `cancels` | Left and right cancel out on a mono speaker | |
| `one_side` | Sound only on the left or right | |
| `peak` | True peak over the limit | `limit_db` |
| `cut_off` | Speech runs right into the end of the file | |
| `dead_air` | A silence longer than allowed, without music | `spots` [[from, to], ...] |
| `late_start`, `silent_end` | Nothing to hear at the start, at the end | `cut_s` |
| `length`, `frame` | Not the length or picture size you asked for | |
| `black` | Black picture | `spots` |
| `music_loud` | Music crowds the voice, all the way or under single sentences | `gain_db` for the music, `spots` when it is only some sentences |
| `music_lost` | Music cannot be heard on a phone | `gain_db`, missing when louder would not help |
| `hum`, `noise` | Mains hum from 40 dB under the voice upwards, or noise too close to the voice | `hz` |
| `two_levels` | Two people, or two takes, at two levels | `gain_db` for the quieter one, `spots` [[from, null], ...] |
| `line_level` | Single lines louder or quieter than the rest | `gain_db` or `spots` |
| `bass_moment` | The big moment is bass only, a phone will not play it | |
| `missed_moment` | The picture does not answer the drop or lift | `move_s` for the music |
| `off_beat` | Cuts sit beside the beat by a steady amount | `move_s` |
| `still` | The picture stands still | `spots` |
| `join` | The loop does not join | `cut_to_s` |
| `quiet` | Too quiet to use | |
| `loudness` | Outside the range | `gain_db` |
| `odd_one` | With several files: this one is louder or quieter than the others | `gain_db` |

When words are known, each fix with a place also holds `said`, the words spoken there, or `between`, the words before and after a hole. They come from captions or a transcript: `NAME.srt`, `NAME.vtt`, `NAME.json`, `NAME.words.json` or `captions.srt` next to the file are taken by themselves when their times fit, any other with `--words FILE`. Any JSON with a start, an end and a text for each word or line will do, whichever speech-to-text program wrote it.

After `--repair`, a fix that is still there also holds `why`: the reason it was left. Which fix can be repaired in a finished file: `repair.md`.

`dead_air` and a stop in the music: silence of up to half a bar under a voice, or a whole bar without one, counts as an effect. What lasts longer is a hole.
