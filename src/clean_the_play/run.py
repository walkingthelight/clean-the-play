#!/usr/bin/env python3
"""Folder-driven runner.

Usage: python3 -m clean_the_play.run [--list] [FOLDER]         (default: paths.CLEAN_THE_PLAY)
       python3 -m clean_the_play.run --batch [--list] [FOLDER] [--out OUT] [--reports DIR]
          (defaults: FOLDER paths.CLEAN_THE_PLAY_BATCH; OUT paths.CLEAN_THE_PLAY_PROJECT; DIR paths.CLEAN_THE_PLAY_REPORTS,
           or OUT when --out is given)

Pending (the normal way): python3 -m clean_the_play.run --pending [--list] [--matches FILE] [PLAYS [BENCHMARKS]] [--out OUT] [--dedupes DIR] [--reports DIR] [--archive DIR] [--log FILE]
       python3 -m clean_the_play.run --suggest [PLAYS [BENCHMARKS]]
       python3 -m clean_the_play.run --regenerate [--list] [SONG ...] [--out OUT] [--dedupes DIR] [--reports DIR]
  --list, in any mode, only shows what would be done and writes nothing.
  --regenerate transcribes the plays already filed in working files/_plays again (all songs, or the ones named) against the benchmarks as
  they are now and replaces their transcripts, dedupes and reports. The plays are the only thing kept; everything after them can be made again.
  With --list it only shows what would be redone and writes nothing.
  With --matches FILE (a JSON {play file: benchmark file}, made before the run: paths.CLEAN_THE_PLAY_MATCHES), only the plays
  listed are jobs, each against the benchmark it is matched to, whatever the files are called; the file is checked first and a
  single wrong entry refuses the run. Plays not listed stay in PLAYS. A filed play is named after its benchmark's song. --suggest
  ranks the benchmarks for each play (to help write the matches file) and changes nothing.
  Without --matches, every play in PLAYS (default working files/_to_be_processed) is a job. Each is paired by name (case, punctuation
  and a trailing _play[N] ignored: 'Slow,-low-tide.mid' pairs with slow_low_tide_benchmark.mscz) with
  <song>_benchmark.mscz (or .mxl) in BENCHMARKS (default working files/_benchmarks, where benchmarks stay), transcribed, and written to OUT (default working
  files/_transcripts). A transcribed play is renamed '<song name> <YYMMDD>.mid', the date being the file's creation date
  (a second play of one song on one day takes _2, _3; nothing in ARCHIVE is overwritten), moved to ARCHIVE (default working
  files/_plays), and gets a row in the processing log (paths.CLEAN_THE_PLAY_LOG), which is a record only and does not
  decide what runs. The transcription carries the same name: '<song name> <YYMMDD>.mxl'. Each transcription also gets its deduplicated version, '<song name> <YYMMDD> dedup.mxl', in DEDUPES (default paths.CLEAN_THE_PLAY_DEDUPES; OUT when --out is given); see dedupe_takes.py. Plays with no benchmark yet
  stay in PLAYS under their own names and nothing is written for them. --list shows the jobs and the names they will get. The report, <benchmark stem>_transcription_report.md,
  covers the plays of that run and replaces the one before; --regenerate makes one that covers every play.

A benchmark may be a MuseScore file (.mscz, the usual case) or MusicXML (.mxl). An .mscz is converted to .mxl with MuseScore 4 (bench_convert.py,
once per version of the file, cached in paths.CLEAN_THE_PLAY_CACHE); the .mscz is only read. When x_benchmark.mscz and x_benchmark.mxl both exist, the .mscz is used.
The benchmark must already be unrolled: repeat signs, endings, D.C./D.S./Coda jumps are refused (align_lib.refuse_if_rolled); unroll by hand in MuseScore.
A piano benchmark (two staves) is read from its top staff only; the lower staff is ignored and does not appear in the output (align_lib.top_staff_only).

Every transcription is finished by extend_notes (a chord rounded down to the benchmark note, with a long enough rest after it, is
lengthened to match; see that script for what is left alone); the run prints how many chords it lengthened.

Single set: FOLDER's top level holds exactly one benchmark (.mscz or .mxl) and any number of .mid/.midi takes. Subfolders
are archives of finished work and are never read. Writes, into FOLDER:
  <midi stem>_transcribed.mxl           one per MIDI file: the benchmark, then one single-treble-staff part per take ("Take N") and
                                        "Scrap" parts for restarts, all bar for bar under the benchmark (see transcribe.assign_staves), and a
                                        "Unique" part for what was played outside the melody (margins.py)
  <benchmark stem>_transcription_report.md      (in FOLDER/_reports when that folder exists)

Batch: FOLDER holds several sets named <song>_benchmark.mscz (or .mxl) with <song>_play.mid (or <song>_play2.mid, ...).
Every file must pair up; if anything is unmatched the run stops before processing anything. Each song is run
on its own; the transcriptions go to OUT, the reports to DIR, nothing is written into FOLDER.
"""
import datetime
import os
import re
import shutil
import sys
import tempfile

