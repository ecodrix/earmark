# The single measurements, and what to do without the script

`check`, `ab`, `captions` and `beats` print one line of JSON each, for scripts. Names and keys stay as they are from version to version. `flags` and `hear_at` already apply the limits below, so start there. For your own review of a file, the plain `earmark.py FILE` says more in fewer words and knows what the file is for.

```bash
python3 "$E" check FILE                      # any audio or video file
python3 "$E" check FILE --ss 40 --t 10       # 10 s window from 0:40, times count from the window start
python3 "$E" ab PLAIN.wav SHAPED.wav         # two takes of the same audio
python3 "$E" captions VOICE.wav SUBS.srt     # caption cues against speech (SRT or VTT)
python3 "$E" beats MUSIC.mp3 [VIDEO.mp4]     # the track's beat grid, and the video's picture changes
```

## `check`

| Key | Means | Act when |
|---|---|---|
| `lufs`, `true_peak_db` | Loudness of the whole file, highest peak | Final mix more than 2 LU from -14, or peak above -1 dBTP. Ignore the target on a single stem |
| `silences` | Gaps under -40 dB | A gap of 0.8 s or more in the middle |
| `energy_db` | Level curve, one value per `energy_step_s` | A 12 dB jump between neighbours, unless the voice simply ends there |
| `bpm`, `pulse` | Tempo estimate and how steady the beat is (0 to 1) | `bpm: null` means no steady beat, so sync is not checked. This tempo can read half or double, the review has the better one |
| `beat` | One grid for the whole track: `period` seconds between beats, the `first` beat, and `strength` (on-beat energy over the average) | `strength` under 2.0 is a bed with no beat to cut to, and `bpm` is then null. Measured: click tracks 6.9 and 8.7, a kick under a loud pad 3.5, a held chord 1.2 |
| `cuts` | Hard cuts (seconds) | |
| `black` | Black pictures of 0.2 s or more. One word of white text on a dark design is enough not to be black | Nobody intended it |
| `freeze` | Stretches of a second or more in which nothing on screen changes. A talking mouth, a new word or a blinking cursor counts as change | 3 s or more, on footage |
| `soft_cuts` | Dissolves and slide changes: scene score 0.08 to 0.30, one per run of changing frames, at its peak | Use them as picture changes for an explainer, which has no hard cuts. A slow pan can score the same as a planned transition |
| `sync.cuts_on_beat` | Cuts within 50 ms of a beat | Compare against `by_chance`. 4/9 with chance 20% is weak, not good |
| `sync.median_cut_minus_beat_ms` | Shared offset of all cuts from the beat | Same sign on most cuts: slide the music, do not move each cut |
| `sync.cuts_on_half_beat` | Cuts on the "and" between beats | Often on purpose. Report it, do not call it wrong |
| `pitch` | Median pitch and range | Only on a voice-only track. On music it is noise |

Another loudness target for `check`: `EARMARK_LUFS=-16`. Another limit for a held picture: `EARMARK_HOLD_S=5`. Another place for results: `EARMARK_DIR`. The old `SENSES_*` names still work. A review takes its limits from the purpose and from `earmark.json`, see `purposes.md`.

## `ab` (plain against shaped)

`b_minus_a` is what the shaping changed:

- `pitch_semitones`: under 2 is subtle, above 4 usually sounds unnatural.
- `bright_pct`, `bands_db`: tone. The five bands are under 300 Hz, 300 to 1k, 1k to 3k, 3k to 6k, above 6k. A rise in the last two is brighter and sharper, a rise in the first is boomier.
- `dur_pct`, `timing_match`: more than 1.5% longer or shorter, or a match under 0.85, means captions and lip timing made for the plain take will drift.
- `lufs`: if the takes differ by more than 1.5 LU, say so. The louder one always seems better, so level them before the user compares.

It answers "did the shape do what was asked, and did it break anything". Not "is it nice".

## `captions`

Compares cue times with the stretches of sound in a voice-only track.

- `cues_over_silence`: cues shown while nothing is heard.
- `speech_without_caption`: `[seconds, length]` of sound with no cue.
- `cue_lag_median_ms`: the shared offset of cues from the starts of sound. Null with fewer than three to compare.
- `noise_floor_db` is the loudest sample of the file's quietest moments. `silence_under_db` sits 6 dB above that, never under -40 or over -30.
- `speech_segments` of 1 on a long file means it never goes quiet: do not judge its captions.

## `beats`

Returns `bpm` (null without a steady beat), `period`, `first`, `strength`, the track's `duration`, and with a video its `cuts` and `soft_cuts`. To put a picture change at second `c` on a beat, start the music `(first - c) mod period` seconds into the track.

## The image of `check`

- Video: 12 frames with time stamps, waveform, spectrogram, on one time axis. Each column covers `image_col_s` seconds.
- Audio only: spectrogram. Speech shows as stacked bright bars, a hum as a flat line, clipping as full-height streaks, a dropout as a dark column.
- `ab`: plain on top, shaped below.

Open it only when a flag needs explaining.

## Without the script

Script missing: say so in one line and use these meanwhile. Do not rewrite the script from memory. Always filter the output, raw ffmpeg logs are thousands of lines.

```bash
# loudness, peak, silences
ffmpeg -hide_banner -nostats -i IN -vn -af ebur128=peak=true,silencedetect=noise=-40dB:d=0.35 -f null - 2>&1 \
  | grep -E "silence_(start|end)|^ +(I|LRA|Peak):" | tail -20
# hard cuts
ffmpeg -hide_banner -nostats -i IN -an -vf "scale=320:-2,select='gt(scene,0.30)+eq(n,0)',showinfo" -f null - 2>&1 \
  | grep -o "pts_time:[0-9.]*"
# 12 frames in one image (FPS = 12 / duration), and a spectrogram
ffmpeg -y -v error -i IN -vf "fps=FPS,scale=128:-2,tile=12x1" -frames:v 1 frames.jpg
ffmpeg -y -v error -i IN -lavfi "aformat=channel_layouts=mono,showspectrumpic=s=1280x360:legend=1" spec.jpg
```
