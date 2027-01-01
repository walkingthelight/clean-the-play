# Changelog
Code-only. Newest first. Carried over from the Personal Archaeology scripts repo CHANGELOG (Clean the Play entries only).


## 2027-01-01

### Added
- MuseScore also works from inside a sandbox that lets no program be started: the conversions and MP3 exports are asked of the sandbox's runner, under made-up file names. Outside such a sandbox nothing changes. There, one score MuseScore cannot read still skips only that score, but the runner may mark the whole run as failed.

## 2026-12-31

### Fixed
- Quick repeats of a note came out as one note when takes were combined: two strikes of a pitch by one take, a sixteenth apart, were counted as a single strike. Each is now a note of its own in full scores, and in the Piano part the first ends where the second starts. A take's accidental double strike now counts too. A warning says when the Piano part has more than four voices and some are left out.
- Quick repeats that cross octaves were still lost: a take's second strike of a note an octave up or down, a sixteenth later, was written as an octave doubling on the first. It now keeps its own place. A loosely played octave that lands a sixteenth apart is written as two notes.\n- Full scores: a sax melody's backup sound was piano, heard where Muse Sounds are not installed. It is now the same sax.
- The trumpet's lowest note was its written F#3 used as a sounding pitch. A B flat trumpet sounds a step lower, so the range is now E3 to Bb5 sounding, and a line that touches F3 or E3 stays on a trumpet.

### Added
- Full takes: a song can require a minimum number of takes for a note to reach Common or Rare from a given bar on (`take_rules.json` in the project folder). Notes below it go to Unique. Songs without a rule are unchanged.

## 2026-12-30
### Fixed
- A crash while filing plays could leave some moved to the plays folder with no row in the log. Each row is now saved before its play moves, and the log is written beside itself and swapped in. After a crash a play may be logged twice; none goes unlogged.
- A MIDI file with its notes on a later track read as empty. Every track is read now. The drum channel (channel 10) is skipped and said; a pitch sounding on two tracks at once keeps both notes and is listed with its time.
- `--regenerate` deleted a play's transcript, its `_best` copy and its dedupe when nothing in the play lined up with the benchmark any more. They are now moved to a new folder under the output folder's `_set_aside`, and the run says so. Nothing is deleted.
### Changed
- `ttbb-brass`: the trumpets now take slots 1 and 2 and the euphoniums slots 3 and 4; the bass trombone stays fifth. A line with a note below the trumpet's F#3 goes to the next slot that can play it.

## 2026-12-29
### Fixed
- `--regenerate --list` ignored `--list` and redid every song. It now only shows what would be redone and writes nothing.
- `--list` was also ignored by `--batch` and single-folder runs, which now only list and write nothing.

## 2026-12-22 (docs)
### Changed
- The Greensleeves example shows the version 2 full score (`.mscz` with a Piano part), with outputs and pictures made again. README says how to install the tally extra. Two out-of-date comments fixed. No code behaviour changed.

## 2026-12-22 (version 2.1.4: the melody mf, the piano mp)
### Added
- `ctp-full-takes` marks the benchmark *mf* and the Piano part *mp* at the start (`MELODY_DYNAMIC`, `PIANO_DYNAMIC`), and the MP3 follows the marks. A benchmark with a dynamic in its first bar keeps its own. Measured on three songs, this moves the melody about 5 dB forward against the piano.
- `ctp-sax-benchmarks` marks every benchmark file *mf* at the start of its melody, two-staff ones included.

## 2026-12-22 (version 2.1.3: soprano sax for high melodies)
### Changed
- Soprano sax is the last choice after alto, tenor and baritone, in `ctp-sax-benchmarks` and `ctp-full-mp3`: it is used only when the other three leave notes out of range and it does not. The Muse Sounds soprano plays every note from MIDI 56 to 89; the alto is silent from 84 up.

## 2026-12-22 (version 2.1.2: always regenerate, the five most recent plays, saxophone benchmarks)
### Added
- `clean-the-play --regenerate [SONG ...]` transcribes the filed plays again against the benchmarks as they are now, replacing transcripts (where they are, `_best` included), dedupes and reports. The plays are only read. A song with no benchmark keeps its old transcripts and is reported.
- `ctp-sax-benchmarks` (`sax_benchmarks.py`) turns each benchmark file into an alto, tenor or baritone sax, the first that has every melody note in its range, with its Muse Sound in a `.mscz`. Notes are untouched and stay at concert pitch. A melody that fits none (unless `--closest`) and a two-staff benchmark are left alone and reported.
### Changed
- `ctp-full-takes` (and `--tally`) uses a song's five most recent plays (`current_plays`; `--plays N`, 0 for all). A play filed twice counts once, under its earliest date.
- `ctp-full-mp3` puts every melody on the first of alto, tenor and baritone sax that fits (soprano is out, and a flute or oboe no longer keeps its own instrument). `--benchmark` still overrides.
- The melody of a full score's `.mscz` plays its Muse Sound when it is a sax, not only the Piano part (`musescore.set_score_sounds` replaces `set_piano_sound`).
- Nothing is skipped as up to date: `ctp-full-mp3` renders every song it is asked for, and a report is `<benchmark>_transcription_report.md`, replaced by each run.
### Removed
- `ctp-full-mp3 --force`, `full_to_mp3.is_stale` and `own_instrument`, and dated report names.

## 2026-12-22 (version 2.1.1: the MP3 melody's instrument)
### Changed
- `ctp-full-mp3` default: a benchmark for a voice, or for an alto, soprano or tenor sax, plays on the first of alto, soprano and tenor sax that has every note in its range at sounding pitch (`pick_sax`, `sounding_pitches`); when none has, on the one with the fewest notes out of range, which is reported. The melody is not transposed. Voices used to play on MuseScore's default sound. Every other instrument keeps its own, whatever its range. `--benchmark` still overrides; `--quartet` and `--piano` are as before.
### Fixed
- `ctp-full-mp3` default: the melody's instrument is read from the full score itself (`full_to_mp3.own_instrument`) and set on the copy the MP3 is made from. MuseScore's MusicXML export gives every part MIDI program 1, so on the way back in a flute became a baroque flute and an oboe a baroque oboe. A part MuseScore had left as a piano because it did not know the name ("Alto Sax") is recognised by that name. Notes outside the instrument's range are now reported for these too. No score has to be rebuilt.
- README: says which instrument the melody plays on, instead of always a saxophone.

