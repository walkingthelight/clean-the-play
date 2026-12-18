# Worked example: Greensleeves

A small end-to-end run on synthetic data. [`make_example.py`](make_example.py) generates everything here, so no one's recording is
involved and the files come out the same every run.

The tune is *Greensleeves*, traditional and in the public domain. The benchmark is a short, simplified version of the melody in 6/8
(a pickup and ten bars), written for this example and released under the repository's MIT license.

## The inputs (`inputs/`)

| File | What it is |
|---|---|
| `greensleeves_benchmark.mxl` | The melody as a clean, unrolled MusicXML score. This is the "what was meant". |
| `greensleeves_play.mid` | Play 1: one pass through, with a little timing wobble and **one wrong note** (an A where the melody has a G in bar 2). |
| `greensleeves_play2.mid` | Play 2: breaks down after bar 6, plays the **three-high-note "starting over" marker**, then plays the tune again from the top. |
| `greensleeves_play3.mid` | Play 3: stops after bar 4 for six seconds (**a pause starts a new take**) and plays on; also has a **stray extra note**. |

Every take also plays a bass note and a chord tone under the melody, a little differently each time, the way improvised piano
varies from play to play.

## Run it

```bash
export CTP_PROJECT_DIR="$PWD/example-project"
mkdir -p "$CTP_PROJECT_DIR/working files/_benchmarks" "$CTP_PROJECT_DIR/working files/_to_be_processed"
cp examples/greensleeves/inputs/greensleeves_benchmark.mxl "$CTP_PROJECT_DIR/working files/_benchmarks/"
cp examples/greensleeves/inputs/*.mid "$CTP_PROJECT_DIR/working files/_to_be_processed/"

clean-the-play --pending --list      # what it is about to do
clean-the-play --pending             # transcribe all three plays
ctp-full-takes greensleeves          # combine every play into one score
```

(The `CTP_PROJECT_DIR` line keeps the example out of your own data folders. Without it the run uses `~/clean-the-play`.)
Output files carry the date of the run; `greensleeves 261217.mxl` was made on 17 December 2026. Everything the run produced is in
[`outputs/`](outputs/), and any of it opens in MuseScore.

## What comes out

### 1. One stacked score per play: `greensleeves 261217_2.mxl`

![The stack for play 2](images/stack.png)

The benchmark sits on top, and every take gets its own staff under it, bar for bar. Play 2 shows up as **two takes**: the breakdown
(bars 0 to 6) and the full pass after the marker. The marker notes themselves are never written. The report
([`outputs/greensleeves_benchmark_transcription_report_2026-12-17.md`](outputs/greensleeves_benchmark_transcription_report_2026-12-17.md))
says how each bar was read. Play 1's bar 2, for instance, has `A played where score has G`, and play 3's first five bars were left
out because a stretch shorter than six bars is only logged.

### 2. A deduplicated score per play: `greensleeves 261217 dedup.mxl`

![The dedup of play 1](images/dedup.png)

Within one play, the notes enough takes agree on are written once on the **Common** staff, and everything else goes to
**Unique**. Where the benchmark has a melody note, the top agreed note has to match it, so a wrong note the takes agree on is moved
to Unique instead of trusted.

### 3. One score per song from every play: `greensleeves full.mxl`

![All three plays combined](images/full.png)

`ctp-full-takes` pools every take of every play. Notes at least half the takes play are **Common**, notes 20 to 49 percent of them
play are **Rare**, and the rest are **Unique**. The Rare staff is filled out with Common so it reads like a real instrument part that
deviates from Common here and there, and both hold their notes as long as the melody does.

Not shown here: `ctp-full-mp3` turns a full score into audio, with the melody and the Common and Rare lines on different
instruments. It needs MuseScore 4 with the Muse Sounds packs, so it's not part of this walk-through.

## Make your own takes

```bash
python3 examples/greensleeves/make_example.py some-folder
```

writes a fresh `inputs/`-style folder. Edit the `BARS` table at the top of the script to change the tune, or the `play(...)` calls at
the bottom to change what each take does wrong.
