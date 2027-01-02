# earmark inside an app

For whoever builds it into a product: a video editor, a podcast tool, a render pipeline, a test. Everything runs on the machine the app runs on. No server, no key, no upload.

Contents: 1 put it in, 2 call it, 3 what comes back, 4 act on it, 5 show it, 6 ship it, 7 as tools for an agent, 8 in a build. The repair and its plan: `repair.md`. Mixing, cuts, words and captions: `make.md`.

## 1. Put it in

```bash
python3 earmark.py bundle path/to/app/vendor     # makes vendor/earmark, 3 MB, and tests the copy
python3 earmark.py bundle path/to/app/vendor --no-names    # 0.8 MB, without instrument names
```

The copy needs nothing else from here. It wants Python 3.8 or newer, numpy, and ffmpeg. ffprobe is used when present and not missed when absent. `python3 vendor/earmark/earmark.py setup` fetches numpy and ffmpeg into a private folder on a machine that has neither.

| To tell it | Set |
|---|---|
| Which ffmpeg | `EARMARK_FFMPEG`, or put the program next to `earmark.py`. Also found: PATH, the `imageio-ffmpeg` package |
| Which Python has numpy, if the one you start does not | `EARMARK_PYTHON` |
| Where results are kept | `EARMARK_DIR`. Default `~/.cache/earmark`, or the temp folder when that cannot be written |

## 2. Call it

```ts
// Node, Next.js, Electron
import { execFile } from "node:child_process";
import { promisify } from "node:util";

const run = promisify(execFile);

export async function review(file: string, settings: object = { for: "short" }) {
  const { stdout } = await run(
    "python3",
    ["-I", "vendor/earmark/earmark.py", file, "--json", "--config", JSON.stringify(settings)],
    { maxBuffer: 64 * 1024 * 1024 },
  );
  return JSON.parse(stdout);
}
```

```python
# Python: put the folder that holds earmark/ on the path, or pip install the repository
import earmark
r = earmark.review("episode.mp3", {"for": "podcast"})
print([f["id"] for f in r["fix"]])
print(earmark.report(r))          # the same as the command prints
earmark.view("episode.mp3", r, "review.html")                      # the page of section 5
r = earmark.review("new.mp3", {"for": "podcast"}, since="episode.mp3")    # r["since"]: what a repair did
todo = earmark.plan("episode.mp3", r)                              # edits for your own tracks: repair.md
done = earmark.repair("episode.mp3", r)                            # or a repaired copy: done["file"], done["now"]
```

- Exit code 0: it was read. 1: it could not be, with one sentence on stderr. With `--strict`, 3: read, and something is to be repaired. That stops a build.
- Several files or a folder with `--json`: one line of JSON per file, each with its `path`.
- The same file again is answered from disk in a tenth of a second. Other rules for the same file too: only the judgement runs again. `--fresh` measures anew. Results nobody asked about for 30 days are removed.
- Two calls at once are safe. For a long list give all files to one call: it reads several side by side, one per core.
- Time on two small cores: a 36-second reel in 1080p 4 s, a voice line under 1 s, an 85-second song 2.5 s and 260 MB of memory, a 42-minute podcast 26 s and 720 MB, an hour of 1080p video 66 s and 1.1 GB. To check, repair and check again takes about three times as long, and 900 MB for that podcast. With a cut in a film add up to half the length of the film in 1080p, for the picture is written anew.

## 3. What comes back

The fields for a screen. The rest is in `references/music.md`.

| Key | Holds |
|---|---|
| `fix` | What to repair, worst first: `id`, `at`, `what`, `do`, and numbers to act on. Ids: `references/purposes.md`. With words known: `said` at that place, or `between` [before, after] around a hole |
| `since` | With `--since`: `repaired`, `left` and `new`, each a list of `id`, `n` (places) and `what` |
| `plan`, `repair` | With `--plan`: `edits` and `left`. With `--repair`: `file`, `done`, `left`, `captions` and `now`, the reading of the new file. See `repair.md` |
| `your_ear` | Up to four `[second, question]`. Show them as buttons that jump there |
| `need` | The rules that were used: `for`, `guessed`, and every limit |
| `sound` | `lufs`, `true_peak_db`, `lra`, `silences`, `rms_db`, `floor_db`, `curve` (one dB value per second, to draw) |
| `voice` | `share`, `phrases` [[from, to]], `levels` [[second, dB]], `pauses` [[second, length, dB against the voice]]. With `--music`: `over` [[from, to, dB over the music]] |
| `music`, `plays` | Is there any, and where when not all the way |
| `pulse`, `sections`, `moments` | Beat grid, parts and drops, for a timeline |
| `picture` | `at` (every cut), `still`, `black`, `frame`, `fps` |
| `image` | Path of one picture of the whole file, a PNG 1400 pixels wide |
| `view`, `close` | With `--view` and `--close`: the path of the page and of the close-ups |