## 2026-12-22 (version 2.1: speed, and close triplets)
### Changed
- `align_lib.align` finds the same path in O(N*K) instead of O(N*K^2): the cost of a jump does not depend on where it starts, so the row's minimum replaces the scan over every earlier note. It was about 99% of the time on long plays; the longest play aligns in 0.6 s instead of 114 s on one machine.
- `ctp-full-takes` converts all its songs in one MuseScore launch (`musescore.mxls_to_mscz`), and `ctp-full-mp3` reads its scores the same way (`msczs_to_mxl`). Since scores became `.mscz` (2026-12-20) each song had its own launch, about 4.4 s each, so `--all` took about 3 min 47 s for 52 songs; the 2.8 s given under 2026-12-17 is from before that. A score that cannot be made now keeps its old file.
- `full_takes.full_takes` is split into `full_score` (build, no MuseScore needed) and `write_scores`. The tests that need MuseScore are skipped where it is not installed.
### Fixed
- Benchmark notes that would round to the same sixteenth (three triplet sixteenths fill two) are placed on 32nds instead (`align_lib.melody_slots`). They used to land on one onset, which pushed the notes after them late, could make a bar a sixteenth too long, and made the melody check compare against the wrong note. This affects only benchmarks with such close notes; every other one is written as before. Their plays have to be transcribed again to pick it up.
### Added
- `tests/test_v21.py`.

