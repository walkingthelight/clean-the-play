# clean-the-play

Melody-anchored transcription of a live MIDI performance into MusicXML. A played take is aligned against a clean melody
score (the "benchmark"), so wrong notes, restarts and timing drift in the performance are resolved against what was meant.

## Pieces

| Script | What it does |
|---|---|
| `run.py` | Folder-driven runner (`--pending`, `--batch`, `--matches`, `--suggest`); the normal entry point |
| `transcribe.py` | Transcribe one MIDI take against one benchmark into MusicXML |
| `align_lib.py`, `notes_lib.py` | Alignment against the benchmark; MIDI reading |
| `markers.py` | Take markers: three or more very high notes (MIDI 96+) close together mean "starting over" |
| `extend_notes.py` | Lengthen chords that were rounded down to the benchmark note they sit under |
| `ledger.py`, `report.py` | Processing log; per-run Markdown report |
| `dedupe_takes.py` | Collapse a stacked file's takes into a Common staff (agreed notes that match the benchmark) and Unique staff/staves (everything else; notes one vote short of agreed are marked "opt."). Octaves are folded: every note is written at or just below the benchmark pitch; `--all` redoes every transcript |
| `full_takes.py` | Combine the takes of every play of a song into `<song> full.mxl` (Common 50%+, Rare 20-49%, Unique below; same-pitch notes within a sixteenth count as one; the Rare staff's rests are filled from Common where that fits whole, so Rare reads as Common plus its deviations; `--no-rare-fill` to skip; Common and Rare then hold notes as long as the benchmark's and use its note splits and ties, `bench_notation.py`, `--no-bench-notation` to skip); `--all` for every song, `--tally` for an Excel row per song |
| `full_to_mp3.py` | MP3 of each `<song> full.mxl` without the Unique staves, played by Muse Sounds: default = benchmark as a sax (tenor, alto or soprano by range) with Common and Rare on piano, to the iCloud `_full plays` folder; `--quartet NAME` = the three lines on three instruments of an SATB / SSAA / TTBB cheat-sheet quartet, highest capable free instrument first (`--quartet list`) |
| `unroll_benchmark.py` | Write a rolled `.mxl` benchmark out in playing order as `<stem> v2.mxl` (for checking by eye; Clean the Play refuses rolled benchmarks) |
| `best_transcripts.py` | Move the best transcription of each song into `_best` (**needs adapting to the stacked layout**) |
| `bench_convert.py` | Convert `.mscz` benchmarks to `.mxl` with MuseScore 4 (cached); run.py calls it |
| `mxl_to_mp3.py` | Export MusicXML to MP3 with MuseScore 4 (Muse Sounds Grand Piano) (**needs adapting to the stacked layout**) |

`run.py` documents its modes in its docstring; start with `python3 run.py --pending --list`.

## Output layout (stack)

One `.mxl` per play: the benchmark once, then one single-treble-staff part per take (`Take N`), all bar for bar under the benchmark.
A take that comes back to bars it already played (a restart with no marker) puts that stretch on a shared `Scrap N` part. A stretch of
fewer than 6 bars is only logged. Three high notes (MIDI 96+) or more than 4 s of silence start a new take. **Benchmarks must be unrolled**:
repeats, endings and D.C./D.S./Coda jumps are refused; unroll by hand in MuseScore.

Every run also writes `<name> dedup.mxl` (Common + Unique staves, see `dedupe_takes.py`) to `_dedupe_takes`.

`full_takes.py` is run on demand (not part of a run): one `<song> full.mxl` per song, from all its plays, in `_full_takes`. `full_to_mp3.py` (also on demand; `--force` redoes existing MP3s) turns them into audio.

## Setup

- `pip install -r requirements.txt` (needs `mido`); MuseScore 4 for `.mscz` benchmarks (`bench_convert.py`) and `mxl_to_mp3.py`; benchmarks given as `.mxl` need no MuseScore
- Data folders: edit `paths.py` or set `CTP_WORKING_FOLDER`. Data is never stored in this repo.

## Tests

```
python3 -m unittest discover tests -v
```

Split out of the Personal Archaeology scripts repo with its history preserved.
