"""Processing log for Clean the Play: which play files have been transcribed, when, against which benchmark.

The log is one Markdown table (readable by a person, parsed by the runner). A play counts as processed when
a row has the same file name and the same content hash; a play whose name is in the log but whose content
changed is treated as new. Delete a row (by hand) to have that play run again.

Pending plays are the files in the plays folder that are not in the log. Each is paired with a benchmark in
the benchmarks folder by name: <song>[_play[N]].mid with <song>_benchmark.mscz or .mxl (loose_key: case, punctuation, spaces/_/- and a
_play suffix are ignored, so 'Slow,-low-tide.mid' pairs with slow_low_tide_benchmark.mscz; the .mscz is used when both exist). A play that has been run is filed as
'<song name> <YYMMDD>.mid' (the play's creation date).

Matches: a run may instead be driven by a matches file, {play file: benchmark file}, made before the run by a person (or by
an assistant that decides which pairs are high confidence and leaves the rest out). Then file names need not follow the
<song>_play / <song>_benchmark convention. read_matches checks the file and refuses the whole run if anything in it is wrong;
suggest ranks benchmarks for each play to help whoever writes the matches.
"""
import contextlib
import datetime
import difflib
import hashlib
import json
import os
import re
import shutil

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


def created_date(path, fmt='%Y%m%d'):
    """The file's creation date, YYYYMMDD unless fmt says otherwise (macOS birth time; the modified time where there is none)."""
    st = os.stat(path)
    t = getattr(st, 'st_birthtime', None) or st.st_mtime
    return datetime.datetime.fromtimestamp(t).strftime(fmt)


def final_names(play_paths, archive_dir, song_of=None):
    """{play path: new file name} '<song name> <YYMMDD>.mid' (the creation date) for each play, unique among themselves and
    among the files already in archive_dir (a second play of one song on one day takes _2, _3, in creation order).
    Plays not named <song>_play... are left out, unless song_of ({play path: song name}) says what song each one is."""
    def born(p):
        st = os.stat(p)
        return (getattr(st, 'st_birthtime', None) or st.st_mtime, os.path.basename(p))
    taken = {f.lower() for f in os.listdir(archive_dir)} if os.path.isdir(archive_dir) else set()
    names = {}
    for p in sorted(play_paths, key=born):
        base_name = os.path.basename(p)
        stem, ext = os.path.splitext(base_name)
        if song_of is not None:
            song = song_of[p]
        else:
            m = PLAY_RE.match(stem)
            if not m:
                continue
            song = m.group('song')
        base = f"{song} {created_date(p, '%y%m%d')}"
        n, cand = 1, f"{base}{ext.lower()}"
        while cand.lower() in taken:
            n += 1
            cand = f"{base}_{n}{ext.lower()}"
        taken.add(cand.lower())
        names[p] = cand
    return names


def song_key(file_name):
    """A song's name as a comparable key: 'The Tall Pines By The River (benchmark).mxl' and
    'the-tall-pines-by-the-river_benchmark.mxl' both give 'the-tall-pines-by-the-river'."""
    stem = os.path.splitext(os.path.basename(file_name))[0].lower()
    stem = re.sub(r'[\s_]*\(?benchmark\)?$', '', stem)
    return re.sub(r'[\s_-]+', '-', stem).strip('-')


def loose_key(name):
    """Key for pairing a play with a benchmark: case, punctuation and spacing are ignored, and a trailing _play[N] (with an
    optional date) or _benchmark / (benchmark) is dropped. 'Slow,-low-tide.mid' and 'slow_low_tide_benchmark.mscz' both give
    'slow-low-tide'; 'I’ll-Bake-bread-for-you' gives 'ill-bake-bread-for-you'. Exact after that normalisation, never a guess."""
    stem = os.path.splitext(os.path.basename(name))[0]
    stem = re.sub(PLAY_SUFFIX + '$', '', stem, flags=re.IGNORECASE)
    stem = re.sub(r'[\s_]*\(?benchmark\)?$', '', stem, flags=re.IGNORECASE)
    stem = re.sub(r"[\u2018\u2019'`]", '', stem.lower())
    return re.sub(r'[^0-9a-z]+', '-', stem).strip('-')


def play_key(play_file):
    """The song part of a play's name ('paper-boats-on-the_play7.mid' -> 'paper-boats-on-the'), as a key."""
    stem = os.path.splitext(os.path.basename(play_file))[0]
    m = PLAY_RE.match(stem)
    return song_key(m.group('song') if m else stem)


BENCH_EXTS = ('.mscz', '.mxl')     # a benchmark is a MuseScore file or MusicXML; .mscz is the usual one


def pick_benchmarks(files):
    """Of benchmark files, keep one per name: when `x_benchmark.mscz` and `x_benchmark.mxl` both exist the .mscz wins (it is the
    file edited in MuseScore; the .mxl beside it is an older export). Order is kept."""
    best = {}
    for f in files:
        stem, ext = os.path.splitext(f)
        k = stem.lower()
        if k not in best or (ext.lower() == '.mscz' and best[k].lower().endswith('.mxl')):
            best[k] = f
    return [f for f in files if f in best.values()]