Keys are added from version to version and never renamed. Ignore what you do not know.

## 4. Act on it

`what` and `do` are English sentences for people. For another language go by `id` and the numbers. For a button that repairs, take the edits of `--plan`: they are worked out for every place, with frames and ramps (`repair.md`). What each id asks for:

| Id | A button could |
|---|---|
| `loudness`, `quiet`, `odd_one` | Gain of `gain_db` on the whole mix, then the limiter at the peak limit |
| `music_loud`, `music_lost` | Gain of `gain_db` on the music track, only inside `spots` when there are any |
| `line_level`, `two_levels` | Gain of `gain_db` on those lines |
| `dead_air`, `black`, `still` | Mark `spots` on the timeline |
| `late_start`, `silent_end` | Trim `cut_s` |
| `off_beat`, `missed_moment` | Slide the music by `move_s`, later when positive |
| `join` | Cut the loop to `cut_to_s` |
| `hum`, `noise`, `one_side`, `cancels` | Only in the plan: `dehum`, `denoise`, `copy_side`, `flip_side` |

Ask before a repair that changes the content. Black, silence and a held picture can be meant.

## 5. Show it

`--view=FILE.html`, or `earmark.view(file, reading, to)`, writes the editor page: player, tracks, flags, the list. One file, no network, works from disk and in an `<iframe>` or a webview. `--view=FOLDER/` keeps the film and the pictures as files beside it, which a server can deliver in parts.

- The film inside is a small copy, at most 1280 pixels. Over 15 minutes, or when the copy passes 40 MB, the page points at the file on disk instead: then it only works on that machine.
- Voice and music are told apart for the eye, not separated. Under speech the music's wave is an estimate from the gaps between words. Do not offer it for listening.
- The page is dark, fits a phone, and its text is English. To draw your own timeline, use the JSON of section 3: everything on the page comes from there, except the two waves.

## 6. Ship it

- Keep `LICENSES.md` in the folder. earmark is MIT, so you may sell what you build with it. The voice model is MIT too. `names.npz`, the one that guesses instruments, is ISC and learned from music collections with terms of their own: for a product you sell, `--no-names` leaves it out. What you lose: instrument names, a steadier mood guess, and about one drumless song in seven gets drums listed.
- ffmpeg has its own licence, LGPL or GPL depending on the build. earmark only starts it as a program.
- After an update run `earmark.py selftest` once.
- People's recordings stay on the machine, but results are kept: clear `EARMARK_DIR` when a user deletes a project.

## 7. As tools for an agent

`earmark mcp` is a tool server on stdin and stdout for programs that speak the Model Context Protocol. It answers both ways of opening, with the handshake (up to 2025-11-25) and without (2026-07-28). It opens no port and sends nothing anywhere.

```bash
claude mcp add earmark -- earmark mcp                 # Claude Code
codex mcp add earmark -- earmark mcp                  # Codex
gemini mcp add earmark earmark mcp                    # Gemini CLI
```

```json
{ "mcpServers": { "earmark": { "command": "earmark", "args": ["mcp"] } } }
```

The second form is for Cursor (`.cursor/mcp.json`), Claude Desktop, Gemini CLI (`settings.json`) and most others. It wants `earmark` on the PATH, as `pipx` puts it there. Without that: `"command": "python3", "args": ["/full/path/to/earmark.py", "mcp"]`.

| Tool | Does | Writes a file |
|---|---|---|
| `listen` | The review as text, and the faults as data | no |
| `plan_repair` | The edits of a repair, nothing written | no |
| `repair` | A repaired copy, and its review | new one |
| `mix` | A voice with its music, or only the plan | new one |
| `shots` | Where the cuts go | no |
| `check_script` | A script against a transcript | no |
| `write_captions` | Captions or word times from a script | new one |
| `check_captions` | Captions against the voice, written again when asked | new one |
| `view` | The page of section 5 | new one |

A tool works on any path the program that starts it may read. What it cannot do comes back as a sentence, and the server goes on.

## 8. In a build

```yaml
- uses: ecodrix/earmark@v3.4
  with:
    files: public/audio marketing/reel.mp4
    for: video            # left out: the earmark.json of the folder, or a guess
```

The job fails when something is to be repaired, and the faults stand in the summary of the run. `fail: false` only reports. The step has an output, `faults`, `true` or `false`. In any other build: `earmark FILES --fixes --strict`, exit code 3.