from . import paths
from .align_lib import parse_score
from . import bench_convert
from .transcribe import analyse_file, assign_staves, build_instances, build_stack_score
from .extend_notes import process_score as extend_chords
from . import dedupe_takes
from .report import make_report, quality
from . import ledger
from . import margins, mxl_io


def discover(folder):
    files = [f for f in sorted(os.listdir(folder)) if os.path.isfile(os.path.join(folder, f)) and not f.startswith('.')]
    mxls = ledger.pick_benchmarks([f for f in files if f.lower().endswith(ledger.BENCH_EXTS) and not f.endswith('_transcribed.mxl')])
    mids = [f for f in files if f.lower().endswith(('.mid', '.midi'))]
    if len(mxls) != 1:
        sys.exit(f"Expected exactly one benchmark (.mscz or .mxl) in {folder}, found {len(mxls)}: {mxls}")
    if not mids:
        sys.exit(f"No .mid/.midi files in {folder}")
    return mxls[0], mids


def discover_batch(folder):
    """Pair <song>_benchmark.mxl with <song>_play[N].mid. Returns ([(bench, [mids])], problems)."""
    files = [f for f in sorted(os.listdir(folder)) if os.path.isfile(os.path.join(folder, f)) and not f.startswith('.')]
    mxls = ledger.pick_benchmarks([f for f in files if f.lower().endswith(ledger.BENCH_EXTS) and not f.endswith('_transcribed.mxl')])
    mids = [f for f in files if f.lower().endswith(('.mid', '.midi'))]
    problems, sets, used = [], [], set()
    for b in mxls:
        stem = os.path.splitext(b)[0]
        if not stem.endswith('_benchmark'):
            problems.append(f"{b}: benchmark name must end in _benchmark.mscz (or .mxl)")
            continue
        prefix = stem[:-len('_benchmark')]
        pat = re.compile(re.escape(prefix) + ledger.PLAY_SUFFIX + '$', re.IGNORECASE)    # case-insensitive, as macOS filenames are
        mine = [m for m in mids if pat.match(os.path.splitext(m)[0])]
        if not mine:
            problems.append(f"{b}: no matching {prefix}_play.mid")
            continue
        used.update(mine)
        sets.append((b, mine))
    for m in mids:
        if m not in used:
            problems.append(f"{m}: no matching benchmark (<song>_benchmark.mscz or .mxl with the same <song>)")
    return sets, problems


def print_sets(sets):
    for bench, mids in sets:
        print(f"  {bench}:")
        for m in mids:
            print(f"      {m}")


def process_set(folder, bench, mids, out_dir, report_dir=None):
    process_paths(os.path.join(folder, bench), [os.path.join(folder, m) for m in mids], out_dir, report_dir)