def _listed(folder, exts):
    return sorted(f for f in os.listdir(folder) if os.path.isfile(os.path.join(folder, f)) and not f.startswith('.')
                  and f.lower().endswith(exts)) if os.path.isdir(folder) else []


def read_matches(path, plays_dir, benchmarks_dir):
    """Load a matches file ({play file: benchmark file}) and check it. Returns {benchmark: [plays]}. Raises SystemExit naming
    every problem (a play or benchmark that is not in its folder, a play listed twice) so that nothing runs on a bad file."""
    try:
        with open(path, encoding='utf-8') as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        raise SystemExit(f"matches file {path}: {e}")
    if not isinstance(data, dict):
        raise SystemExit(f"matches file {path}: expected {{play file: benchmark file}}")
    plays = set(_listed(plays_dir, ('.mid', '.midi')))
    benches = set(_listed(benchmarks_dir, BENCH_EXTS))      # a matches entry may name either file
    problems, todo = [], {}
    for play, bench in data.items():
        if play not in plays:
            problems.append(f"play not in {plays_dir}: {play}")
        if bench not in benches:
            problems.append(f"benchmark not in {benchmarks_dir}: {bench} (for {play})")
        if play in plays and bench in benches:
            todo.setdefault(bench, []).append(play)
    if problems:
        raise SystemExit("matches refused, nothing was run:\n  " + "\n  ".join(problems))
    return {b: sorted(v) for b, v in todo.items()}


def suggest(plays_dir, benchmarks_dir):
    """For each play in plays_dir: (play, best benchmark or None, score 0-1, why). A score of 1.0 means the song names are
    identical once normalised; 0.9 means one is the other plus whole words; below that is a spelling-level guess only."""
    benches = pick_benchmarks(_listed(benchmarks_dir, BENCH_EXTS))
    out = []
    for play in _listed(plays_dir, ('.mid', '.midi')):
        pk = play_key(play)
        best = (None, 0.0, "no benchmark")
        for b in benches:
            bk = song_key(b)
            if pk == bk:
                cand = (b, 1.0, "same name")
            elif bk.startswith(pk + '-') or pk.startswith(bk + '-'):
                cand = (b, 0.9, "one name is the other plus whole words")
            else:
                cand = (b, round(difflib.SequenceMatcher(None, pk, bk).ratio() * 0.85, 2), "similar spelling")
            if cand[1] > best[1]:
                best = cand
        out.append((play, *(best if best[1] >= 0.5 else (None, best[1], "no benchmark close"))))
    return out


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
    """Add rows to the log. The new log is written beside it and swapped in, so a crash leaves the old one whole."""
    path = os.path.realpath(path)          # a linked log stays a link
    if os.path.exists(path) and not os.access(path, os.W_OK):
        raise PermissionError(f"the log is read-only: {path}")
    with _one_writer(os.path.dirname(path)):
        if os.path.exists(path):
            new = False
            with open(path, 'rb') as f:
                text = f.read().decode('utf-8')
        else:
            new = True
            text = INTRO + "| " + " | ".join(COLUMNS) + " |\n" + "|" + "|".join("---" for _ in COLUMNS) + "|\n"
        tmp = f"{path}.{os.getpid()}.tmp"
        with open(tmp, 'w', encoding='utf-8', newline='') as f:
            f.write(text + "".join(_row_line(r) for r in rows))
            f.flush()
            os.fsync(f.fileno())
        if not new:
            shutil.copymode(path, tmp)
        os.replace(tmp, path)


@contextlib.contextmanager
def _one_writer(folder):
    """Hold a lock on the log's folder, so two runs never write the log at once. (No lock where there is no fcntl.)"""
    try:
        import fcntl
    except ImportError:
        yield
        return
    fd = os.open(folder or '.', os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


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
    misnamed  [play], not in the log and with no usable name (nothing left once punctuation is dropped)
    changed   [play], a name that is in the log but whose content is different (these are in todo/waiting too)
    """
    benches = {}
    dup = []
    for f in sorted(os.listdir(benchmarks_dir)) if os.path.isdir(benchmarks_dir) else []:
        stem, ext = os.path.splitext(f)
        if ext.lower() in BENCH_EXTS and not f.startswith('.') and stem.lower().endswith('_benchmark'):
            key = loose_key(f)
            if key in benches:
                dup.append(f)
                if ext.lower() != '.mscz':      # both .mscz and .mxl exist: the .mscz is used
                    continue
            benches[key] = f
    todo, waiting, misnamed, changed = {}, [], [], []
    plays = [f for f in sorted(os.listdir(plays_dir)) if os.path.isfile(os.path.join(plays_dir, f))
             and not f.startswith('.') and f.lower().endswith(('.mid', '.midi'))] if os.path.isdir(plays_dir) else []
    for f in plays:
        sha = play_sha(os.path.join(plays_dir, f))
        if is_processed(rows, f, sha):
            continue
        if any(r['Play'] == f for r in rows):
            changed.append(f)
        key = loose_key(f)
        if not key:
            misnamed.append(f)
            continue
        b = benches.get(key)
        if b is None:
            waiting.append((f, f"{key}_benchmark.mscz"))
        else:
            todo.setdefault(b, []).append(f)
    return todo, waiting, misnamed, changed
