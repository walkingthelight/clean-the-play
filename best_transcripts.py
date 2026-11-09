#!/usr/bin/env python3
"""On-demand post-process: move the best transcription of each song into _transcripts/_best.

Not part of the Clean the Play run. Usage: python3 "py scripts/clean_the_play/best_transcripts.py" [--list] [--transcripts DIR] [--log FILE]

Every *_transcribed.mxl in the transcripts folder (top level) and in _best is grouped by song, taken from the benchmark named in the
processing log (names like "There Are Worse Things I Could Do (benchmark).mxl" and "there-are-worse-things-i-could-do_benchmark.mxl"
are the same song). Quality is the number of skipped bars, counted from the SKIPPED labels in the file itself: fewest wins.
Ties go to the transcription with more bars, then to the later file name. The winner is moved into DIR/_best (a winner already
there stays). Files in _best that belong to a song with a different winner are listed, not removed.
--list only prints the choice. A transcript with no log row is listed and left out.

Project: Clean the Play (melody-anchored MIDI transcription)
Status: active
Needs: stdlib only; pa.paths
"""
import os
import re
import shutil
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pa import paths  # noqa: E402
import ledger  # noqa: E402


def song_key(benchmark_file):
    """'There Are Worse Things I Could Do (benchmark).mxl' and 'there-are-worse-things-i-could-do_benchmark.mxl' -> same key."""
    stem = os.path.splitext(benchmark_file)[0].lower()
    stem = re.sub(r'[\s_]*\(?benchmark\)?$', '', stem)
    return re.sub(r'[\s_-]+', '-', stem).strip('-')


def count_bars(path):
    """(skipped bars, bars) of a transcription, read from the file."""
    with zipfile.ZipFile(path) as z:
        xml = z.read([n for n in z.namelist() if n.endswith('.musicxml')][0]).decode('utf-8')
    return xml.count('SKIPPED'), xml.count('<measure ') // 2      # two parts, same bar count


def choose(transcripts_dir, log_rows):
    """Returns (best {song key: (file, skipped, bars)}, not_in_log [files], all {song key: [(file, skipped, bars)]})."""
    song_of = {r['Output']: song_key(r['Benchmark']) for r in log_rows if r['Output'] and r['Benchmark']}
    groups, not_in_log = {}, []
    best_dir = os.path.join(transcripts_dir, '_best')
    for folder in (transcripts_dir, best_dir):
        for f in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
            p = os.path.join(folder, f)
            if not (os.path.isfile(p) and f.lower().endswith('_transcribed.mxl')) or f.startswith('.'):
                continue
            if f not in song_of:
                not_in_log.append(f)
                continue
            s, b = count_bars(p)
            groups.setdefault(song_of[f], []).append((f, s, b))
    best = {k: sorted(v, key=lambda t: (t[1], -t[2], [-ord(c) for c in t[0]]))[0] for k, v in groups.items()}
    return best, not_in_log, groups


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
    have = set(os.listdir(best_dir)) if os.path.isdir(best_dir) else set()
    print(f"{len(best)} songs, {sum(len(v) for v in groups.values())} transcriptions")
    keep = {f for f, _, _ in best.values()}
    for key in sorted(best):
        f, s, b = best[key]
        print(f"  {key}: {f} ({s} of {b} bars skipped; best of {len(groups[key])})")
    for f in not_in_log:
        print(f"  not in the log, left out: {f}")
    if not list_only:
        os.makedirs(best_dir, exist_ok=True)
        for f in sorted(keep):
            if f not in have:
                shutil.move(os.path.join(tdir, f), os.path.join(best_dir, f))
    names = {f for v in groups.values() for f, _, _ in v}
    for f in sorted(have & names - keep):
        print(f"  in _best but no longer the best of its song (left in place): {f}")
    print(("would keep" if list_only else "now in") + f" {best_dir}: {len(keep)} file(s)")


if __name__ == '__main__':
    main()
