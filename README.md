# Clean the Play

Turn a live MIDI performance into readable sheet music by checking it against the melody you meant to play.

I'm a musician, and none of the transcription tools I tried would work for me, so I built this.

![One play transcribed: the melody on top, each take of the performance underneath](examples/greensleeves/images/stack.png)

## The problem

Play an improvised piece on a MIDI keyboard and the performance is full of things a transcriber can't tell apart from the music:
wrong notes, restarts, hesitations, drifting tempo, a left hand that's different every time. Tools that work from the MIDI alone
have to guess which notes count and where the beats are, and they guess badly.

Clean the Play doesn't guess. You give it a **benchmark**, the clean melody of the song as a score, and the performance is aligned
to it. Every melody note gets a place in a known bar, and everything you played around it, wrong notes and all, is written down
against that frame instead of being cleaned up or lost.

## What you get

- **A stacked score per play.** The benchmark on top, then one staff per take underneath, bar for bar. A bar a take didn't play is a
  rest. Restarts and pauses split a play into separate takes.
- **A deduplicated score per play.** The notes the takes agree on are written once (*Common*); everything else is kept apart
  (*Unique*).
- **A combined score per song** from its five most recent plays: the benchmark, a *Piano* part and the *Unique* staves, plus a spreadsheet tally.
  The Piano part is where the *Common* (50% of takes or more) and *Rare* (20 to 49%) notes end up, on one grand staff that plays as
  the Muse Sounds Grand Piano. (`--no-piano` gives the older layout with Common and Rare on their own staves; it is git tag `v1`.)
- **Audio** of the combined score with Muse Sounds instruments (optional, needs MuseScore 4).
- **A report** of how each bar was read, including the wrong notes it found.

[The Greensleeves example](examples/greensleeves/README.md) runs the whole thing on synthetic takes and shows every output.

## Quick start

You need Python 3.11 or later. MuseScore 4 is only needed to read `.mscz` benchmarks, to write the combined scores, and for the audio export.

```bash
git clone https://github.com/walkingthelight/clean-the-play.git
cd clean-the-play
pip install -e .
```

For the spreadsheet tally (`ctp-full-takes --tally`), install the extra package it needs with `pip install -e ".[tally]"`.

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
(`<song>_play.mid`, `<song>_play2.mid`, ...) in the to-be-processed folder, then run the same commands. The benchmark has to be
**unrolled**. Repeats, endings and D.C./D.S./Coda jumps are refused, so write them out first.

Only the plays, once filed in `_plays`, and the benchmarks have to be kept. Everything after them is made again, never kept in old versions:

```bash
clean-the-play --regenerate --list   # show what would be redone; writes nothing
clean-the-play --regenerate     # transcribe every filed play again (or name songs)
ctp-full-takes --all
ctp-full-mp3
```

## How a performance is read

- Each benchmark note is found in the performance as a chord whose top note matches it, and the chord goes at the note's exact
  beat. Bass and inner notes struck just before it join the chord.
- Three or more very high notes in a row (MIDI 96 and up) are a **take marker**, "starting over." They're never written. Silence
  of more than four seconds also starts a new take.
- A bar is *skipped* and labeled when too few of its melody notes were found, its timing is too far from a steady tempo, or the
  extra notes can't be placed. The report says why.
- A take that comes back to bars it already played goes on a shared `Scrap` staff; a stretch shorter than six bars is only logged.
- Takes are only ever compared with the benchmark, not each other, until you build the deduplicated and combined scores.

## The scripts

The pipeline runs left to right; each stage reads what the one before it wrote.

