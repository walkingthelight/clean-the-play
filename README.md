# Clean the Play

Turn a live MIDI performance into readable sheet music by checking it against the melody you meant to play.

I'm a musician, and none of the transcription tools I tried would work for me, so I built this.

![One play transcribed: the melody on top, each take of the performance underneath](examples/greensleeves/images/stack.png)

## The problem

When you play an improvised piece on a MIDI keyboard, the performance is full of things a transcriber can't tell apart from the
music: wrong notes, restarts, hesitations, drifting tempo, and a left hand that is different every time. Tools that transcribe from
the MIDI alone have to guess which notes count and where the beats are, and they guess badly.

Clean the Play doesn't guess from the performance alone. You give it a **benchmark**: the clean melody of the song as a score. The
performance is aligned to that melody, so every melody note has a place in a known bar, and what you played around it, wrong notes
and all, is written down against that frame instead of being cleaned up or lost.

## What you get

- **A stacked score per play.** The benchmark once, then one staff per take, bar for bar underneath. A bar a take didn't play is a
  rest. Restarts and pauses split a play into separate takes.
- **A deduplicated score per play.** The notes the takes agree on are written once (*Common*); everything else is kept apart
  (*Unique*).
- **A combined score per song** from every play you made of it: *Common*, *Rare* and *Unique* staves, with the Rare staff written out
  as a real part, plus a spreadsheet tally per song.
- **Audio** of the combined score with Muse Sounds instruments (optional, needs MuseScore 4).
- **A report** of how each bar was read, including the wrong notes it found.

[The Greensleeves example](examples/greensleeves/README.md) runs the whole thing on synthetic takes and shows every output.

## Quick start

You need Python 3.11 or later. MuseScore 4 is only needed to read `.mscz` benchmarks and for the audio export.

```bash
git clone https://github.com/walkingthelight/clean-the-play.git
cd clean-the-play
pip install -e .
```

Try the example in a scratch folder:

```bash
export CTP_PROJECT_DIR="$PWD/example-project"
mkdir -p "$CTP_PROJECT_DIR/working files/_benchmarks" "$CTP_PROJECT_DIR/working files/_to_be_processed"
cp examples/greensleeves/inputs/greensleeves_benchmark.mxl "$CTP_PROJECT_DIR/working files/_benchmarks/"
cp examples/greensleeves/inputs/*.mid "$CTP_PROJECT_DIR/working files/_to_be_processed/"

clean-the-play --pending --list     # see what it will do
clean-the-play --pending            # transcribe the plays
ctp-full-takes greensleeves         # combine them into one score
```

For your own songs, put the benchmark (`<song>_benchmark.mscz` or `.mxl`) in the benchmarks folder and the MIDI takes
(`<song>_play.mid`, `<song>_play2.mid`, ...) in the to-be-processed folder, and run the same commands. The benchmark must be
**unrolled**: repeats, endings and D.C./D.S./Coda jumps are refused, so write them out first.

## How a performance is read

- Each benchmark note is looked for in the performance as a chord whose top note matches it, and that chord is placed at the note's
  exact beat. Bass and inner notes struck just before it join the chord.
- A run of three or more very high notes (MIDI 96 and up) is a **take marker**: "starting over". It is never written. Silence of
  more than four seconds also starts a new take.
- A bar is *skipped* and labeled when too few of its melody notes were found, when its timing is too far from a steady tempo, or
  when the extra notes can't be placed. The report says why for each bar.
- A take that comes back to bars it already played goes on a shared `Scrap` staff; a stretch shorter than six bars is only logged.
- The takes are compared with the benchmark and never with each other, except later, when you build the deduplicated and combined
  scores.

## The scripts

The pipeline runs left to right; each stage reads what the one before it wrote.

| Stage | Command | Module | What it does |
|---|---|---|---|
| Transcribe | `clean-the-play` | `run` | Folder-driven runner (`--pending`, `--batch`, `--matches`, `--suggest`); the normal entry point |
| | | `transcribe`, `align_lib`, `notes_lib`, `markers` | One take against one benchmark: reading the MIDI, aligning it to the melody, finding takes |
| | | `extend_notes` | Lengthens chords that were rounded down to the benchmark note they sit under |
| | | `ledger`, `report` | The processing log and the per-run Markdown report |
| | | `bench_convert` | Converts `.mscz` benchmarks to `.mxl` with MuseScore 4 (cached) |
| Deduplicate | `ctp-dedupe` | `dedupe_takes` | Within one play: Common (agreed notes) and Unique staves, octaves folded to the benchmark |
| Combine | `ctp-full-takes` | `full_takes` | Every play of a song into one score: Common (50% of takes or more), Rare (20 to 49%), Unique; `--tally` writes an Excel row per song |
| | | `bench_notation` | Makes Common, Rare and Unique hold notes as long as the melody and write them with its splits and ties; fits an 8vb or 8va clef to staves that would need many ledger lines |
| Audio | `ctp-full-mp3` | `full_to_mp3`, `musescore` | MP3 of each combined score, played by Muse Sounds: the melody as a saxophone, or the three lines on a chosen instrument quartet (`--quartet list`) |
| Utilities | `ctp-unroll` | `unroll_benchmark` | Writes a rolled benchmark out in playing order, to check it by eye |

Each module's docstring lists its options; run any of them as `python3 -m clean_the_play.<module>`.

## Configuration

Nothing is tied to one machine. Each setting is read from an environment variable, then from
`~/.config/clean-the-play/config.toml`, then from a default.

| Setting | Environment variable | Config key | Default |
|---|---|---|---|
| Project folder (run log, matches) | `CTP_PROJECT_DIR` | `project_dir` | `~/clean-the-play` |
| Data folder (benchmarks, takes, scores) | `CTP_DATA_DIR` | `data_dir` | `<project folder>/working files` |
| Audio folder | `CTP_AUDIO_DIR` | `audio_dir` | `<data folder>/_full_audio` |
| MuseScore 4 program | `CTP_MUSESCORE` | `musescore` | found automatically |

Your data never lives in this repository. See [`paths.py`](src/clean_the_play/paths.py) for the folder layout.

## Tests

```bash
python3 -m unittest discover -s tests
```

## License

MIT. See [LICENSE](LICENSE). The change history is in [CHANGELOG.md](CHANGELOG.md).
