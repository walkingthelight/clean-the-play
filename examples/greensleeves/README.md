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
ctp-full-takes greensleeves          # combine every play into one score (needs MuseScore 4)
```

(The `CTP_PROJECT_DIR` line keeps the example out of your own data folders. Without it the run uses `~/clean-the-play`.)
Transcript and dedup names carry the date the play files were created; `greensleeves 261222.mxl` dates from December 22, 2026. The
scores and the report from that run are in [`outputs/`](outputs/), and every score opens in MuseScore.

## What comes out

### 1. One stacked score per play: `greensleeves 261222_2.mxl`

![The stack for play 2](images/stack.png)

The benchmark sits on top, and every take gets its own staff under it, bar for bar. Play 2 shows up as **two takes**: the breakdown
(bars 0 to 6) and the full pass after the marker. The marker notes themselves are never written. The report
([`outputs/greensleeves_benchmark_transcription_report.md`](outputs/greensleeves_benchmark_transcription_report.md))
says how each bar was read. Play 1's bar 2, for instance, has `A played where score has G`, and play 3's first five bars were left
out because a stretch shorter than six bars is only logged.

### 2. A deduplicated score per play: `greensleeves 261222 dedup.mxl`

![The dedup of play 1](images/dedup.png)

Within one play, the notes enough takes agree on are written once on the **Common** staff, and everything else goes to
**Unique**. Where the benchmark has a melody note, the top agreed note has to match it, so a wrong note the takes agree on is moved
to Unique instead of trusted.

### 3. One score per song: `greensleeves full.mscz`

![The melody, a piano part, and an empty Unique staff](images/full.png)

`ctp-full-takes` pools the takes of the song's five most recent plays. Notes at least half the takes play are **Common**, notes 20 to
49 percent of them play are **Rare**, and the rest are **Unique**. Common and Rare share one **Piano** part: the higher half of each
chord goes on the treble staff, and the lower half goes on the bass staff, an octave down. A note on its own is doubled. The melody is
marked *mf* and the piano *mp*. With only four takes in this example, every note reaches 20 percent, so the Unique staff is empty.

`ctp-full-mp3` turns a full score into audio: the melody on a saxophone over the piano part. It needs MuseScore 4 with the Muse
Sounds packs, so it isn't part of this walk-through.

## Make your own takes

```bash
python3 examples/greensleeves/make_example.py some-folder
```

writes a fresh `inputs/`-style folder. Edit the `BARS` table at the top of the script to change the tune, or the `play(...)` calls at
the bottom to change what each take does wrong.
