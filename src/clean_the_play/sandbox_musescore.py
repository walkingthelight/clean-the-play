"""MuseScore for a run inside a sandbox that lets no program be started.

Such a sandbox's runner does the MuseScore work itself, outside. The script writes a request, `<n>.request.json`, into
$TMPDIR/musescore/ and waits for `<n>.result.json`:

    {"jobs": [{"type": "mp3", "in": "a.mscz", "out": "a.mp3"}]}

The runner takes only plain file names in the script's current folder, so each file is copied there under a name made up
here and removed afterwards. No song name is put in a request.
"""
import json
import os
import secrets
import shutil
import sys
import time
from pathlib import Path

from . import mxl_io

JOBS = 20            # the most the runner takes in one request
SECONDS = 960        # the runner's own limit for one job is 900
KINDS = {'.mscz': ('mscz', '.mscz'), '.mxl': ('musicxml', '.musicxml'), '.musicxml': ('musicxml', '.musicxml'),
         '.mp3': ('mp3', '.mp3')}   # target ending: (job type, ending the runner writes)


def box():
    """The request folder, or None outside such a sandbox: there HOME is the temporary folder, and it holds musescore/."""
    tmp = os.environ.get('TMPDIR')
    if not tmp or os.environ.get('HOME') != tmp:
        return None
    folder = Path(tmp) / 'musescore'
    return folder if folder.is_dir() else None


def convert(jobs):
    """Make each (source, target). Returns the set of targets made, as Paths; one that could not be made keeps its old
    file."""
    jobs = [(Path(a), Path(b)) for a, b in jobs]
    jobs = [(a, b) for a, b in jobs if a.is_file()]
    done = set()
    for at in range(0, len(jobs), JOBS):
        group = jobs[at:at + JOBS]
        made = _ask(group)
        if made is None and len(group) > 1:     # one bad score fails the whole request: ask for each on its own
            made = set().union(*(_ask([job]) or set() for job in group))
        done |= made or set()
    return done


def _ask(group):
    """One request. -> the targets made, or None when the runner refused it."""
    tag = 'ctp-' + secrets.token_hex(4)
    files = [(source, Path(f"{tag}-{i}-in{source.suffix.lower()}"), Path(f"{tag}-{i}-out{KINDS[target.suffix.lower()][1]}"),
              target) for i, (source, target) in enumerate(group)]
    try:
        for source, given, _, _ in files:
            shutil.copyfile(source, given)
        answer = _request([{'type': KINDS[target.suffix.lower()][0], 'in': given.name, 'out': out.name}
                           for _, given, out, target in files])
        if not answer.get('ok'):
            print(f"  MuseScore: {answer.get('why')}", file=sys.stderr)
            return None
        done = set()
        for _, _, out, target in files:
            if not out.is_file():
                continue
            if target.suffix.lower() == '.mxl':     # the runner writes plain MusicXML
                mxl_io.pack(str(target), target.stem, out.read_text(encoding='utf-8'))
            else:
                shutil.move(out, target)
            done.add(target)
        return done
    finally:
        for _, given, out, _ in files:
            given.unlink(missing_ok=True)
            out.unlink(missing_ok=True)


def _request(jobs):
    folder = box()
    number = next(n for n in range(1000)
                  if not any((folder / f"{n}.{kind}.json").exists() for kind in ('request', 'result')))
    written = folder / f"{number}.tmp"
    written.write_text(json.dumps({'jobs': jobs}))
    written.rename(folder / f"{number}.request.json")
    result, until = folder / f"{number}.result.json", time.monotonic() + SECONDS * len(jobs)
    while not result.exists():
        if time.monotonic() > until:
            raise SystemExit("MuseScore's runner did not answer")
        time.sleep(0.1)
    return json.loads(result.read_text())
