"""Processing log for Clean the Play: which play files have been transcribed, when, against which benchmark.

The log is one Markdown table (readable by Carlos, parsed by the runner). A play counts as processed when
a row has the same file name and the same content hash; a play whose name is in the log but whose content
changed is treated as new. Delete a row (by hand) to have that play run again.

Pending plays are the files in the plays folder that are not in the log. Each is paired with a benchmark in
the benchmarks folder by name: <song>_play_<YYYYMMDD>.mid (the play date; older <song>_play[N].mid also works) with
<song>_benchmark.mxl (case ignored).

Project: Clean the Play (melody-anchored MIDI transcription)
Status: active
Needs: stdlib only
"""
import datetime
import hashlib
import os
import re

COLUMNS = ["Processed", "Play", "Benchmark", "Bars out", "Skipped", "Output", "Report", "SHA", "Note"]
INTRO = """# Clean the Play: processing log

One row per play file transcribed. The runner reads this to decide what is still to do (`run.py --pending`),
so keep it as a table. To run a play again, delete its row. Rows marked "backfilled" were rebuilt from file
dates when the log was started.

"""
PLAY_SUFFIX = r'_play\d*(_\d{8}(_\d+)?)?'      # _play, _play2, _play_20261108, _play_20261108_2
PLAY_RE = re.compile(r'^(?P<song>.+?)' + PLAY_SUFFIX + '$', re.IGNORECASE)


def play_sha(path):
    h = hashlib.sha1()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()[:10]


def created_date(path):
    """The file's creation date as YYYYMMDD (macOS birth time; the modified time where there is none)."""
    st = os.stat(path)
    t = getattr(st, 'st_birthtime', None) or st.st_mtime
    return datetime.datetime.fromtimestamp(t).strftime('%Y%m%d')


def final_names(play_paths, archive_dir):
    """{play path: new file name} <song>_play_<creation date>.mid for each play, unique among themselves and among
    the files already in archive_dir (a second play of one song on one day takes _2, _3, in creation order).
    Plays not named <song>_play... are left out."""
    def born(p):
        st = os.stat(p)
        return (getattr(st, 'st_birthtime', None) or st.st_mtime, os.path.basename(p))
    taken = {f.lower() for f in os.listdir(archive_dir)} if os.path.isdir(archive_dir) else set()
    names = {}
    for p in sorted(play_paths, key=born):
        base_name = os.path.basename(p)
        stem, ext = os.path.splitext(base_name)
        m = PLAY_RE.match(stem)
        if not m:
            continue
        base = f"{m.group('song')}_play_{created_date(p)}"
        n, cand = 1, f"{base}{ext.lower()}"
        while cand.lower() in taken:
            n += 1
            cand = f"{base}_{n}{ext.lower()}"
        taken.add(cand.lower())
        names[p] = cand
    return names


def _row_line(row):
    return "| " + " | ".join(str(row.get(c, "")) for c in COLUMNS) + " |\n"


def read_log(path):
    """Rows of the log as dicts keyed by COLUMNS; a missing file is an empty log."""
    if not os.path.exists(path):
        return []
    rows = []
    with open(path, encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line.startswith('|'):
                continue
            cells = [c.strip() for c in line.strip('|').split('|')]
            if cells[0] in ("Processed", "---") or set(cells[0]) <= set('-: '):
                continue
            cells += [''] * (len(COLUMNS) - len(cells))
            rows.append(dict(zip(COLUMNS, cells)))
    return rows


def append_rows(path, rows):
    new = not os.path.exists(path)
    with open(path, 'a', encoding='utf-8') as f:
        if new:
            f.write(INTRO)
            f.write("| " + " | ".join(COLUMNS) + " |\n")
            f.write("|" + "|".join("---" for _ in COLUMNS) + "|\n")
        for r in rows:
            f.write(_row_line(r))


def is_processed(rows, name, sha):
    """Same name and same content; a row with no hash (backfilled, file gone) matches by name alone."""
    for r in rows:
        if r['Play'] == name and (not r['SHA'] or r['SHA'] == sha):
            return True
    return False


def find_pending(plays_dir, benchmarks_dir, rows):
    """Returns (todo, waiting, misnamed, changed).
    todo      {benchmark file name: [play file names]}, plays not in the log that have a benchmark
    waiting   [(play, benchmark it would need)], plays not in the log with no benchmark yet
    misnamed  [play], not in the log and not named <song>_play_<YYYYMMDD>
    changed   [play], a name that is in the log but whose content is different (these are in todo/waiting too)
    """
    benches = {}
    dup = []
    for f in sorted(os.listdir(benchmarks_dir)) if os.path.isdir(benchmarks_dir) else []:
        stem, ext = os.path.splitext(f)
        if ext.lower() == '.mxl' and not f.startswith('.') and stem.lower().endswith('_benchmark'):
            key = stem[:-len('_benchmark')].lower()
            if key in benches:
                dup.append(f)
            benches.setdefault(key, f)
    todo, waiting, misnamed, changed = {}, [], [], []
    plays = [f for f in sorted(os.listdir(plays_dir)) if os.path.isfile(os.path.join(plays_dir, f))
             and not f.startswith('.') and f.lower().endswith(('.mid', '.midi'))] if os.path.isdir(plays_dir) else []
    for f in plays:
        sha = play_sha(os.path.join(plays_dir, f))
        if is_processed(rows, f, sha):
            continue
        if any(r['Play'] == f for r in rows):
            changed.append(f)
        m = PLAY_RE.match(os.path.splitext(f)[0])
        if not m:
            misnamed.append(f)
            continue
        song = m.group('song')
        b = benches.get(song.lower())
        if b is None:
            waiting.append((f, f"{song}_benchmark.mxl"))
        else:
            todo.setdefault(b, []).append(f)
    return todo, waiting, misnamed, changed