def process_paths(bench_path, play_paths, out_dir, report_dir=None, report_path=None, stems=None, extend=True, dedupe_dir=None):
    """Transcribe each play against one benchmark. Returns one dict per play (name, bars, skipped, output)
    and writes the report to report_path (default <report_dir>/<benchmark stem>_transcription_report.md).
    stems, if given, maps a play path to the name (without extension) its outputs and report entries carry.
    extend (default on): chords rounded down to the benchmark note are lengthened before the file is written (extend_notes.py).
    Every transcription is followed by its deduplicated version, '<name> dedup.mxl' in dedupe_dir (default: out_dir; dedupe_takes.py);
    a dedupe that fails is reported and does not undo the transcription."""
    report_dir = report_dir or out_dir
    bstem = os.path.splitext(os.path.basename(bench_path))[0]
    results, stats = [], []
    readable = bench_convert.resolve([bench_path])[bench_path]       # an .mscz is converted (or taken from the cache) first
    root, part, measures, flat, fim, info = parse_score(mxl_io.read_root(readable))
    title = root.find('work/work-title')
    title = title.text if title is not None else bstem
    for mp in play_paths:
        mf = os.path.basename(mp)
        stem = os.path.splitext((stems or {}).get(mp, mf))[0]
        off, As, flog = analyse_file(mp, flat, fim)
        log, per_take = list(flog), []
        for ti, A in enumerate(As, 1):
            ins, stray = build_instances(A, flat, measures)
            per_take.append((ti, ins))
            log.extend(A['log'] + stray)
        staves, slog = assign_staves(per_take)        # one staff per take; restarts to Scrap staves; stretches under 6 bars dropped
        log.extend(slog)
        insts = [x for st in staves for x in st['bars'].values()]
        results.append(dict(stem=stem, insts=insts, staves=staves, off=off, log=log))
        if not insts:
            print(f"{stem}: nothing aligned; no output written")
            stats.append(dict(play=mf, bars=0, skipped=0, output=""))
            continue
        sc = build_stack_score(measures, staves, f"{title} - {stem} (live transcription)", info)
        n_ext = len(extend_chords(sc)[0]) if extend else 0
        outside = margins.add(sc, margins.collect(As, staves, flat, measures), measures, info)      # last: the staves above are finished
        results[-1]['outside'] = outside
        out_stem = stem if stems else f"{stem}_transcribed"    # a run that renames its plays names its outputs the same way
        mxl_io.write_mxl(sc, os.path.join(out_dir, f"{out_stem}.mxl"), out_stem)
        dd = ""
        try:
            os.makedirs(dedupe_dir or out_dir, exist_ok=True)
            dd_path, dd_st = dedupe_takes.dedupe_score(sc, dedupe_dir or out_dir, out_stem)
            dd = os.path.basename(dd_path)
            print(f"  dedup: {dd}: {dd_st['common_chords']} common chords, {dd_st['unique_notes']} unique notes on {dd_st['unique_staves']} staff/staves")
        except (SystemExit, Exception) as e:      # the transcription is already written; a failed dedupe never undoes it
            print(f"  dedup not written: {e}")
        n_ok = sum(1 for x in insts if x['ok'])
        print(f"{stem}: {len(insts)} bars out, {n_ok} notated, {len(insts) - n_ok} skipped, {len(staves)} staff/staves, {n_ext} chords lengthened, "
              f"{sum(outside.values())} notes from outside the melody on the Unique staff")
        stats.append(dict(play=mf, bars=len(insts), skipped=len(insts) - n_ok, output=f"{out_stem}.mxl"))
    rep = report_path or os.path.join(report_dir, f"{bstem}_transcription_report.md")
    with open(rep, 'w') as f:
        f.write(make_report(bstem, measures, results))
    print("report:", rep)
    return stats


def report_file(report_dir, bench_file):
    """<benchmark stem>_transcription_report.md. Each run replaces the last one's report."""
    return os.path.join(report_dir, f"{os.path.splitext(bench_file)[0]}_transcription_report.md")


def file_play(play_path, archive_dir, name):
    """Move a transcribed play into archive_dir under its final name; refuses to overwrite."""
    dest = os.path.join(archive_dir, name)
    if os.path.exists(dest):
        raise FileExistsError(dest)
    shutil.move(play_path, dest)
    return name


