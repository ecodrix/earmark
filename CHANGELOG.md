# Changes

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
