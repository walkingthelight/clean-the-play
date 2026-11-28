#!/usr/bin/env python3
"""
NEEDS ADAPTATION (2026-11-28): Clean the Play now writes a STACK, not a linear take-after-take score: part P1 is the benchmark once, then
one single-treble-staff part per take ("Take N") and "Scrap N" parts, all bar for bar with the benchmark; no take-marker bars. The bar count here (`<measure ` // 2 - 2 x take markers) assumes two parts and marker bars; a stack has one part per take, each as long as the benchmark, so count notated bars per Take part instead and make the take, not the file, the unit being ranked.
Adapt this script before it is next used.
On-demand post-process: move the best transcription of each song into _transcripts/_best.

Not part of the Clean the Play run. Usage: python3 best_transcripts.py [--list] [--transcripts DIR] [--log FILE]

Every .mxl in the transcripts folder (top level) and in _best is grouped by song, taken from the benchmark named in
the processing log (old '<play>_transcribed.mxl' and new '<song name> <YYMMDD>.mxl' names alike; benchmark names like "There Are Worse Things I Could Do (benchmark).mxl" and "there-are-worse-things-i-could-do_benchmark.mxl"
are the same song). Quality is the share of bars skipped, counted from the SKIPPED labels in the file itself, less a length
bonus: score = skip rate - LENGTH_WEIGHT * log2(bars / 32), lowest wins. Each doubling of length offsets 5 points of skip
rate, so a long take loses to a short one only when it is really worse. Ties go to the transcription with more bars, then to
the later file name. The winner is moved into DIR/_best; a file in _best that is no longer its song's winner is moved back to DIR.
Flags: a winner with no skipped bars that has fewer than half the bars of the song's longest transcription is marked SHORT (it is
still moved, since a complete short take is real, but check it); a song whose best take still has over 40% skipped is a bad run
and nothing is moved for it. --list only prints the choice. A transcript with no log row is listed and left out.

Project: Clean the Play (melody-anchored MIDI transcription)
Status: active
Needs: stdlib only; paths
"""
import math
import os
import shutil
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paths  # noqa: E402
import ledger  # noqa: E402


song_key = ledger.song_key


def count_bars(path):
    """(skipped bars, bars) of a transcription, read from the file. The two marker bars between takes are not bars."""
    with zipfile.ZipFile(path) as z:
        xml = z.read([n for n in z.namelist() if n.endswith('.musicxml')][0]).decode('utf-8')
    return xml.count('SKIPPED'), xml.count('<measure ') // 2 - 2 * xml.count('>take marker<')      # two parts, same bar count


BAD_ABOVE = 0.40          # a song whose best take skips more than this share has no usable transcription
SHORT_BELOW = 0.5         # a zero-skip winner with fewer than this share of the song's longest take is flagged


LENGTH_WEIGHT = 0.05      # skip-rate points a take earns per doubling of its length (reference length: 32 bars)


def rank_key(t):
    f, s, b = t
    score = s / b - LENGTH_WEIGHT * math.log2(b / 32) if b else 1.0
    return (score, -b, [-ord(c) for c in f])


def choose(transcripts_dir, log_rows):
    """Returns (best {song key: (file, skipped, bars)}, not_in_log [files], all {song key: [(file, skipped, bars)]})."""
    song_of = {r['Output']: song_key(r['Benchmark']) for r in log_rows if r['Output'] and r['Benchmark']}
    groups, not_in_log = {}, []
    best_dir = os.path.join(transcripts_dir, '_best')
    for folder in (transcripts_dir, best_dir):
        for f in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
            p = os.path.join(folder, f)
            if not (os.path.isfile(p) and f.lower().endswith('.mxl')) or f.startswith('.'):
                continue
            if f not in song_of:
                not_in_log.append(f)
                continue
            s, b = count_bars(p)
            groups.setdefault(song_of[f], []).append((f, s, b))
    best = {k: sorted(v, key=rank_key)[0] for k, v in groups.items()}
    return best, not_in_log, groups


def flags(best, groups):
    """{song key: 'SHORT' | 'BAD'} for winners that need a look."""
    out = {}
    for k, (f, s, b) in best.items():
        if b and s / b > BAD_ABOVE:
            out[k] = 'BAD'
        elif s == 0 and len(groups[k]) > 1 and b < SHORT_BELOW * max(t[2] for t in groups[k]):
            out[k] = 'SHORT'
    return out


def main():
    args = sys.argv[1:]
    list_only = '--list' in args
    args = [a for a in args if a != '--list']
    tdir, log = str(paths.CLEAN_THE_PLAY_TRANSCRIPTS), str(paths.CLEAN_THE_PLAY_LOG)
    for flag in ('--transcripts', '--log'):
        if flag in args:
            k = args.index(flag)
            val = args[k + 1] if k + 1 < len(args) else sys.exit(f"{flag} needs a value")
            del args[k:k + 2]
            if flag == '--transcripts':
                tdir = val
            else:
                log = val
    best_dir = os.path.join(tdir, '_best')
    best, not_in_log, groups = choose(tdir, ledger.read_log(log))
    flagged = flags(best, groups)
    have = set(os.listdir(best_dir)) if os.path.isdir(best_dir) else set()
    keep = {f for k, (f, _, _) in best.items() if flagged.get(k) != 'BAD'}
    print(f"{len(best)} songs, {sum(len(v) for v in groups.values())} transcriptions")
    for key in sorted(best):
        f, s, b = best[key]
        note = {'SHORT': '   <-- SHORT: no skipped bars but under half the longest take (%d bars)' % max(t[2] for t in groups[key]),
                'BAD': '   <-- BAD: best take is over 40% skipped; not moved'}.get(flagged.get(key), '')
        print(f"  {key}: {f} ({s} of {b} bars skipped, {100 * s / b:.0f}%; best of {len(groups[key])}){note}")
    for f in not_in_log:
        print(f"  not in the log, left out: {f}")
    if not list_only:
        os.makedirs(best_dir, exist_ok=True)
        for f in sorted(keep - have):
            shutil.move(os.path.join(tdir, f), os.path.join(best_dir, f))
        for f in sorted(have - keep):
            if f in {n for v in groups.values() for n, _, _ in v}:
                shutil.move(os.path.join(best_dir, f), os.path.join(tdir, f))
                print(f"  no longer the best of its song, moved back to {tdir}: {f}")
    print(("would keep" if list_only else "now in") + f" {best_dir}: {len(keep)} file(s)")


if __name__ == '__main__':
    main()