def run_pending(list_only, out_dir, report_dir, log_path, plays_dir, benchmarks_dir, archive_dir, matches_path=None, dedupe_dir=None):
    rows = ledger.read_log(log_path)
    song_of = None
    if matches_path:      # the pairs were made beforehand; the file is checked whole before anything runs
        todo = ledger.read_matches(matches_path, plays_dir, benchmarks_dir)
        listed = {p for v in todo.values() for p in v}
        waiting = [(f, "an entry in the matches file") for f in ledger._listed(plays_dir, ('.mid', '.midi')) if f not in listed]
        misnamed = []
        song_of = {os.path.join(plays_dir, p): ledger.song_key(b) for b, v in todo.items() for p in v}
    else:
        # every play waiting in plays_dir is a job; the log is a record, not the to-do list
        todo, waiting, misnamed, changed = ledger.find_pending(plays_dir, benchmarks_dir, [])
        song_of = {os.path.join(plays_dir, p): ledger.song_key(b) for b, v in todo.items() for p in v}   # filed under the benchmark's song name
    n = sum(len(v) for v in todo.values())
    print(f"log: {log_path} ({len(rows)} play(s) recorded)")
    print(f"to process: {n} play(s) across {len(todo)} benchmark(s)" + (f" (matches: {matches_path})" if matches_path else ""))
    new_name = ledger.final_names([os.path.join(plays_dir, p) for v in todo.values() for p in v], archive_dir, song_of)
    for b, plays in sorted(todo.items()):
        print(f"  {b}:")
        for p in plays:
            print(f"      {p}  ->  {new_name[os.path.join(plays_dir, p)]}")
    for play, need in waiting:
        print(f"  waiting for a benchmark: {play} (needs {need}{'' if matches_path else ' in ' + str(benchmarks_dir)})")
    for play in misnamed:
        print(f"  no usable name, so not paired: {play}")
    if list_only or not todo:
        return
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(report_dir, exist_ok=True)
    os.makedirs(archive_dir, exist_ok=True)
    bench_convert.resolve([os.path.join(benchmarks_dir, b) for b in todo], strict=False)    # all .mscz benchmarks in one MuseScore launch
    print(f"outputs to {out_dir}\ndedupes to {dedupe_dir or out_dir}\nreports to {report_dir}\nplays filed to {archive_dir}")
    now = datetime.datetime.now()
    bad_runs = []
    for i, (bench, plays) in enumerate(sorted(todo.items()), 1):
        print(f"\n[{i}/{len(todo)}] {bench}")
        rep = report_file(report_dir, bench)
        try:
            paths_ = [os.path.join(plays_dir, p) for p in plays]
            stats = process_paths(os.path.join(benchmarks_dir, bench), paths_, out_dir, report_dir, report_path=rep,
                                  stems={p: new_name[p] for p in paths_}, dedupe_dir=dedupe_dir)
        except (SystemExit, Exception) as e:      # a refused benchmark, or anything else, stops that song only; its plays stay pending
            print(f"  not processed (plays stay in {plays_dir}): {why(e)}")
            continue
        log_rows = []
        for st in stats:
            src = os.path.join(plays_dir, st['play'])
            sha = ledger.play_sha(src)
            filed = file_play(src, archive_dir, new_name[src])
            q = quality(st['skipped'], st['bars'])
            flagged = q.endswith("bad") or q == "no bars"          # over 40% skipped, or nothing aligned: a loss
            if flagged:
                bad_runs.append(f"{filed}: {q}")
                print(f"  FLAG bad run: {filed} ({q})")
            log_rows.append({"Processed": now.strftime('%Y-%m-%d %H:%M'), "Play": filed, "Benchmark": bench,
                             "Bars out": st['bars'], "Skipped": st['skipped'], "Output": st['output'] or "(none)",
                             "Report": os.path.basename(rep), "SHA": sha,
                             "Note": "; ".join(x for x in ([f"was {st['play']}"] if filed != st['play'] else []) + ([f"BAD RUN, {q}"] if flagged else []))})
        ledger.append_rows(log_path, log_rows)
    if bad_runs:
        print("\nBAD RUNS (over 40% skipped, usually an unusable play, not a tool fault):\n  " + "\n  ".join(bad_runs))


def why(e):
    """An error in one line: a refusal's own words, anything else with its type."""
    return str(e) if isinstance(e, SystemExit) else f"{type(e).__name__}: {e}"


def put_in_place(made, dest):
    """Copy a finished file over `dest` in one step, so `dest` is never half written. An .mxl with the same score as `dest` is left alone."""
    if made.endswith('.mxl') and os.path.exists(dest):
        try:
            if mxl_io.read_member(made) == mxl_io.read_member(dest):
                return
        except Exception:                       # the old file cannot be read: replace it
            pass
    part = f"{dest}.part"
    shutil.copyfile(made, part)
    os.replace(part, dest)