| Stage | Command | Module | What it does |
|---|---|---|---|
| Transcribe | `clean-the-play` | `run` | Folder-driven runner (`--pending`, `--regenerate`, `--batch`, `--matches`, `--suggest`); the normal entry point |
| | | `transcribe`, `align_lib`, `notes_lib`, `markers` | One take against one benchmark: reading the MIDI, aligning it to the melody, finding takes |
| | | `extend_notes` | Lengthens chords that were rounded down to the benchmark note they sit under |
| | | `ledger`, `report` | The processing log and the per-run Markdown report |
| | | `mxl_io`, `music_core` | Shared by every stage: reading and writing `.mxl` files, and the pitch tables, note values and MusicXML note builders |
| | | `bench_convert` | Converts `.mscz` benchmarks to `.mxl` with MuseScore 4 (cached) |
| Deduplicate | `ctp-dedupe` | `dedupe_takes` | Within one play: Common (agreed notes) and Unique staves, octaves folded to the benchmark |
| Combine | `ctp-full-takes` | `full_takes` | The five most recent plays of a song (`--plays N` for another number; a play filed twice counts once) into one `.mscz` score (standard style, beams reset; export an `.mxl` from it if you need one): benchmark, Piano (Common 50% of takes or more and Rare 20 to 49%, one grand staff), Unique; the benchmark is marked *mf* and the Piano *mp*, so the melody is heard over it; `--tally` writes an Excel row per song |
| | | `bench_notation` | Makes Common, Rare and Unique hold notes as long as the melody and write them with its splits and ties; keeps every staff inside C2-C6 (moving it by octaves if needed) and picks treble or bass clefs per bar to avoid ledger lines, never 8vb/8va |
| Audio | `ctp-full-mp3` | `full_to_mp3`, `musescore` | MP3 of each combined score, played by Muse Sounds: the melody (on an alto, tenor, baritone or soprano sax, [by its range](#audio-quartet-presets)) over the Piano part, or (older `--no-piano` scores only) the three lines on a chosen instrument quartet ([presets](#audio-quartet-presets)) |
| Utilities | `ctp-sax-benchmarks` | `sax_benchmarks` | Turns each benchmark file's melody into an alto, tenor, baritone or soprano sax, by range, and marks it *mf* at the start (`--list` only shows the choices) |
| | `ctp-unroll` | `unroll_benchmark` | Writes a rolled benchmark out in playing order, to check it by eye |
| | `ctp-add-chords` | `add_chords` | Copies the chord symbols of a fuller MuseScore file (same name, in `--fuller DIR`) into a copy of the benchmark, in the right key; only where the melodies clearly line up, and lists everything it does not place. A benchmark's own chords stay and nothing is added where it has one. `--pairs` names the score for each benchmark. Reports only, unless `--apply` |

Each module's docstring lists its options; run any of them as `python3 -m clean_the_play.<module>`.

## Audio quartet presets

`ctp-full-mp3` plays the combined score with Muse Sounds instruments and leaves the Unique staves out. By default the Piano part is the Muse Sounds grand piano and the melody plays on alto sax if every note is in its range, otherwise tenor sax, otherwise baritone sax, otherwise (a melody too high for those) soprano sax (if none fits, the one with the fewest notes out of range, which is reported). `ctp-sax-benchmarks` writes the same choice into the benchmark files, at concert pitch. Ranges are compared at sounding pitch and the melody is never transposed. `--benchmark alto` (any key from the instrument table) overrides the choice. A quartet needs three separate lines, so
`--quartet NAME` only works on a score made with `ctp-full-takes --no-piano` (benchmark, Common, Rare); it gives those three lines
instruments from a preset quartet. It needs MuseScore 4 with
the Muse Sounds packs.

```bash
python3 -m clean_the_play.full_to_mp3 --quartet list          # print the presets
python3 -m clean_the_play.full_to_mp3 SONG --quartet satb-sax # one song, one preset
python3 -m clean_the_play.full_to_mp3 --quartet auto          # each song's own family, from quartet_assignment.csv
```

A preset is a list of slots from highest to lowest, taken from SATB, SSAA and TTBB instrument cheat sheets:

| Preset | Slots, high to low |
|---|---|
| `satb-sax` | soprano, alto, tenor, baritone sax |
| `satb-strings` | violin, viola, cello, double bass |
| `satb-orchestral` | violin, English horn, euphonium, bassoon |
| `ssaa-woodwind` | flute, oboe, English horn, bassoon |
| `ssaa-strings` | violin, violin 2, violas, cello |
| `ssaa-sax-brass` | soprano, alto, tenor sax, euphonium |
| `ttbb-brass` | euphonium, euphonium, trumpet, trumpet, bass trombone |
| `ttbb-chamber` | viola, violas, bassoon, cello |
| `ttbb-sax` | alto, tenor, tenor, baritone sax |

In `ttbb-brass` the euphoniums come first, and the trumpets only take a line the euphonium can't reach.

**Family shortcuts.** `sax` is `satb-sax`, falling back to `ssaa-sax-brass` (a euphonium for the baritone) if notes are out of range.
`winds` is `ssaa-woodwind`, `strings` is `satb-strings`, and `brass` is `ttbb-brass`. When a shortcut has more than one candidate, the
first preset that fits every note wins, or the one with the fewest out-of-range notes if none does.

**How instruments are picked.** Each instrument has a range table in concert pitch. The lines choose in order, benchmark first, then
Common, then Rare, and each takes the highest unused slot that can play all of its notes. Only Rare may drop an octave to fit. A line
that fits nowhere takes the free slot with the fewest notes out of range, and the printout says so. A quartet has more slots than
lines, so some go unused.

**Auto mode.** `--quartet auto` reads `quartet_assignment.csv` (columns `song`, `family`, `quartet`, `notes_out_of_range`,
`total_notes`, `reason`) and skips songs with no family listed. Output is `<song> full <quartet>.mp3`, or `<song> full.mp3` in the default
and auto modes. A full render is slow, so run it under `caffeinate` for a long batch. Every song asked for is rendered again, replacing its MP3.

## Configuration

Nothing is tied to one machine. Each setting comes from an environment variable, then
`~/.config/clean-the-play/config.toml`, then a default.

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
