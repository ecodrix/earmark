# Making: a mix, the cuts, the words, the captions

Everything before this looks at a finished file. These commands help to make one. They read with the same ears: the voice is where a review hears it, the beat is where a review finds it. Nothing is uploaded, and no file is ever written over.

Contents: 1 mix, 2 shots, 3 words, 4 captions, 5 from Python, 6 how good it is.

## 1. Mix a voice with its music

```bash
python3 "$E" mix VOICE.wav MUSIC.mp3 --for short       # writes VOICE-mixed.wav and reviews it
python3 "$E" mix FILM.mp4 MUSIC.mp3 --loop             # the film with its new sound, the picture copied as it is
python3 "$E" mix VOICE.wav MUSIC.mp3 --plan            # nothing written: the gain of the music as seconds and dB
```

One rule, for every voice and every song:

- The voice stands **17 dB** over the music while somebody speaks. `--under 20` for more.
- Where the music swells under a sentence, it dips for that sentence alone.
- In a pause of 1.8 s and more it comes up by 8 dB, and is down again before the next word. `--up 0` leaves it down.
- It leaves by a fade after the last word. Without a picture the piece ends a little after the voice: 1.5 s in a short, 5 s in a podcast.
- Then loudness and peaks for the purpose, as in a repair.

| To | Add |
|---|---|
| Play a short piece of music again from the top | `--loop`. It comes round on the bar when the music has a beat, else the end melts into the start |
| Start at second 20 of the music, or let it come in at second 5 | `--music-from 20`, `--music-at 5` |
| An effect at 12.4 s, one more 6 dB softer than it is | `--sfx whoosh.wav@12.4 --sfx ding.wav@15@-6`. Without a level it is set just under the voice |
| Another place or kind of file | `--to OUT.mp3`, `--to FOLDER/` |

The voice must come alone. When there is music in it already, `mix` says so: for that file there is `--repair --music FILE`. It does not clean the voice: repair the take first, when a review of it has faults.

**For a program that mixes on its own tracks**, `--plan --json` gives `curve`, the gain of the music as `[second, dB]` points to draw lines between, `over`, how far every sentence then stands over the music, and `done`, every decision with its seconds.

## 2. Plan the cuts

```bash
python3 "$E" shots VOICE.wav MUSIC.mp3 --words SCRIPT.srt --fps 30
```

For a film that is not made yet. A new shot begins where a sentence begins: on the beat when one lies in the pause before it, else three frames before the first word. The drop and the lifts of the music get a cut. A shot longer than 3.5 s (6 s in a longer video, `--shot` changes it) is split, on a bar or a beat when there is one. With words known, every shot says what is spoken in it, which is what a picture has to show.

`--json` gives each shot `from`, `to`, `s`, `why`, `on_beat`, `says` and, with `--fps`, `frames`. With music alone, or with a finished sound, give that one file.

## 3. Check the words

earmark knows no language and has no speech-to-text inside. Make a transcript with word times with any program, then:

```bash
python3 "$E" words VOICE.wav --script SCRIPT.txt --heard TRANSCRIPT.json
```

It names the words that are missing, added or other, each with its second. The transcript can be JSON from any program that gives a start, an end and a text, or captions, or plain text, which has no times.

Spelling, capitals and the letters a word is written in do not count: a script in Telugu or Hindi typed in English letters is compared with the same words in their own script. Numbers written in digits are left out and counted. A word the program heard wrong looks like a word said wrong: listen to that second before anybody records again.

| Id | Means |
|---|---|
| `word_missing` | In the script, not heard |
| `word_added` | Heard, not in the script |
| `word_other` | Something else was heard there |

## 4. Captions

**From a script, in any language, with no speech-to-text:**

```bash
python3 "$E" words VOICE.wav --script SCRIPT.txt --write CAPTIONS.srt    # .vtt too. .json: a start and an end for every word
```

The words are shared out over the time somebody speaks, by their syllables, and pinned to the pauses where the script has a full stop or a comma. It needs a voice that says what the script says: when the two do not fit, it says so. A speech-to-text program with word times is more exact inside a long sentence.

**Against the voice:**

```bash
python3 "$E" captions VOICE.wav CAPTIONS.srt --repair
```

| Id | Means |
|---|---|
| `captions_off` | All lines are early or late by the same time. `by_s` says what to add |
| `caption_silent` | A line with nobody speaking |
| `speech_bare` | Something is said, half a second or more, and no line shows |
| `caption_fast` | Over 30 letters a second |
| `caption_overlap` | Two lines at once |
| `caption_late_end` | Lines after the end of the file |

`--repair` writes the same lines again as `CAPTIONS-retimed.srt`: moved by what they are off, each on its sentence, shown long enough to read where there is room, none on top of the next. It never changes a word. `now` in the answer names what is left. Give it the voice without music. A film does when it has no music.

## 5. From Python

```python
import earmark
q = earmark.mix("voice.wav", "song.mp3", settings={"for": "short"})         # q["file"], q["now"]
q = earmark.mix("voice.wav", "song.mp3", write=False)                       # q["curve"]
cuts = earmark.shots("voice.wav", "song.mp3", fps=30)["shots"]
said = earmark.words("voice.wav", "script.txt", heard="transcript.json")["fix"]
earmark.words("voice.wav", "script.txt", write="captions.srt")
```

## 6. How good it is

Measured on voices and songs whose answer is known.

- **Mix.** 45 mixes of 14 voices with 45 songs, each read again with the song laid under it. Of 259 sentences three in four stood within 2 dB of what was asked, and none more than 3.1 dB closer to the music. Where the music is quiet by itself, the voice stands further over it. Loudness was within 0.2 dB of its target and no peak over -1.6 dBTP. A 38-minute podcast with a looped song takes two minutes.
- **Words on a voice.** 543 words of nine English recordings against a forced alignment that knows the language: half within 0.07 s, nine in ten within 0.2 s. Lines: half within 0.03 s, nine in ten within 0.16 s. Those were clean voices that pause between sentences. Somebody who talks without a break gives worse times.
- **Captions.** 135 caption files moved by 0.3 to 2.5 s: the shift was found in all of them, to 0.06 s. Of 27 that were right none was called wrong.
- **Words against a transcript.** Tried on short scripts in English, Hindi, Telugu and both typed in English letters. Short words that sound alike, and names, are where it errs.
- **Shots.** That a cut sits on a beat can be measured. Whether it is a good cut cannot.