def regenerate(plays_dir, benchmarks_dir, out_dir, dedupe_dir, report_dir, songs=(), list_only=False):
    """Transcribe the filed plays again, each against its song's benchmark as it is now, replacing the transcripts, dedupes and reports.
    songs: only these (default all). The plays are only read and the log is not touched. A transcript kept in out_dir/_best stays there.
    A play in which nothing aligns any more loses its old transcript and dedupe. A song is made in a scratch folder first and put in place
    only when all of it is done, so one that fails keeps everything it had and the next song goes on. Returns the names of the songs that could not be done.
    list_only: print the songs and plays that would be redone, then stop; nothing is converted or written."""
    benches = {ledger.song_key(b): b for b in ledger.pick_benchmarks(ledger._listed(benchmarks_dir, ledger.BENCH_EXTS))}
    by_song = {}
    for f in ledger._listed(plays_dir, ('.mid', '.midi')):
        m = re.match(r'(.+) \d{6}(?:_\d+)?\.midi?$', f, re.IGNORECASE)
        if m:
            by_song.setdefault(ledger.song_key(m.group(1)), []).append(f)
    unknown = set(songs) - set(by_song)
    if unknown:
        sys.exit(f"no plays for: {', '.join(sorted(unknown))}")
    by_song = {s: v for s, v in by_song.items() if not songs or s in songs}
    if list_only:
        redo = [v for s, v in by_song.items() if s in benches]
        print(f"would regenerate {sum(map(len, redo))} play(s) of {len(redo)} song(s); nothing is written")
        for song, plays in sorted(by_song.items()):
            print(f"  {song}: " + (benches[song] if song in benches else "no benchmark, its old transcripts would stay"))
            for p in plays:
                print(f"      {p}")
        return []
    for d in (out_dir, dedupe_dir, report_dir):
        os.makedirs(d, exist_ok=True)
    readable = bench_convert.resolve([os.path.join(benchmarks_dir, benches[s]) for s in by_song if s in benches], strict=False)
    failed = []
    for i, (song, plays) in enumerate(sorted(by_song.items()), 1):
        print(f"\n[{i}/{len(by_song)}] {song}: {len(plays)} play(s)")
        bench = os.path.join(benchmarks_dir, benches[song]) if song in benches else None
        if bench not in readable:
            print("  not regenerated: " + ("MuseScore could not read its benchmark" if bench else "no benchmark") + "; its old transcripts stay")
            failed.append(song)
            continue
        src = [os.path.join(plays_dir, p) for p in plays]
        with tempfile.TemporaryDirectory() as tmp:
            made, rep = os.path.join(tmp, 'made'), report_file(report_dir, benches[song])
            os.makedirs(made)
            try:
                stats = process_paths(bench, src, made, tmp, report_path=os.path.join(tmp, os.path.basename(rep)), stems=dict(zip(src, plays)), dedupe_dir=made)
            except (SystemExit, Exception) as e:
                print(f"  not regenerated: {why(e)}; its old transcripts stay")
                failed.append(song)
                continue
            for st in stats:
                stem = os.path.splitext(st['play'])[0]
                new, best, dedup = os.path.join(out_dir, f"{stem}.mxl"), os.path.join(out_dir, '_best', f"{stem}.mxl"), os.path.join(dedupe_dir, f"{stem} dedup.mxl")
                if not st['output']:
                    for old in (new, best, dedup):
                        if os.path.exists(old):
                            os.remove(old)
                    continue
                put_in_place(os.path.join(made, f"{stem}.mxl"), best if os.path.exists(best) else new)
                if os.path.exists(os.path.join(made, f"{stem} dedup.mxl")):
                    put_in_place(os.path.join(made, f"{stem} dedup.mxl"), dedup)
            put_in_place(os.path.join(tmp, os.path.basename(rep)), rep)
    if failed:
        print(f"\nnot regenerated: {', '.join(failed)}")
    return failed


