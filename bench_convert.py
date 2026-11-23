#!/usr/bin/env python3
"""Turn MuseScore benchmarks (.mscz) into the compressed MusicXML (.mxl) the transcriber reads.

The transcriber only understands MusicXML. A benchmark may be given as `<song>_benchmark.mscz` (the normal case) or
`<song>_benchmark.mxl`; an .mxl is used as it is, an .mscz is converted with MuseScore 4's command line (one launch for any
number of files, job file `-j`, as mxl_to_mp3.py does) and the result is kept in a cache folder so each benchmark is converted
only once. The cache name carries a hash of the .mscz, so editing the benchmark in MuseScore makes the next run convert it
again; older conversions of the same file are removed. The source .mscz is only read; nothing is written next to it.

Usage: python3 bench_convert.py FILE.mscz [FILE.mscz ...]     (convert now and print where the .mxl is; normally run.py does it)

Project: Clean the Play (melody-anchored MIDI transcription)
Status: active
Needs: MuseScore 4 (/Applications/MuseScore 4.app); paths; stdlib only
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import paths  # noqa: E402

MSCORE = '/Applications/MuseScore 4.app/Contents/MacOS/mscore'


def _sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()[:12]


def cached_path(mscz, cache_dir):
    """Where the converted copy of this exact .mscz lives: <cache>/<stem>.<hash of the file>.mxl."""
    stem = os.path.splitext(os.path.basename(mscz))[0]
    return os.path.join(cache_dir, f"{stem}.{_sha(mscz)}.mxl")


def _run_musescore(jobs):
    """jobs: [(in, out)]. One MuseScore launch for all of them (MuseScore's own messages are discarded)."""
    if not os.path.exists(MSCORE):
        raise SystemExit(f"MuseScore 4 not found at {MSCORE}; it is needed to read .mscz benchmarks "
                         f"(or give the benchmark as .mxl)")
    with tempfile.TemporaryDirectory() as tmp:
        job_file = os.path.join(tmp, 'jobs.json')
        with open(job_file, 'w') as f:
            json.dump([{'in': a, 'out': b} for a, b in jobs], f)
        subprocess.run([MSCORE, '-j', job_file], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)


def resolve(bench_paths, cache_dir=None, strict=True):
    """Map each benchmark path to a path the transcriber can read: an .mxl maps to itself, an .mscz to its cached .mxl
    (converted now if needed; all missing ones in one MuseScore launch). Returns {benchmark path: .mxl path}.
    strict: a conversion that fails stops the run with a message naming the file; otherwise that file is left out of the result."""
    cache_dir = cache_dir or str(paths.CLEAN_THE_PLAY_CACHE)
    out, todo = {}, []
    for p in bench_paths:
        if p.lower().endswith('.mxl'):
            out[p] = p
        elif p.lower().endswith('.mscz'):
            c = cached_path(p, cache_dir)
            if os.path.exists(c):
                out[p] = c
            else:
                todo.append((p, c))
        else:
            raise SystemExit(f"benchmark must be .mscz or .mxl: {p}")
    if todo:
        os.makedirs(cache_dir, exist_ok=True)
        with tempfile.TemporaryDirectory() as tmp:
            jobs = [(p, os.path.join(tmp, f"{i}.mxl")) for i, (p, _) in enumerate(todo)]    # plain names: no odd characters for MuseScore
            _run_musescore(jobs)
            failed = []
            for (p, c), (_, made) in zip(todo, jobs):
                if os.path.exists(made) and os.path.getsize(made) > 0:
                    stem = os.path.splitext(os.path.basename(p))[0]
                    stale = re.compile(re.escape(stem) + r'\.[0-9a-f]{12}\.mxl$')
                    for old in os.listdir(cache_dir):                       # an earlier version of this benchmark
                        if stale.match(old):
                            os.remove(os.path.join(cache_dir, old))
                    shutil.move(made, c)
                    out[p] = c
                else:
                    failed.append(p)
        if failed and strict:
            raise SystemExit("MuseScore could not convert: " + ", ".join(os.path.basename(f) for f in failed))
    return out


def main():
    files = [os.path.abspath(a) for a in sys.argv[1:]]
    if not files:
        sys.exit(__doc__.split('\n\n')[1] if '\n\n' in __doc__ else "usage: bench_convert.py FILE.mscz ...")
    for src, mxl in resolve(files).items():
        print(f"{src}\n    -> {mxl}")


if __name__ == '__main__':
    main()
