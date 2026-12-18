# Melody-anchored transcription: greensleeves_benchmark

Benchmark: *greensleeves_benchmark.mxl* (11 bars, including a 0.5-beat pickup, 6/8, C major/minor key signature, melody only; chord symbols ignored).

## How each file was read

- The live MIDI is compared only against this benchmark. Takes are never compared with each other.
- Notes at MIDI 96 and above are take markers: they are never notated, and three or more close together start a new take. So does any silence of more than 4 seconds.
- The output is a stack: the benchmark once, then one single-treble-staff part per take (`Take N`), every part bar for bar under the benchmark, so bar N of each take is the benchmark's bar N. A bar a take did not play is a full-bar rest. The benchmark must be unrolled (no repeats, endings or jumps); one that is not is refused.
- A take that comes back to bars it already played (a restart with no marker) puts that stretch on a shared `Scrap` staff, labelled with the take it came from. A stretch of fewer than 6 bars is only logged, never notated.
- Each melody note is located in the live take as a chord whose top note matches it. That chord is placed at the melody note's exact beat; bass and inner notes struck within 0.25 s before it (or quietly after it) join the chord.
- A take may start late, jump ahead or stop early; the bars it did not play stay empty.
- A bar is **skipped** (blank, labelled with the reason) when: fewer than 60% of its melody notes were found with the right pitch; its melody-anchored chords sit more than 1 felt beat from steady local tempo; or extra notes cannot be placed without colliding with melody-anchored chords. The next bar restarts alignment from scratch.
- Wrong notes, missing melody notes and extra chords are kept/flagged, not corrected. Chords are capped at 4 notes. Note lengths are rounded to eighths (min. eighth), cut off at the next chord.

## greensleeves 261217

11 bars out on 1 staff/staves, **11 notated, 0 skipped** (0% skipped: excellent). Notes matched by pitch class, octave as played.

### Take 1 (11 bars, 11 notated)

| Score | Result | Melody notes found | Notes |
|---|---|---|---|
| 0 | notated | 1/1 |  |
| 1 | notated | 3/4 | G played where score has E |
| 2 | notated | 3/4 | A played where score has G |
| 3 | notated | 4/4 |  |
| 4 | notated | 3/3 |  |
| 5 | notated | 3/3 |  |
| 6 | notated | 3/3 |  |
| 7 | notated | 4/4 |  |
| 8 | notated | 4/4 |  |
| 9 | notated | 4/4 |  |
| 10 | notated | 1/1 |  |


## greensleeves 261217_2

18 bars out on 2 staff/staves, **18 notated, 0 skipped** (0% skipped: excellent). Notes matched by pitch class, octave as played.

### Take 1 (7 bars, 7 notated)

| Score | Result | Melody notes found | Notes |
|---|---|---|---|
| 0 | notated | 1/1 |  |
| 1 | notated | 4/4 |  |
| 2 | notated | 4/4 |  |
| 3 | notated | 4/4 |  |
| 4 | notated | 3/3 |  |
| 5 | notated | 3/3 |  |
| 6 | notated | 3/3 |  |

### Take 2 (11 bars, 11 notated)

| Score | Result | Melody notes found | Notes |
|---|---|---|---|
| 0 | notated | 1/1 |  |
| 1 | notated | 4/4 |  |
| 2 | notated | 4/4 |  |
| 3 | notated | 4/4 |  |
| 4 | notated | 3/3 |  |
| 5 | notated | 3/3 |  |
| 6 | notated | 3/3 |  |
| 7 | notated | 4/4 |  |
| 8 | notated | 4/4 |  |
| 9 | notated | 4/4 | extra chord kept at beat 3.0 (moved from 3.5) |
| 10 | notated | 1/1 | timing: A@1 late 1.0b |


Stray notes handled: 11.56s: take marker (3 high notes); new take

## greensleeves 261217_3

6 bars out on 1 staff/staves, **6 notated, 0 skipped** (0% skipped: excellent). Notes matched by pitch class, octave as played.

### Take 2 (6 bars, 6 notated)

| Score | Result | Melody notes found | Notes |
|---|---|---|---|
| 5 | notated | 3/3 |  |
| 6 | notated | 3/3 |  |
| 7 | notated | 4/4 |  |
| 8 | notated | 4/4 |  |
| 9 | notated | 4/4 |  |
| 10 | notated | 1/1 |  |


Stray notes handled: 13.81s: 6.0 s of silence; new take / 4.06s: chord had 5 notes; dropped E3 / take 1: 5 bar(s) at score m.0-4, fewer than 6; not notated