def main():
    args = sys.argv[1:]
    batch = '--batch' in args
    pending = '--pending' in args
    list_only = '--list' in args
    again = '--regenerate' in args
    out = reports = log = archive = matches = dedupes = None
    suggest = '--suggest' in args
    for flag in ('--out', '--reports', '--log', '--archive', '--matches', '--dedupes'):
        if flag in args:
            k = args.index(flag)
            val = args[k + 1] if k + 1 < len(args) else sys.exit(f"{flag} needs a folder")
            del args[k:k + 2]
            if flag == '--out':
                out = val
            elif flag == '--reports':
                reports = val
            elif flag == '--archive':
                archive = val
            elif flag == '--matches':
                matches = val
            elif flag == '--dedupes':
                dedupes = val
            else:
                log = val
    args = [a for a in args if a not in ('--batch', '--pending', '--list', '--suggest', '--regenerate')]
    if again:
        out_dir = os.path.abspath(out or str(paths.CLEAN_THE_PLAY_TRANSCRIPTS))
        failed = regenerate(str(paths.CLEAN_THE_PLAY_PLAYS), str(paths.CLEAN_THE_PLAY_BENCHMARKS), out_dir,
                            os.path.abspath(dedupes or (out_dir if out else str(paths.CLEAN_THE_PLAY_DEDUPES))),
                            os.path.abspath(reports or (out_dir if out else str(paths.CLEAN_THE_PLAY_REPORTS))), [ledger.song_key(a) for a in args], list_only)
        sys.exit(1 if failed else 0)
    if suggest:
        plays_dir = os.path.abspath(args[0] if args else str(paths.CLEAN_THE_PLAY_BATCH))
        bench_dir = os.path.abspath(args[1] if len(args) > 1 else str(paths.CLEAN_THE_PLAY_BENCHMARKS))
        for play, bench, score, why in ledger.suggest(plays_dir, bench_dir):
            print(f"{play}\n    -> {bench or '(none)'}  [{score:.2f}: {why}]")
        return
    if pending:
        out_dir = os.path.abspath(out or str(paths.CLEAN_THE_PLAY_TRANSCRIPTS))
        report_dir = os.path.abspath(reports or (out_dir if out else str(paths.CLEAN_THE_PLAY_REPORTS)))
        plays_dir = os.path.abspath(args[0] if args else str(paths.CLEAN_THE_PLAY_BATCH))
        archive_dir = os.path.abspath(archive or str(paths.CLEAN_THE_PLAY_PLAYS))
        dedupe_dir = os.path.abspath(dedupes or (out_dir if out else str(paths.CLEAN_THE_PLAY_DEDUPES)))
        bench_dir = os.path.abspath(args[1] if len(args) > 1 else str(paths.CLEAN_THE_PLAY_BENCHMARKS))
        run_pending(list_only, out_dir, report_dir, os.path.abspath(log or str(paths.CLEAN_THE_PLAY_LOG)),
                    plays_dir, bench_dir, archive_dir, os.path.abspath(matches) if matches else None, dedupe_dir)
        return
    if not batch:
        if out or reports or log or archive or matches or dedupes:
            sys.exit("--out, --reports, --log, --archive, --matches and --dedupes are for --batch / --pending runs; a single set writes into its own folder")
        folder = os.path.abspath(args[0] if args else str(paths.CLEAN_THE_PLAY))
        bench, mids = discover(folder)
        if list_only:
            print(f"would transcribe {len(mids)} take(s) in {folder}; nothing is written")
            print_sets([(bench, mids)])
            return
        reports = os.path.join(folder, '_reports')      # reports go to the _reports archive folder when there is one
        process_set(folder, bench, mids, folder, reports if os.path.isdir(reports) else folder)
        return
    folder = os.path.abspath(args[0] if args else str(paths.CLEAN_THE_PLAY_BATCH))
    out_dir = os.path.abspath(out or str(paths.CLEAN_THE_PLAY_PROJECT))
    # reports: --reports, else the _reports folder; a run sent elsewhere with --out keeps its reports there too
    report_dir = os.path.abspath(reports or (out_dir if out else str(paths.CLEAN_THE_PLAY_REPORTS)))
    sets, problems = discover_batch(folder)
    if problems or not sets:
        sys.exit("Batch not run; fix these first:\n  " + "\n  ".join(problems or [f"no benchmarks found in {folder}"]))
    if list_only:
        print(f"would transcribe {len(sets)} song(s) from {folder}; nothing is written")
        print_sets(sets)
        return
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(report_dir, exist_ok=True)
    bench_convert.resolve([os.path.join(folder, b) for b, _ in sets], strict=False)    # all .mscz benchmarks in one MuseScore launch
    print(f"batch: {len(sets)} song(s) from {folder}\n       outputs to {out_dir}\n       reports to {report_dir}")
    for n, (bench, mids) in enumerate(sets, 1):
        print(f"\n[{n}/{len(sets)}] {bench}")
        try:
            process_set(folder, bench, mids, out_dir, report_dir)
        except (SystemExit, Exception) as e:     # a refused benchmark (stacked notes, odd divisions), or anything else, stops that song only
            print(f"  not processed: {why(e)}")


if __name__ == '__main__':
    main()