## 2026-12-20 (version 2: Common and Rare live on the Piano part)
Version 1 is git tag `v1` (the commit before the Piano part existed: benchmark, Common, Rare, Unique staves).
### Changed
- `ctp-full-takes` now writes benchmark, Piano, Unique. Common and Rare have no staves of their own; their notes are on the Piano grand staff with the split already committed (higher half treble, lower half bass an octave down, odd extra note in the treble, a lone note doubled). The benchmark and Unique staves are as before. `--no-piano` writes the version 1 layout (Common, Rare, no Piano part). The Rare-from-Common fill only applies to that layout.
- The delivered `.mscz` has the Piano part on the Muse Sounds Grand Piano (`musescore.set_piano_sound` writes it into audiosettings.json).
- `ctp-full-mp3` default (benchmark + Piano) no longer picks a sax by range: the benchmark keeps the instrument its file has (`MS_INSTRUMENTS` maps it to a Muse Sound; one with no Muse Sound here is reported and left on MuseScore's default). `--benchmark KEY` overrides it, only when asked for.
- `ctp-full-mp3`: on a version 2 score the Piano part is played (benchmark sax over a grand piano); the old Common/Rare score with a Piano part still drops the Piano so nothing doubles. `--quartet` needs the three separate lines, so a version 2 score is skipped with a message (use `--no-piano`).

## 2026-12-20 (note range and clef rule)
### Changed
- Notation rule for every Common / Rare / Unique staff: all notes between C2 and C6 (a staff that strays is moved by whole octaves) and plain treble/bass clefs chosen per bar to avoid ledger lines; no 8vb/8va clefs any more. `bench_notation.fit_staff` replaces `fit_clef` and runs after the benchmark matching (which compares pitches). The Piano part keeps its own grand staff. The audio export plays the staves as notated, so a moved staff sounds in its new octave.
- Every `.mxl` written has its stored `<beam>` elements dropped (`mxl_io.reset_beams`), the file-format form of Reset Beams; the `.mscz` files already had it.
- `--no-clef-fit` now skips the octave move and the clef choice together.

## 2026-12-20 (no source line breaks)
### Fixed
- Every `.mxl` the stages write now drops the source's `<print new-system>` / `new-page` marks (`mxl_io.strip_breaks`, called by `score_text`). The benchmark part is copied from a MuseScore export, and those marks came through to the `.mscz` as a fixed line break on every system. MuseScore lays the pages out itself now. Songs already delivered keep their breaks until they are run again.

### Added
- `ctp-full-mp3 --piano` renders one MP3 of just the Piano part, as a Muse grand piano with the benchmark's opening tempo, into `_full plays Piano` as `<song> full piano.mp3`. The ordinary MP3s are not touched.
- `ctp-full-takes` writes a `Piano` part after Rare (`piano.py`; `--no-piano` skips it): the Common chords and Rare notes on one grand staff. The notes sounding together at an onset are ranked by pitch and split in half; the higher half goes to the treble staff, the lower half to the bass staff an octave down, and an odd group gives its extra note to the treble (2 = 1+1, 3 = 2+1, 4 = 2+2); a single note is doubled, itself in the treble and an octave down in the bass. It is for notation only: `ctp-full-mp3` leaves it out, like Unique. Only two songs have been regenerated with it so far.

## 2026-12-20 (full takes are delivered as .mscz)
### Changed
- `ctp-full-takes` converts each combined score through MuseScore 4 to `<song> full.mscz` (standard lyric-spacing style, beams reset) and keeps no `.mxl`; export one from the `.mscz` when needed. The `.mxl` is still the format between the earlier stages. `musescore.reset_beams` does MuseScore's Reset Beams on the file (the command line cannot run it). `ctp-full-mp3` reads the `.mscz`. A full file is now always rewritten, so its MP3 is rendered again after every run.

## 2026-12-17 (efficiency: one place for each repeated job)
Every output (254 dedupes, 48 full files, the tally spreadsheet, a transcription run) was compared before and after and is byte-for-byte the same. `ctp-full-takes --all` takes 2.8 s instead of 18.3 s, `ctp-dedupe --all` 5.3 s instead of 10.7 s, `--tally` 1.9 s instead of 17.2 s.
### Changed
- `dedupe_takes.onset_clusters` replaces the scan-everything-for-every-candidate clustering in `fold_notes` and `full_takes.cluster_notes` (they were 95% of the run time: 56 million comparisons on one song). Scores are kept and only the ones a removal can change are redone; `bench_pitch_at` uses `bisect`.
- New `mxl_io`: reading and writing `.mxl` files used to be copied in seven places. `align_lib.parse_score` now also takes an already parsed element, so nothing unzips to a temp file just to parse it. `transcribe.write_xml` is gone.
- New `music_core`: the pitch-letter table (there were four copies), `midi_of`, the note-value tables, pitch spelling and the `note_el` / `rest_el` / `attributes_el` / `words_dir` builders moved out of `transcribe.py`, so `dedupe_takes`, `full_takes` and `bench_notation` no longer import a whole stage just to build a note. `transcribe` still re-exports the names.
- `run.py` hands the score it just built to `dedupe_takes.dedupe_score` instead of writing it, unzipping it and parsing it again. `full_takes.gather` loads a song's plays for both the full file and the tally, which used to repeat that code. `bench_notation.match` takes the benchmark's merged notes (`bench_chains`) so they are worked out once per score, not once per staff.
- An `.mxl` that would be rewritten with exactly the same content is left alone (`mxl_io.pack`), and the commands print "(unchanged)". `full_to_mp3` skips an MP3 that is newer than its score instead of any MP3 that exists, so only songs whose music changed are rendered again.
### Added
- `tests/test_shared.py` (9 tests): the fast clustering against the plain version on random notes, `mxl_io` (round trip, an identical file is left alone, a damaged file is replaced), `music_core`, and the MP3 staleness rule.

## 2026-12-17 (README rewrite and the Greensleeves example)
### Added
- `examples/greensleeves/`: a synthetic worked example. `make_example.py` writes a simplified *Greensleeves* melody (public domain tune, 6/8) as a benchmark and three imperfect MIDI takes (a wrong note, a restart with the take marker, a pause and a stray note); `inputs/` holds them, `outputs/` holds what the real pipeline made from them (stacked, dedup and full scores plus the report), `images/` has three rendered score pages, and its README walks through the run. Tests: `tests/test_example.py` (the generator reproduces the committed inputs byte for byte; the benchmark parses). `.gitignore` lets `examples/` keep its `.mid` and `.mxl` files.
### Changed
- README rewritten: what the tool is for, quick start, how a performance is read, the scripts grouped by pipeline stage, configuration. Module docstrings lose the Project / Status / Needs footers.

## 2026-12-17 (repository cleanup)
### Changed
- The scripts are now a package: `src/clean_the_play/` (install with `pip install -e .`; run a script as `python3 -m clean_the_play.run ...`, or with the console commands `clean-the-play`, `ctp-dedupe`, `ctp-full-takes`, `ctp-full-mp3`, `ctp-extend-notes`, `ctp-unroll`). Imports are relative; the `sys.path` tricks are gone. Tests import the package.
- `paths.py` is no longer tied to one machine: project, data and audio folders and the MuseScore program come from environment variables (`CTP_PROJECT_DIR`, `CTP_DATA_DIR`, `CTP_AUDIO_DIR`, `CTP_MUSESCORE`), then `~/.config/clean-the-play/config.toml`, then defaults under `~/clean-the-play`. The old `CTP_WORKING_FOLDER` is gone. Needs Python 3.11+ (`tomllib`).
- `mxl_to_mp3.py` (a standalone exporter that still assumed the old two-part layout) is now `musescore.py`, only the shared MuseScore helpers `full_to_mp3.py` uses.
- Output files name "Clean the Play" in their encoding software tag instead of "Claude"; nothing else in the output changed (checked: one full .mxl is identical apart from that tag).
- Module docstrings lose the internal Project / Status / Needs footer; personal names and dates are out of comments; unused imports and variables removed (pyflakes is clean). `pyproject.toml`, `LICENSE` (MIT) added.
### Removed
- `best_transcripts.py` and its tests: it ranked whole transcripts in the old linear layout and was superseded by `full_takes.py`; it stays in the git history.

## 2026-12-17 (clef fit: no ledger-line staves)
### Added
- `bench_notation.fit_clef`, run on the Common / Rare / Unique staves by `full_takes.py` and `dedupe_takes.py`: a staff that has a note on the 3rd ledger line or beyond in 20% or more of its bars gets a treble clef with 8vb (or 8va for high staves) instead of the plain treble, whichever leaves the fewest such bars; a staff below the 20% keeps the plain clef (a few low bars keep their ledger lines). Only the clef changes; every pitch is untouched (checked: 149 full staves and 515 dedup staves identical apart from the clef). `--no-clef-fit` skips it. The benchmark's own clef is never touched (cant-help-falling-in-love's benchmark is 8vb, and its Common, Rare and Unique staves were plain treble with 3 to 6 ledger lines in 88-94% of the bars). Tests: ClefFit in `tests/test_bench_notation.py` (110 total).
### Changed
- All 48 full files and 254 dedups regenerated (old ones in `_archive_before_clef_fit/`): 33 full staves in 16 songs and 68 dedup staves in 56 files now use the 8vb clef.

## 2026-12-17 (Unique staves follow the benchmark's notes too)
### Changed
- `bench_notation` now also runs on the Unique staves, in `full_takes.py` and `dedupe_takes.py` (voice 1 of each staff; a Unique note that starts with a benchmark note is held to its length and written with its splits). Labels ("opt.") inside voice 1 are kept. Regenerated all 48 full files and 254 dedups (old ones in `_archive_before_unique_match/` next to them); checked: no note lost, bar lengths and ties fine, label counts unchanged. The MP3s are unaffected (the Unique staff is muted).

## 2026-12-17 (dedupe_takes follows the benchmark's notes)
### Changed
- `dedupe_takes.py` (also used by `run.py` for every `dedup.mxl`): the Common staff gets the same `bench_notation` rules as the full files (held to the benchmark note's length, written with its splits and ties). Unique staves are untouched. `--no-bench-notation` skips it. All 254 dedups regenerated (`_dedupe_takes/_archive_before_bench_match/` holds the old ones; one play still has no takes to dedupe, as before); checked: no note lost, bar lengths and ties fine, no other staff changed.
- The raw stacked transcripts (`transcribe.py`) have no Common staff to match, so they are unchanged.

## 2026-12-17 (Common and Rare follow the benchmark's notes)
### Added
- `bench_notation.py`, called by `full_takes.py` after the Rare fill; applies to Common and every Rare staff. A note (chord plus ties) that starts exactly when a benchmark note (plus ties) starts: (1) is held to the end of the benchmark note when that is longer, through the rests after it and tied over barlines, stopping at the staff's next note (never cut, moved or changed); (2) when both end together, is split into the benchmark's pieces (dotted half tied to a quarter, eighth tied to a quarter, ...) instead of the default quarter + half + quarter splits. Triplet-length benchmark notes are skipped. `--no-bench-notation` turns it off. Same rules as the hand fix of one full `.mscz`; the script's output for that song matches the hand-fixed score note for note in both staves.
- Tests in `tests/test_bench_notation.py` (104 total).
### Changed
- All full files regenerated (previous ones in `_full_takes/_archive_before_bench_match/`, data not in git): 1,178 notes held to the melody's length, 84 more stopped at the next note, 663 re-split. No note lost or moved, bar lengths and ties verified.

## 2026-12-16 (Rare staff filled from Common)
### Changed
- `full_takes.py`: the Rare staff now reads like an instrument part, Common plus its own deviations, instead of a part that pops in and out. Each visible rest in the first Rare voice is replaced by Common's notes and rests over the same time (`fill_rare`) when no Rare note sounds under it (any voice), no Common event starts before or ends after it (every Common event is copied whole, never cut), and at least one is a note. Nothing already in Rare is changed, shortened or moved; a rest that Common cannot fill whole stays a rest; ties whose partner was not copied are dropped (on the copies only, Common is untouched). Only the first Rare staff is filled. `--no-rare-fill` gives the old staff. The Common / Rare / Unique counts and the tally are the votes, so they do not change.
- Effect on one test song: Rare sounds 81% of the time (30% before); 129 of 175 rests filled with 316 Common notes; bars with no Rare note 46 to 3.
- All 48 full files regenerated; the previous ones are in `_full_takes/_archive_before_rare_fill/` (data, not in git). Across the 48: no other staff changed, no Rare note lost, 5,050 note groups added to Rare. The notes-out-of-range check for the instrument quartets changes in 6 songs (the Rare staff now holds Common's wider notes). The MP3s and `quartet_assignment.csv` were not redone.

## 2026-12-16 (full_to_mp3 --quartet)
### Added
- `--quartet NAME`: the benchmark, Common and Rare lines are played by three instruments of one of nine quartets from the SATB / SSAA / TTBB instrument cheat sheets (`satb-orchestral`, `satb-strings`, `satb-sax`, `ssaa-woodwind`, `ssaa-strings`, `ssaa-sax-brass`, `ttbb-brass`, `ttbb-chamber`, `ttbb-sax`; flugelhorn left out). A quartet is an ordered list of slots, highest to lowest; each line in turn (benchmark, Common, Rare) takes the first unused slot whose instrument can play every note of the line. Only the last line (Rare) may be dropped an octave to fit. A line that fits nothing takes the free slot with the fewest notes out of range and the run reports it. Output `<song> full <quartet>.mp3`.
- Instrument table `INSTRUMENTS`: concert-pitch ranges (standard values; the Music-COMP range PDF is images and omits saxes, euphonium and English horn) and the Muse Sounds ids, all read from the user's own `.mscz` scores (My Scores, 757 files): Soprano/Alto/Tenor/Baritone Sax 129-132, Violin 1/2 Solo 103/104, Viola Solo 105, Violas 93, Cello Solo 106, Contrabasses 95 (no solo exists), Flute 1 118, Oboe 124, English Horn 125, Bassoon 133, Euphonium 116, Bass Trombone 113.
- Checked on one song for all nine quartets: playback pitches equal the source pitches for every instrument (no hidden transposition on import).
- `--quartet sax` / `winds` / `strings` / `brass`: the default quartet of a family. `sax` = satb-sax, or ssaa-sax-brass (euphonium in place of the baritone sax) when satb-sax leaves notes out of range (the first that fits every note; if neither does, the one with the fewest notes out). `winds` = ssaa-woodwind, `strings` = satb-strings, `brass` = ttbb-brass. Over the 46 songs with three staves, every note fits: sax 31, strings 31, winds 28, brass 3. Within 2% of notes: sax 41, strings 43, winds 35, brass 7. Brass is not viable as defined (its top slot, the flugelhorn, is gone, and the euphonium stops at 70). The no-flag default is unchanged.
- `ttbb-brass` now has trumpets: euphonium, euphonium, trumpet, trumpet, bass trombone. The euphoniums stay first; a trumpet (Muse Trumpet 110, range to the PDF's extreme Bb5) only takes a line the euphonium cannot reach, so low songs are unchanged. Of the nine brass songs, three have fewer notes out of range and the rest are unchanged.
- `--quartet auto`: each song's family from `quartet_assignment.csv` (`paths.CLEAN_THE_PLAY_QUARTET_ASSIGNMENT`, data outside git), written as `<song> full.mp3`.
### Changed
- The `--lines` trial mode is gone (replaced by `--quartet`); the default mode is unchanged.

## 2026-12-16 (tally ranks)
### Added
- `full_takes_tally.xlsx`: two rank columns by % Common, `Rank by % Common` (all songs) and `Rank by % Common (8+ takes)` (`RANK_MIN_TAKES`; few takes make % Common trivially high). Values, not formulas; ties share a rank; songs that cannot be combined get none.

## 2026-12-16 (full_to_mp3)
### Added
- `full_to_mp3.py`: one `<song> full.mp3` per full file in the iCloud `My Arrangements Audio/_full plays` folder (`paths.CLEAN_THE_PLAY_FULL_AUDIO`). The Unique staves are left out. The benchmark plays as a tenor sax, an alto sax when its melody goes above the tenor's concert range (E5), or a soprano sax when it goes above the alto's (A5); Common and Rare play as the Muse Sounds Grand Piano. A benchmark with no tempo at the start of bar 1 plays at quarter = 80 (added to a temporary copy only). Songs still above the soprano's range (E6) are exported and listed, not transposed. Existing MP3s are skipped unless `--force`.
- The saxophones are the Muse Sounds Tenor (131), Alto (130) and Soprano (129) Sax; their sound ids were read from the user's own benchmark `.mscz` files (audiosettings.json), like the Grand Piano's 167. Exporting with the Muse sounds takes about 25 minutes for 48 songs.

## 2026-12-16 (notate_free moved out)
### Removed
- `notate_free.py`: it is the **free_notation** project, not Clean the Play, and now lives in its own repo (`walkingthelight/free-notation`) with its history. The entries below are kept as the record of its first day here.

## 2026-12-16 (notate_free: eighth grid is the default; tempo following is a dead end)
### Changed
- `notate_free.py` belongs to the **free_notation** project, not Clean the Play (it stays in this repo until it gets its own). `--grids` now defaults to `2` (eighths); the sixteenth grid is too cluttered by ordinary timing wobble. The result is usable: the song is recognisable, if wobbly, and how accurate it is depends on how steady the playing is, not on the processing.
### Added (and abandoned)
- `--follow`: a phase-locked-loop tempo follower (phase 30%, tempo 5%, held within 15% of the bpm). **Dead end, not to be used.** On one test take (90 bpm) it predicted 52% of onsets on the sixteenth grid (fixed grid: 43%) and 58% on the eighth grid (fixed: 54%), chance being about 50%; its tempo wandered to 78 bpm and it cut the piece from 68 bars to 65. Eighth-grid ties fell from 167 to 148, nothing more. Kept in the code only as a record of what was tried.

## 2026-12-16 (notate_free, first version)
### Added
- `notate_free.py PLAY.mid BPM [--take N] [--out DIR] [--split 60] [--grids 1,2]`: notates one take with no benchmark: a fixed bpm, 4/4, first note on beat 1 of bar 1, onsets and lengths snapped to a sixteenth (`--grids 1`) or eighth (`2`) grid; two staves split at middle C, one voice each; beat-aligned rests and ties; key = the major key with the fewest outside notes; `--grids 1,2` writes both versions into one file. `--list` ranks a file's takes by grid fit. Tried on one take at 90 bpm: the take's pulse averages 89.7 bpm but wobbles locally (grid fit 44%, chance about 50%), so the sixteenth version is cluttered (313 ties, 230 notes of a sixteenth or shorter) and the eighth version much cleaner (167 ties, none shorter than an eighth), merging only 5 of 296 chords. Over 49 plays aligned to benchmarks, a fixed bpm without a click placed notes in the right sixteenth only 3-4% of the time; it needs a click. No tests yet.

## 2026-12-16 (Clean the Play: octaves are folded in dedupe and full_takes)
### Changed
- `dedupe_takes.py`: a note is its pitch class. Every note is written at its sounding pitch at or just below the benchmark note sounding at that onset (so the melody stays the top note and the benchmark rule still holds), and takes an octave apart vote for the same note. (Placing notes nearest the benchmark instead put chord notes above the melody and raised the benchmark-rule moves from 814 to 11,622 over 214 files; at-or-below gives 512, against 814 before folding.) The one exception: a take that plays the same pitch class in two octaves together keeps its extra octaves as separate "doubling" notes, written the same number of octaves from its main note (the octave nearest the benchmark) and voted only by the takes that play them. The Common, Unique staves now use a plain treble clef (the 8vb clef is gone) so they line up with the benchmark. New `fold_notes`, `home_pitch`, `bench_pitch_at`; `vote(..., bench_notes=None, tol=0)` folds when given bench_notes and is unchanged without. New `dedupe_takes.py --all [--out DIR]` redoes every transcript in `_transcripts` and `_transcripts/_best`.
- `full_takes.py`: folds the same way by default (`--octaves fold|exact`). Existing full files and `full_takes_tally.xlsx` are not regenerated until re-run.
- All 254 dedups in `_dedupe_takes` regenerated (one play has no takes, so none); the old ones are in `_dedupe_takes/_archive_octave_split`. Over 214 files: 33,320 -> 33,349 Common chords, 9,455 -> 7,089 Unique notes. Tests: `tests/test_octave_fold.py` (11) and a plain-clef check in `test_full_takes.py`.

## 2026-12-16 (Clean the Play: full_takes)
### Added
- `full_takes.py SONG | --all | --tally [--out DIR] [--common 0.5] [--rare 0.2] [--tol 1]`: combines every take of every play of a song (all `<song> <YYMMDD>[_n].mxl` in `_transcripts` and `_transcripts/_best`, scrap staves included) into `<song> full.mxl` in `_full_takes`: benchmark, Common (note on at least 50% of the takes that played its bar; median length), Rare (at least 20%, under 50%; median length) and Unique (everything below, own onset and length; plus Common notes the benchmark's melody rule rejects). Rare and Unique take as many staves as they need (4 voices each). No "opt." marks (Rare replaces them). Notes of one pitch whose onsets are within `--tol` sixteenths count as one note, each take voting once (`--tol 0` = exact onsets, as `dedupe_takes`). Plays whose bars differ are refused; `--all` skips such a song and lists it. `--tally` writes `full_takes_tally.xlsx`, one row per song with its Common / Rare / Unique note counts and shares, and no `.mxl`. Thresholds were set from the vote distribution of two test songs (no natural break between 10% and 50%; below 10% is mostly single-take notes). Tests: `tests/test_full_takes.py` (16: clustering, tier boundaries, benchmark rule, file discovery, end to end). `load()` closes the file it reads.
- `paths.py`: `CLEAN_THE_PLAY_FULL_TAKES`.

## 2026-11-29 (Clean the Play: dedupe agreement is relative)
### Changed
- `dedupe_takes.py`: a note is agreed when at least half of the takes that played its bar have it (rounded up: 1 of 1, 1 of 2, 2 of 3, 2 of 4, 3 of 5, 4 of 7). The old rule (more than half, and at least 3 takes) left Common blank for every file with fewer than 3 takes. `MIN_VOTES` and the "bars played by fewer than 3 takes" stat are gone. With 1 or 2 takes everything is common (nothing is unique except notes the hard rule moves), and the "opt." mark only appears from 3 takes up. Existing dedups are not regenerated until re-run. Tests updated.

## 2026-11-28 (Clean the Play: unroll_benchmark)
### Added
- `unroll_benchmark.py FILE.mxl... [--out DIR]`: writes `<stem> v2.mxl` beside a rolled benchmark (the original is only read) with the bars in playing order: repeats, volta endings (including "2, 3" lists and three endings), D.C./D.S./Fine/To Coda/Coda, as MuseScore plays them. Marks are removed, bars renumbered, ties cut where the order breaks one, key/time restated where a jump lands under a different signature. Prints the play order and CHECK warnings (bars no pass reaches; D.S./D.C. with no To Coda/Fine; a repeat and a D.S. on one bar). Bar numbers in the report are file positions (a pickup counts as 1). Tests added. `.mscz` benchmarks are not handled (export them to `.mxl` first).

## 2026-11-28 (Clean the Play: every run writes a dedup too)
### Changed
- `run.py`: each transcription is followed by its deduplicated version, `<name> dedup.mxl`, written to `paths.CLEAN_THE_PLAY_DEDUPES` (`working files/_dedupe_takes`; `--dedupes DIR` overrides it, `--out` alone sends it there too, single-set and `--batch` write it beside the transcription). A dedupe that fails prints why and never undoes the transcription. `dedupe_takes.dedupe_mxl` is the entry point `run.py` calls; the standalone script is unchanged for hand-corrected files. Checked end to end on one play in temporary folders (new unrolled benchmark): 231 bars on 10 staves, 118 common chords, 490 unique notes on 2 unique staves.

## 2026-11-28 (Clean the Play: dedupe_takes labels)
### Changed
- `dedupe_takes.py`: the take labels over unique chords (T2,T5 / "agreed, not the score") are gone; they made the score ungainly. Instead a unique note exactly one vote short of being agreed is marked `opt.`; such notes sit in a chord of their own so the mark is only on them (this can add a voice: 261110 now 4 voices, 261113 3, 261116 4; none needed a second Unique staff). Test added.

## 2026-11-28 (Clean the Play: dedupe_takes)
### Added
- `dedupe_takes.py STACK.mxl|.mscz [--out DIR]`: reads a stacked file (benchmark first, every other part or staff a take) and writes `<stem> dedup.mxl`: benchmark, `Common`, `Unique`. A note is (onset, pitch). In a bar played by n takes (rests and SKIPPED bars do not vote) a note is agreed when more than half of them have it and at least 3; its length is the median. Everything else goes to Unique at its own onset and length, so a misaligned take lands there too, in as many voices as needed (lanes by overlap); a fifth voice opens `Unique 2`, and so on. Each unique chord is labelled with its takes (T2,T5; S1 for Scrap). Hard rule: at a benchmark melody note the top agreed note must have the benchmark's pitch class, else it moves to Unique ("agreed, not the score"). Scrap staves count as takes. Tests added. Checked on one stacked file: 7 takes, 113 common chords, 212 unique notes in 4 voices on one staff; loads in MuseScore.

## 2026-11-28 (Clean the Play: stacked output)
### Changed (replaces the linear output)
- `transcribe.build_stack_score` (replaces `build_score`): the .mxl holds the benchmark once, then one single-treble-staff part per take (`Take N`) and `Scrap N` parts, every part bar for bar with the benchmark. The take-marker bars, `= score m.N` labels and tie-cutting between takes are gone. A bar a take did not play is a full-bar rest; skipped bars keep their SKIPPED text.
- `transcribe.assign_staves`: a take's longest stretch is its staff; stretches that share no bar with it stay on it (forward jumps); stretches that overlap (a restart with no marker) go to the first Scrap staff with those bars free, labelled with their take. Stretches under `MIN_RUN_BARS` (6) are logged, never notated.
- `markers.split_on_pauses`: more than 4 s of silence (a held note counts as sounding) starts a new take, as a marker does.
- `align_lib.refuse_if_rolled`: benchmarks with repeat signs, endings, D.C./D.S./Fine/Coda/Segno are refused (plays stay pending); they must be unrolled by hand. No unrolling is done.
- `extend_notes.process_score` checks every take part against P1; `report.py` lists one table per staff.
### Needs adapting when next used
- `best_transcripts.py` (bar counting assumes two parts and marker bars) and `mxl_to_mp3.py` (two parts, all play at once). Both carry a note at the top of their docstring.

## 2026-11-23 (Clean the Play: .mscz benchmarks)
### Added
- `bench_convert.py`: benchmarks may be MuseScore files. `resolve()` maps each benchmark to a MusicXML the transcriber can read: an `.mxl` is used as it is; an `.mscz` is converted with MuseScore 4's command line (`-j`, one launch for all missing ones) into `paths.CLEAN_THE_PLAY_CACHE` (`working files/_benchmark_cache`, safe to delete) as `<stem>.<hash of the .mscz>.mxl`. Editing the benchmark in MuseScore changes the hash, so the next run converts again and removes the older copy. The `.mscz` is only read. A failed conversion refuses that song only (same as a refused benchmark); `bench_convert.py FILE.mscz` converts by hand.
### Changed
- `run.py` (single set, `--batch`, `--pending`, `--matches`, `--suggest`) and `ledger.py`: `<song>_benchmark.mscz` and `.mxl` are both benchmarks (`ledger.BENCH_EXTS`). When both exist for a song the `.mscz` is used (`ledger.pick_benchmarks`); a matches file may name either. Names, reports and the log carry the benchmark file's own name. `process_paths` and the `--pending` / `--batch` runs convert before parsing; the parser (`align_lib.parse_score`) is unchanged and sees the same MusicXML as before. The "waiting for a benchmark" hint now says `<song>_benchmark.mscz`.
- Checked on one benchmark: the converted `.mscz` parses identically (bars, notes, spelling, divisions, instrument) to the earlier `.mxl`, and a run against each gives the same notes; the only difference is a tempo marking the newer `.mscz` carries. Tests added (listing/preference rules; cache by content, replacement of old versions, failed conversion).

## 2026-11-18 (Clean the Play: match by pitch class; length-weighted best take)
### Changed
- `align_lib.emit_cost`, `transcribe.analyse_file`: a played top note matches a benchmark note when they share a pitch class, in any octave (C3 = C4); a different pitch class still costs 4. The per-file octave search (-24/-12/0/+12) is gone; takes stay in the octave as played, and `off` is always 0. Run output and report no longer print an octave shift (the report says notes are matched by pitch class). Before, an exact-octave match was preferred (octave-apart cost 1.5), which can shift some alignments.
- `best_transcripts.py`: the best take is chosen by `skip rate - 0.05 * log2(bars / 32)` (lowest wins) instead of skip rate alone, so a long take loses to a short one only when it is really worse. `LENGTH_WEIGHT` sets the 0.05. Tests updated (the octave-down aligner test now checks pitch-class matching).

## 2026-11-11 (Clean the Play: rounded-down chords fixed in the run)
### Changed
- `run.py` (`process_paths`, new `extend=True` argument): every transcription is passed through `extend_notes.process_score` before it is written, so P2 chords rounded down to the benchmark note are already lengthened in new outputs; the per-play line reports how many. `extend=False` reproduces the old output exactly (use it to compare against archived sets). Checked on Alone: the run's output equals the file corrected afterwards by `extend_notes.py`. `extend_notes.py` is still the tool for existing files and is idempotent.

## 2026-11-11 (Clean the Play: mxl_to_mp3)
### Added
- `clean_the_play/mxl_to_mp3.py SRC [--out DIR] [--force]`: exports every `.mxl` in SRC to MP3 with MuseScore 4 in two single-launch `-j` batches (.mxl -> temporary .mscz, then .mscz -> .mp3), writing the Muse Sounds Grand Piano into each temporary score's `audiosettings.json` for both parts (the benchmark melody otherwise plays on the MS Basic soundfont). Output default `SRC/mp3_muse`; existing MP3s skipped.

## 2026-11-11 (Clean the Play: extend_notes)
### Added
- `clean_the_play/extend_notes.py`: writes corrected COPIES (`_transcripts/_corrected/`, same file names; dry run unless `--apply`) of every `*_transcribed.mxl` in `_transcripts` and `_best`, lengthening a P2 chord that is shorter than the P1 (benchmark) note at the same beat and followed by a rest at least as long as the shortfall; the rest shrinks to match. Left alone: triplets/tuplets, chords with other chords played while the benchmark note is held (rest shorter than the shortfall), matches through an inner note only, tied chords, multi-voice bars. Skips files with a hand-corrected `.mscz` beside them. Checked against hand edits on 5 files (231 of 246 changes identical). Test added.

## 2026-11-11 (Clean the Play: file names `<song name> <YYMMDD>`)
### Changed
- `run.py --pending`: a run's plays are filed as `<song name> <YYMMDD>.mid` (creation date; `_2`, `_3` for the same song and day) and its transcriptions are named the same, `<song name> <YYMMDD>.mxl`, dropping `_play` and `_transcribed`. The song name is the benchmark's (`ledger.song_key`). Single-set and `--batch` modes still write `<midi stem>_transcribed.mxl`. Benchmark names are unchanged.
- `best_transcripts.py` and `extend_notes.py` take any `.mxl` in the transcripts folder (old `_transcribed.mxl` names and new ones); `best_transcripts` still groups by the log's benchmark. Tests updated.

## 2026-11-11 (Clean the Play: take-marker bars, benchmark instrument)
### Changed
- Take markers: between two takes the output now has two marker bars, each a full bar of the benchmark's meter. P2: a C major chord (C4 E4 G4) filling the first bar (a whole note in 4/4; the bar's own length in other meters, tied if needed), then an empty bar. P1: two bar rests, so both parts stay the same length. The first bar of P2's chord carries the label `take marker`. Marker bars are not counted in bars out, skip percentages, the log or `best_transcripts` (which subtracts them); the report has a `take marker` row. Bars out, skipped and the transcription of every real bar are unchanged.
- Part 1 takes the benchmark's instrument name and MIDI program (`align_lib.benchmark_instrument` -> `info['instrument']`) instead of the fixed "Melody (benchmark)" / program 53; when the benchmark names none, the old values are used. Tests added.

## 2026-11-10 (Clean the Play: matches file instead of exact names)
### Added
- `run.py --pending --matches FILE`: the pairs come from a JSON `{play file: benchmark file}` made before the run (by Claude, who leaves out anything that is not a high-confidence match), so file names need not follow `<song>_play` / `<song>_benchmark`. The file is checked whole first and one wrong entry (missing play or benchmark) refuses the run. Only listed plays run; the rest stay in `_to_be_processed/`. A filed play is named after its benchmark's song (`<song>_play_<YYYYMMDD>.mid`). Without `--matches` the name-based pairing is unchanged.
- `run.py --suggest [PLAYS [BENCHMARKS]]`: ranks the benchmarks for each play (1.0 same name, 0.9 one name is the other plus whole words, lower is spelling-level only) to help write the matches file; changes nothing.
- `ledger.read_matches / suggest / song_key / play_key`; `final_names(song_of=)`; `pa/paths.py`: `CLEAN_THE_PLAY_MATCHES`. `best_transcripts` now uses `ledger.song_key`. Tests added.

## 2026-11-09 (Clean the Play: any benchmark divisions)
### Changed
- `align_lib.parse_score` no longer requires the benchmark's `<divisions>` to be even, only constant: MuseScore writes `divisions=1` for a score with nothing shorter than a quarter note, and a re-export does not change that. `transcribe.build_score` scales the output grid to the smallest multiple of the benchmark's divisions that holds a sixteenth (1->4, 2->4, 3->12, 6->12). Test added.

## 2026-11-08 (Clean the Play: best transcription ranked by skip share)
### Changed
- `best_transcripts.py`: the winner of a song is the transcription with the lowest percentage of skipped bars (was the lowest count, which favoured short fragments). A file in `_best` that stops being its song's winner is moved back to `_transcripts/`. New flags: SHORT (a zero-skip winner with under half the bars of the song's longest take; still moved) and BAD (the song's best take is over 40% skipped; nothing moved). Tests updated.

## 2026-11-08 (Clean the Play: bad runs are flagged)
### Added
- `run.py --pending` flags a play with more than 40% of its bars skipped (or nothing aligned): a `FLAG bad run` line as it is filed, a closing `BAD RUNS` list, and `BAD RUN, <n>% skipped: bad` in the log's Note column. Nothing is deleted or held back; the flag is only a signal.

## 2026-11-08 (Clean the Play: best transcription per song)
### Added
- `clean_the_play/best_transcripts.py`: on-demand post-process, not part of the run. Groups the transcripts by song (benchmark in the log, old and new benchmark names unified), picks the one with the fewest skipped bars (counted from the file; ties go to more bars), and moves it to `_transcripts/_best/` (files already in `_best` count as candidates, so a re-run never moves a worse take over a better one). `--list` only prints the choice. Tests added.

## 2026-11-08 (Clean the Play: --pending reads _to_be_processed)
### Changed
- `run.py --pending`: the jobs are the plays in `working files/_to_be_processed/` (no longer "plays in `_plays/` not in the log"). Each is paired by name with `<song>_benchmark.mxl` in `_benchmarks/` (benchmarks stay there), written to `_transcripts/`, then moved to `_plays/` (a name already in `_plays/` is filed with the date added; nothing is overwritten). Plays with no benchmark, and plays whose benchmark is refused, stay in `_to_be_processed/`. The log is now a record only. New `--archive DIR`; default `--out` is `_transcripts/`; `pa/paths.py` gains `CLEAN_THE_PLAY_TRANSCRIPTS`. Test added.
- After a play is transcribed, `--pending` renames it `<song>_play_<YYYYMMDD>.mid` (the file's creation date, `st_birthtime`; `_2`, `_3` for the same song and day, never overwriting) before filing it in `_plays/`; outputs carry the new name. Plays may arrive under any `<song>_play...` name (`ledger.PLAY_SUFFIX`, also used by `--batch`). `--list` shows the new names. `ledger.created_date` / `final_names`; `process_paths(stems=)`; `file_play` refuses to overwrite. Tests updated.

## 2026-11-07 (Clean the Play: processing log and --pending runs)
### Added
- `clean_the_play/ledger.py`: the processing log (`clean_the_play_log.md`, a Markdown table: when, play, benchmark, bars, skipped, output, report, content hash) and the pending-plays logic.
- `run.py --pending [--list] [PLAYS [BENCHMARKS]] [--out] [--reports] [--log]`: runs every play in `_plays/` that is not in the log, pairing each with `<song>_benchmark.mxl` in `_benchmarks/`; plays without a benchmark wait. A play counts as done when its name and content hash are in the log. `--list` only reports. Reports from this mode are dated (`..._transcription_report_<date>.md`, `_2` for a second run the same day) so a later run for the same benchmark never overwrites an earlier report. `process_set` is now a thin wrapper over `process_paths` (output unchanged; single-set and `--batch` modes checked identical).
- `pa/paths.py`: `CLEAN_THE_PLAY_BENCHMARKS`, `CLEAN_THE_PLAY_PLAYS`, `CLEAN_THE_PLAY_LOG`. Tests added.

## 2026-11-07 (Clean the Play: reports go to _reports)
### Changed
- `clean_the_play/run.py`: transcription reports are saved in `working files/_reports/` (`pa.paths.CLEAN_THE_PLAY_REPORTS`). `--batch` takes `--reports DIR` (default that folder; when `--out` is given without `--reports`, reports go to OUT). Single-set mode writes its report to FOLDER/_reports when that folder exists, else to FOLDER.

## 2026-11-07 (Clean the Play: case-insensitive batch pairing)
### Changed
- `clean_the_play/run.py --batch`: `<song>_benchmark` / `<song>_play[N]` names are paired ignoring case (macOS filenames are case-insensitive); test extended.

## 2026-11-07 (Clean the Play: skip-rate bands in reports)
### Added
- `clean_the_play/report.py`: each file's summary line now ends with its skip rate and a band (under 10% excellent, up to 20% good, up to 25% not great but usable, up to 40% shaky, above 40% bad). Guidance only; test added.

## 2026-11-07 (Clean the Play: batch mode)
### Added
- `clean_the_play/run.py --batch [FOLDER] [--out OUT]`: pairs `<song>_benchmark.mxl` with `<song>_play[N].mid` in a folder (default `_to_be_processed`), refuses to start if any file is unmatched, runs each song on its own (a refused benchmark stops that song only) and writes the usual `_transcribed.mxl` + report to OUT (default the project folder). Single-set mode is unchanged. `pa/paths.py`: `CLEAN_THE_PLAY_BATCH`, `CLEAN_THE_PLAY_PROJECT`. Test added.

## 2026-11-01 (Clean the Play: any even divisions; P2 bars always add up)
### Changed
- `align_lib.parse_score` accepts any even, constant `<divisions>` (was 4 only); triplets and dotted quarters parse to exact quarter-beat positions.
- `transcribe`: output divisions = the benchmark's, doubled when not a multiple of 4 (P1 durations scaled); P2 rounds each note's end point instead of its length, so every P2 bar equals its P1 bar. Output for divisions-4 sets is unchanged (checked on all archived sets; LoCBM archives predate the accompaniment-aware placement).

## 2026-11-01 (Clean the Play: benchmark must be a single line)
### Changed
- `clean_the_play/align_lib.py`: `parse_score` stops with a clear message when a benchmark bar has stacked notes (`<chord/>`); test added.

## 2026-10-29 (Clean the Play: scripts moved into the repo; no data touched)
### Added
- `py scripts/clean_the_play/` (`run.py`, `transcribe.py`, `align_lib.py`, `markers.py`, `notes_lib.py`, `report.py`): melody-anchored transcription of live piano MIDI against one benchmark `.mxl`; one `<stem>_transcribed.mxl` per MIDI file plus `<benchmark>_transcription_report.md` in the data folder. Meter, pickup bars and key-aware spelling come from the benchmark; MIDI 96+ markers split takes; pauses, re-struck held notes, bar-line carry and slot shifting place accompaniment (rules in the project's `clean_the_play_brief.md`). Moved here from the project folder, where it was developed and committed separately (the project folder keeps no scripts).
- `pa/paths.py`: `CLEAN_THE_PLAY` (the project's `working files` folder; top level only, subfolders are archives and never read).
- `tests/test_clean_the_play.py` (9 tests, synthetic inputs); `mido` added to `requirements.txt`.

