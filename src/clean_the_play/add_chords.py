#!/usr/bin/env python3
"""Copy the chord symbols of a fuller MuseScore file into a copy of the benchmark.

Usage: ctp-add-chords --fuller DIR [SONG ...] [--pairs FILE] [--benchmarks DIR] [--out DIR] [--apply]
Without --apply nothing is written: it only reports. --benchmarks: default paths.CLEAN_THE_PLAY_BENCHMARKS; --out: default
"_benchmarks_with_chords" in the data folder. The benchmark and the fuller file are only read, and a file already in --out is left alone.

Pairs are made by name (ledger.loose_key: case, punctuation and "_benchmark" do not count); subfolders of --fuller are searched. No file, or
more than one, and the benchmark is listed and left. --pairs FILE (JSON, {benchmark file: path under --fuller}) says instead which score goes with
which benchmark; only those benchmarks are then done, and one wrong entry refuses the run. A file that cannot be read is listed too, also one that iCloud has not downloaded.
MuseScore only ever opens copies in a scratch folder, never a file in either folder.

Lining up. The melodies are compared bar by bar, at every starting bar and in every key; a fuller file with repeats is written out in playing
order first (or, for a benchmark that has repeats itself, both must have the same ones). It is clear only when exactly one placement has all of:
  * at least MIN_PERCENT of the bars with melody notes the same (same notes, same places, same lengths), the first and the last among them;
  * every bar as long as the one opposite it, the pickup included;
  * key signatures as far apart as the notes are.
Extra bars before and after the benchmark are allowed, extra bars in the middle are not.

A benchmark that has chords already never gets a second one at the same place: what is the same, what differs and what only the benchmark has
are listed, and its own stay. When it has at least as many as the fuller file, nothing is added.

Placing. A chord goes only into a bar that is the same in both files. Every other chord is listed with its bar and the reason. Roots and basses
move by the distance between the two key signatures, so a flat stays a flat; the rest of the symbol is copied as it is.

The copy is opened in MuseScore again before it is kept: the melody has to be the benchmark's and every chord where it was put.

Reading the chords (read_chords), lining up (match) and placing (place, put) are separate: another source only has to give a list of Chord.
"""
import copy
import json
import os
import re
import shutil
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from fractions import Fraction as Fr
from pathlib import Path

from . import ledger
from . import musescore as M
from . import mxl_io
from . import paths
from .unroll_benchmark import play_order, read_structure

MIN_PERCENT = 90
STEP = dict(C=0, D=2, E=4, F=5, G=7, A=9, B=11)
JUMPS = ('fwd', 'back', 'ending', 'dacapo', 'dalsegno')


# ----------------------------------------------------------------------------- the melody (MusicXML)
@dataclass
class Line:
    """One voice of one staff: for each bar a tuple of (position, MIDI pitch, length, held over from the bar before), in quarters."""
    part: int
    staff: str
    bars: list
    stacked: bool = False


@dataclass
class Tune:
    lines: list
    lengths: list                                       # [part][bar] in quarters
    keys: list                                          # [part][bar] fifths
    transposing: list                                   # [part]
    structure: list                                     # unroll_benchmark.read_structure
    numbers: list                                       # the printed bar numbers
    chords_at: list = field(default_factory=list, compare=False)      # [part] {(bar, position)}


def read_tune(root):
    lines, lengths, keys, transposing, chords_at = [], [], [], [], []
    parts = root.findall('part')
    for p, part in enumerate(parts):
        div, fifths = 1, 0
        lens, ks, at_chords, voices, moved = [], [], set(), {}, False
        measures = part.findall('measure')
        for b, m in enumerate(measures):
            t = end = last = Fr(0)
            key_here = None
            for e in m:
                if e.tag == 'attributes':
                    div = int(e.findtext('divisions') or div)
                    if e.findtext('key/fifths') is not None:
                        fifths = int(e.findtext('key/fifths'))
                        key_here = fifths if key_here is None else key_here
                    moved = moved or int(float(e.findtext('transpose/chromatic') or 0)) % 12 != 0
                elif e.tag == 'backup':
                    t -= Fr(int(e.findtext('duration')), div)
                elif e.tag == 'forward':
                    t += Fr(int(e.findtext('duration')), div)
                elif e.tag == 'harmony':
                    at_chords.add((b, t + Fr(int(e.findtext('offset') or 0), div)))
                elif e.tag == 'note' and e.find('grace') is None:
                    dur = Fr(int(e.findtext('duration')), div)
                    if e.find('chord') is None:
                        last, t = t, t + dur
                    if e.find('pitch') is not None and e.find('cue') is None:
                        midi = 12 * (int(e.findtext('pitch/octave')) + 1) + STEP[e.findtext('pitch/step')] + int(float(e.findtext('pitch/alter') or 0))
                        v = voices.setdefault((e.findtext('staff') or '1', e.findtext('voice') or '1'), defaultdict(list))
                        v[b].append((last, midi, dur, any(x.get('type') == 'stop' for x in e.findall('tie'))))
                end = max(end, t)
            lens.append(end)
            ks.append(fifths if key_here is None else key_here)
        for (staff, _), by_bar in sorted(voices.items()):
            line = Line(p, staff, [])
            for b in range(len(measures)):
                top = {}
                for n in by_bar[b]:
                    line.stacked = line.stacked or n[0] in top
                    if n[0] not in top or n[1] > top[n[0]][1]:
                        top[n[0]] = n
                out = []
                for pos, midi, dur, held in sorted(top.values()):
                    if held and out and out[-1][1] == midi and out[-1][0] + out[-1][2] == pos:
                        out[-1] = (out[-1][0], midi, out[-1][2] + dur, out[-1][3])       # one note written as two
                    else:
                        out.append((pos, midi, dur, held))
                line.bars.append(tuple(out))
            lines.append(line)
        lengths.append(lens)
        keys.append(ks)
        transposing.append(moved)
        chords_at.append(at_chords)
    return Tune(lines, lengths, keys, transposing, read_structure(parts[0]), [m.get('number') for m in parts[0].findall('measure')], chords_at)


# ----------------------------------------------------------------------------- lining up
@dataclass
class Match:
    clear: bool = False
    shift: int = 0                                      # semitones from the fuller file to the benchmark
    fifths: int = 0                                     # the same distance between the key signatures
    start: int = 0                                      # where in `order` the benchmark starts
    part: int = 0
    percent: int = 0
    order: list = field(default_factory=list)           # the fuller file's bars, in the order they are lined up
    bars: list = field(default_factory=list)            # for each benchmark bar: is it the same
    reasons: list = field(default_factory=list)         # why it is not clear


def order_of(structure):
    """(playing order, what is unsure about it) of a file's repeats, endings and jumps."""
    order, warns = play_order(structure)
    begin, last = 0, None                               # the last start sign (or the first bar) and the last backward repeat
    for i, s in enumerate(structure):
        if s['fwd']:
            begin, last = i, None
        if s['back']:
            if last is not None and not (s['ending'] and all(structure[k]['ending'] for k in range(last, i + 1))):
                warns = warns + [f"the repeat that ends in bar {i + 1} has no start sign"]
            last = i
    return order, warns


def has_repeats(structure):
    return any(s[k] for s in structure for k in JUMPS)


def shift_of(a, b):
    """How many semitones bar `a` lies above bar `b` when they are otherwise the same; None when they are not."""
    if len(a) != len(b) or any((x[0], x[2], x[3]) != (y[0], y[2], y[3]) for x, y in zip(a, b)):
        return None
    moves = {x[1] - y[1] for x, y in zip(a, b)}
    return moves.pop() if len(moves) == 1 else None


def match(bench, full):
    """Line the benchmark's melody up with the fuller file. See the top of this file for what counts as clear."""
    own = [x for x in bench.lines if x.part == 0 and x.staff == '1']
    if not own:
        return Match(reasons=['the benchmark has no melody notes'])
    if len(own) > 1 or own[0].stacked:
        return Match(reasons=['the benchmark is not a single melody line'])
    if bench.transposing[0]:
        return Match(reasons=['the benchmark is written for a transposing instrument'])
    if not full.lines:
        return Match(reasons=['the fuller file has no notes'])
    tune, n = own[0].bars, len(own[0].bars)
    sung = [i for i, b in enumerate(tune) if b]
    unsure = []
    played, warns = order_of(full.structure)
    rolled = has_repeats(bench.structure)
    order = played
    if rolled:
        order = list(range(len(full.structure)))
        own_played, own_warns = order_of(bench.structure)
        warns = warns + own_warns
    if (rolled or has_repeats(full.structure)) and warns:
        unsure.append('the repeats cannot be read for sure: ' + '; '.join(warns))

    def reasons(line, start, shift, same):
        out = list(unsure)
        missing = max(0, -start) + max(0, start + n - len(order))
        if missing:
            out.append(f"{missing} of the benchmark's {n} bars have no bar opposite them")
        good = sum(same[i] for i in sung)
        if good * 100 < MIN_PERCENT * len(sung):
            off = [str(bench.numbers[i]) for i in sung if not same[i]]
            out.append(f"only {good} of {len(sung)} melody bars are the same ({good * 100 // len(sung)}%), differing: bar(s) "
                       + ', '.join(off[:20]) + (f" and {len(off) - 20} more" if len(off) > 20 else ''))
        out += [f"the {w} melody bar (bar {bench.numbers[i]}) differs" for w, i in (('first', sung[0]), ('last', sung[-1])) if not same[i]]
        pairs = [(i, order[start + i]) for i in range(n) if 0 <= start + i < len(order)]
        odd = [(i, bench.lengths[0][i], full.lengths[line.part][w]) for i, w in pairs if bench.lengths[0][i] != full.lengths[line.part][w]]
        if odd:
            i, a, b = odd[0]
            out.append(f"bar {i + 1} lasts {beats(a)} in the benchmark and {beats(b)} in the fuller file" + (f" ({len(odd)} bars like that)" if len(odd) > 1 else ''))
        apart = {bench.keys[0][i] - full.keys[line.part][w] for i, w in pairs}
        if len(apart) != 1 or (7 * next(iter(apart)) - shift) % 12:
            out.append('the key signatures are not as far apart as the notes')
        if full.transposing[line.part] or any(t and c for t, c in zip(full.transposing, full.chords_at)):
            out.append('the fuller file has its melody or chords on a transposing instrument')
        if rolled and not missing:
            want = list(range(start)) + [start + i for i in own_played] + list(range(start + n, len(order)))
            if played != want or [s['ending'] for s in bench.structure] != [s['ending'] for s in full.structure[start:start + n]]:
                out.append('the repeats or endings are not the same')
        elif rolled and has_repeats(bench.structure) != has_repeats(full.structure):
            out.append('the repeats or endings are not the same')
        return out, apart

    tried = []
    for line in full.lines:
        for start in range(1 - n, len(order)):
            moves = {i: shift_of(tune[i], line.bars[order[start + i]]) for i in sung if 0 <= start + i < len(order)}
            for shift, good in Counter(v for v in moves.values() if v is not None).items():
                tried.append((good, 0 <= start <= len(order) - n, line, start, shift, moves))
    if not tried:
        return Match(order=order, bars=[False] * n, reasons=unsure + ['no melody bar is the same'])
    best = max(tried, key=lambda x: (x[0], x[1], x[4] == 0, -x[3]))
    fits, first = {}, None
    for x in sorted(tried, key=lambda x: -x[0]):
        good, _, line, start, shift, moves = x
        if good * 100 < MIN_PERCENT * len(sung) and x is not best:
            continue
        same = [moves.get(i) == shift if tune[i] else 0 <= start + i < len(order) and not line.bars[order[start + i]] for i in range(n)]
        why, apart = reasons(line, start, shift, same)
        m = Match(not why, shift, min(apart, default=0), start, line.part, good * 100 // len(sung), order, same, why)
        if x is best:
            first = m
        if m.clear:
            fits.setdefault((start, shift % 12), m)
    if len(fits) == 1:
        return next(iter(fits.values()))
    if fits:
        first = next(iter(fits.values()))
        first.clear = False
        first.reasons = [f"it fits in {len(fits)} places: from bar " + ', '.join(str(full.numbers[order[s]]) for s, _ in sorted(fits))]
    return first


# ----------------------------------------------------------------------------- chords in a MuseScore file (.mscx)
@dataclass
class Chord:
    """A chord symbol: bar index, position in quarters, and [(root, text, bass)] with MuseScore's note numbers (14 is C, one more is a fifth up)."""
    bar: int
    pos: Fr
    infos: list
    element: object = field(default=None, compare=False)              # the symbol as the file has it


DURATIONS = {'long': 16, 'longa': 16, 'breve': 8, 'whole': 4, 'half': 2, 'quarter': 1, 'eighth': Fr(1, 2)}
GRACES = ('acciaccatura', 'appoggiatura', 'grace4', 'grace16', 'grace32', 'grace8after', 'grace16after', 'grace32after')


def length_of(e):
    kind = e.findtext('durationType')
    if kind == 'measure':
        return 4 * Fr(e.findtext('duration') or '4/4')
    d = Fr(DURATIONS[kind]) if kind in DURATIONS else Fr(4, int(re.match(r'\d+', kind).group()))
    return d * (2 - Fr(1, 2 ** int(e.findtext('dots') or 0)))


def walk(voice):
    """(position, its length, element) for what is in a <voice>, in quarters from the start of the bar."""
    t, ratios = Fr(0), []
    for e in voice:
        d = Fr(0)
        if e.tag == 'Tuplet':
            ratios.append(Fr(int(e.findtext('normalNotes')), int(e.findtext('actualNotes'))))
        elif e.tag == 'endTuplet':
            ratios.pop()
        elif e.tag == 'location':
            t += 4 * Fr(e.findtext('fractions') or 0)
            continue
        elif e.tag in ('Chord', 'Rest') and not any(e.find(g) is not None for g in GRACES):
            d = length_of(e)
            for r in ratios:
                d *= r
        yield t, d, e
        t += d


def voice_starts(voice):
    """([(position, the element to put a chord symbol in front of)], the length of the voice)."""
    out, front, end = {}, None, Fr(0)
    for t, d, e in walk(voice):
        if e.tag == 'Tuplet' or (e.tag in ('Chord', 'Rest') and not d):
            front = e if front is None else front       # a tuplet's sign and grace notes come before the note they belong to
        elif d:
            out.setdefault(t, e if front is None else front)
            front, end = None, max(end, t + d)
    return list(out.items()), end


def staves(root):
    return (root.find('Score') if root.tag != 'Score' else root).findall('Staff')


def bars_of(staff):
    return [m for m in staff.findall('Measure') if m.find('multiMeasureRest') is None]


def number(e, tag):
    return int(e.findtext(tag)) if e.findtext(tag) is not None else None


def read_chords(root):
    """([Chord] in order, [(Chord, why)] for those that cannot be used). A symbol that several staves show counts once."""
    found, bad = {}, []
    for staff in staves(root):
        for b, m in enumerate(bars_of(staff)):
            for voice in m.findall('voice'):
                for t, _, e in walk(voice):
                    for h in ([e] if e.tag == 'Harmony' else e.findall('Harmony') if e.tag == 'FretDiagram' else []):
                        infos = [(number(i, 'root'), i.findtext('name') or None, number(i, 'bass')) for i in h.findall('harmonyInfo')]
                        c = Chord(b, t, infos, h)
                        if not infos or h.findtext('harmonyType') not in (None, '0', 'standard'):
                            bad.append((c, 'it is not a plain chord symbol'))
                        elif c not in found.setdefault((b, t), []):
                            found[b, t].append(c)
    out = []
    for at in sorted(found):
        if len(found[at]) > 1:
            bad += [(c, 'there are different chords in the same place') for c in found[at]]
        else:
            out += found[at]
    return out, bad


def move(note, fifths):
    """A root or bass moved by so many fifths; never spelled with a double flat or a double sharp."""
    note += fifths
    while note < 6:
        note += 12
    while note > 26:
        note -= 12
    return note


def moved(chord, fifths):
    """The chord's (infos, element) in the other key, or None when it has no root to move and is not N.C."""
    if fifths and any(root is None and not re.fullmatch(r'\(?N\.?\s?C\.?\)?', name or '', re.I) for root, name, _ in chord.infos):
        return None
    up = lambda x: None if x is None else move(x, fifths) if fifths else x
    e = copy.deepcopy(chord.element)
    if e is not None and fifths:
        for x in [x for i in e.findall('harmonyInfo') for x in i if x.tag in ('root', 'bass')]:
            x.text = str(up(int(x.text)))
    return [(up(r), name, up(b)) for r, name, b in chord.infos], e


def name_of(chord):
    note = lambda x: '' if x is None else 'FCGDAEB'[(x + 1) % 7] + ('♭' * -((x + 1) // 7 - 2) if x < 13 else '♯' * ((x + 1) // 7 - 2))
    return ' | '.join(note(r) + (n or '') + ('/' + note(b) if b is not None else '') for r, n, b in chord.infos) or 'a symbol'


def put(root, chord):
    """Write a chord symbol into the first staff of a score."""
    voice = bars_of(staves(root)[0])[chord.bar].find('voice')
    h = ET.Element('Harmony')
    if chord.element is not None:                       # the symbol itself, without its place on the page or its links
        h.extend(copy.deepcopy(x) for x in chord.element if x.tag in ('harmonyInfo', 'leftParen', 'rightParen'))
    else:
        for r, name, b in chord.infos:
            i = ET.SubElement(h, 'harmonyInfo')
            for tag, v in (('name', name), ('root', r), ('bass', b)):
                if v is not None:
                    ET.SubElement(i, tag).text = str(v)
    front = dict(voice_starts(voice)[0]).get(chord.pos)
    if front is not None:
        voice.insert(list(voice).index(front), h)
        return
    for t, d, e in walk(voice):
        if t < chord.pos < t + d:                       # while a note sounds: step back from its end, as MuseScore writes it
            def step(x):
                loc = ET.Element('location')
                ET.SubElement(loc, 'fractions').text = f"{(x / 4).numerator}/{(x / 4).denominator}"
                return loc
            at = list(voice).index(e) + 1
            for k, x in enumerate((step(chord.pos - t - d), h, step(t + d - chord.pos))):
                voice.insert(at + k, x)
            return
    raise ValueError(f"bar {chord.bar + 1} has no beat {chord.pos + 1}")


# ----------------------------------------------------------------------------- placing
def beats(x):
    return f"{float(x):g} beat" + ('' if x == 1 else 's')


def place(m, chords, bench, full):
    """([Chord] for the benchmark, [text] for every chord that is not placed)."""
    n, out, left = len(m.bars), [], []
    by_bar = defaultdict(list)
    for c in chords:
        by_bar[c.bar].append(c)
    run = [(k - m.start, c) for k, w in enumerate(m.order) for c in by_bar[w]]
    for j, (k, c) in enumerate(run):
        there = f"{name_of(c)} at beat {float(c.pos + 1):g} of bar {full.numbers[c.bar]} in the fuller file"
        new = None
        if k < 0:
            why = 'before the benchmark starts'
        elif k >= n:
            why = 'after the benchmark ends'
        elif not m.bars[k]:
            why = f"bar {bench.numbers[k]} of the benchmark differs"
        elif c.pos >= bench.lengths[0][k]:
            why = 'outside its bar'
        else:
            new = moved(c, m.fifths)
            why = 'it has no root to move to the other key'
        if new:
            out.append(Chord(k, c.pos, *new))
            continue
        after = max(k + 1, 0)                           # the first benchmark bar this chord could still be sounding in
        if k < n and after < n and (j + 1 == len(run) or (run[j + 1][0], run[j + 1][1].pos) > (after, 0)):
            why += f", and it is still sounding when bar {bench.numbers[after]} starts"
        left.append(f"{there}: {why}")
    return out, left


# ----------------------------------------------------------------------------- files
def score_name(z):
    return next(n for n in z.namelist() if n.endswith('.mscx') and '/' not in n)


def read_mscx(path):
    with zipfile.ZipFile(path) as z:
        return ET.fromstring(z.read(score_name(z)))


def write_copy(src, dst, root, sounds_from=None):
    """`src` with its score replaced by `root`, and the sound settings of `sounds_from` when it has them."""
    settings = None
    if sounds_from:
        with zipfile.ZipFile(sounds_from) as z:
            settings = z.read('audiosettings.json') if 'audiosettings.json' in z.namelist() else None
    with zipfile.ZipFile(src) as a, zipfile.ZipFile(dst, 'w', zipfile.ZIP_DEFLATED) as b:
        name = score_name(a)
        for i in a.infolist():
            data = a.read(i.filename)
            if i.filename == name:
                data = ET.tostring(root, encoding='UTF-8', xml_declaration=True)
            elif i.filename == 'audiosettings.json' and settings is not None:
                data = settings
            b.writestr(i.filename, data)


def read_pairs(path, bench_dir, full_dir):
    """[(benchmark, fuller file)] from a JSON {benchmark file: path under full_dir}. Anything wrong in it refuses the run."""
    try:
        given = json.loads(Path(path).read_text(encoding='utf-8'))
        given = list(given.items())
    except (OSError, ValueError, AttributeError) as e:
        sys.exit(f"--pairs {path}: not a readable JSON {{benchmark: score}}: {e}")
    wrong = []
    for b, f in given:
        if Path(b).name != b or not b.lower().endswith(tuple(ledger.BENCH_EXTS)) or not (bench_dir / b).is_file():
            wrong.append(f"no benchmark {b}")
        away = (full_dir / f).parent / f".{Path(f).name}.icloud"
        if not str(f).lower().endswith('.mscz') or full_dir.resolve() not in (full_dir / f).resolve().parents:
            wrong.append(f"{f} is not a .mscz under --fuller")
        elif not (full_dir / f).is_file() and not away.is_file():
            wrong.append(f"no file {f}")
    if wrong:
        sys.exit(f"--pairs {path}: " + '; '.join(wrong))
    return [(bench_dir / b, full_dir / f) for b, f in given]


def pair_up(bench_dir, full_dir, songs=(), given=None):
    """([(benchmark, fuller file)], [(benchmark, why not)], [fuller files iCloud has not downloaded])."""
    fuller = defaultdict(list)
    for f in sorted(full_dir.rglob('*.mscz')):
        if not any(x.startswith('.') for x in f.relative_to(full_dir).parts) and bench_dir.resolve() not in f.resolve().parents:
            fuller[ledger.loose_key(f.name)].append(f)
    away = sorted(full_dir.rglob('.*.mscz.icloud'))      # what iCloud leaves in place of a file that is not on this Mac
    for f in away:
        fuller[ledger.loose_key(f.name[1:-len('.icloud')])].append(f)
    pairs, alone = [], []
    held = [] if given is not None else [bench_dir / f.name[1:-len('.icloud')] for f in sorted(bench_dir.glob('.*.icloud'))
                                         if f.name[:-len('.icloud')].lower().endswith(tuple(ledger.BENCH_EXTS))]
    named = {ledger.loose_key(b.name) for b in ([b for b, _ in given] if given is not None else held)}
    if given is None:
        named |= {ledger.loose_key(b) for b in ledger._listed(str(bench_dir), ledger.BENCH_EXTS)}
    alone += [(b, 'it is in iCloud and not on this Mac; download it first') for b in held if not songs or ledger.loose_key(b.name) in songs]
    alone += [(bench_dir / s, 'no benchmark has this name' + (' in the --pairs file' if given is not None else '')) for s in sorted(set(songs) - named)]
    if given is not None:
        for b, f in given:
            if songs and ledger.loose_key(b.name) not in songs:
                continue
            if f.is_file():
                pairs.append((b, f))
            else:
                alone.append((b, f"{f.name} is in iCloud and not on this Mac; download it first"))
        return pairs, alone, [f.relative_to(full_dir) for f in away]
    stale = {f.stem.lower() for f in held if f.suffix.lower() == '.mscz'}       # its .mxl is older than what iCloud holds
    for b in ledger.pick_benchmarks(ledger._listed(str(bench_dir), ledger.BENCH_EXTS)):
        if os.path.splitext(b)[0].lower() in stale:
            continue
        key = ledger.loose_key(b)
        if songs and key not in songs:
            continue
        found = fuller[key] if key else []
        if len(found) == 1 and found[0] in away:
            alone.append((bench_dir / b, f"{found[0].name[1:-len('.icloud')]} is in iCloud and not on this Mac; download it first"))
        elif len(found) == 1:
            pairs.append((bench_dir / b, found[0]))
        else:
            alone.append((bench_dir / b, f"{len(found)} files have its name: " + ', '.join(str(f.relative_to(full_dir)) for f in found) if found else 'no file has its name'))
    return pairs, alone, [f.relative_to(full_dir) for f in away]


def run(bench_dir, full_dir, out_dir, songs=(), apply=False, given=None):
    """Do the pairs. Returns ({benchmark: [text of the result, lines]} for those that worked, [(benchmark, why)] for the others, [files not on this Mac])."""
    pairs, problems, away = pair_up(bench_dir, full_dir, songs, given)
    good, ready = {}, []
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        jobs = {}
        copies = tmp / 'copies'
        copies.mkdir()
        old, new = [], []
        for i, (b, f) in enumerate(pairs):
            mine = [copies / f"bench{i}{b.suffix.lower()}", copies / f"full{i}.mscz"]
            try:
                for src, to in zip((b, f), mine):
                    shutil.copyfile(src, to)
            except OSError as e:
                problems.append((b, f"{src.name} could not be read: {e.strerror or e}"))
                continue
            jobs[b, f] = (tmp / f"bench{i}.mscz", tmp / f"full{i}.mscz")
            (old if mine[0].suffix == '.mxl' else new).append((mine[0], jobs[b, f][0]))
            new.append((mine[1], jobs[b, f][1]))
        made = M.mxls_to_mscz(old, tmp) | M.resave(new, tmp)
        read = M.msczs_to_mxl([(x, x.with_suffix('.mxl')) for x in sorted(made)], tmp)
        for (b, f), (x, y) in jobs.items():
            try:
                lost = [p.name for p, q in ((b, x), (f, y)) if q.with_suffix('.mxl') not in read]
                if lost:
                    problems.append((b, 'MuseScore could not read ' + ' or '.join(lost)))
                    continue
                bench, full = (read_tune(mxl_io.read_root(q.with_suffix('.mxl'))) for q in (x, y))
                root, source = read_mscx(x), read_mscx(y)
                chords, bad = read_chords(source)
                have, odd = read_chords(root)
                had = len(have) + len(odd)
                if not chords and not bad:
                    problems.append((b, f"{f.name} has no chords"))
                    continue
                m = match(bench, full)
                if not m.clear:
                    problems.append((b, f"no clear match with {f.name} ({m.percent}% of the melody bars are the same): " + '; '.join(m.reasons)
                                     + (f"; it already has {had} chord(s), {f.name} has {len(chords) + len(bad)}" if had else '')))
                    continue
                if any(len(bars_of(staves(r)[0])) != len(t.numbers) for r, t in ((root, bench), (source, full))) or \
                        {(c.bar, c.pos) for c in chords + [c for c, _ in bad]} != set().union(*full.chords_at):
                    problems.append((b, f"MuseScore's two ways of saving {f.name} do not show the chords in the same places"))
                    continue
                placed, left = place(m, chords, bench, full)
                left += [f"{name_of(c)} at beat {float(c.pos + 1):g} of bar {full.numbers[c.bar]} in the fuller file: {why}" for c, why in bad]
                if not placed:
                    problems.append((b, f"none of the chords of {f.name} could be placed: " + '; '.join(left)))
                    continue
                new_ones, compared = compare(placed, have, [c for c, _ in odd], bench)
                if had and had >= len(chords) + len(bad):
                    new_ones = []
                if not new_ones:
                    problems.append((b, f"already done: nothing to add to its {had} chord(s) from {f.name}" + ''.join(f"\n      {x}" for x in compared + left)))
                    continue
                target = out_dir / f"{b.stem}.mscz"
                text = [f"{len(new_ones)} chord(s) from {f.name}, {m.percent}% of the melody bars the same"
                        + (f", moved {m.shift:+d} semitone(s)" if m.shift else '') + (f", from its bar {full.numbers[m.order[m.start]]}" if m.start else ''), left, compared]
                if target.exists():
                    problems.append((b, f"{target.name} is already there; left as it is"))
                    continue
                for c in new_ones:
                    put(root, c)
                after = (sorted(have + new_ones, key=lambda c: (c.bar, c.pos)), sorted((c.bar, c.pos) for c, _ in odd))
                new = tmp / 'new' / str(len(ready)) / target.name
                new.parent.mkdir(parents=True, exist_ok=True)
                write_copy(x, new, root, b if b.suffix.lower() == '.mscz' else None)
                ready.append((b, new, target, after, bench, text))
            except Exception as e:     # one odd file never stops the others
                problems.append((b, f"could not be done: {type(e).__name__}: {e}"))
        # open every copy in MuseScore again
        back = M.resave([(new, tmp / f"back{i}.mscz") for i, (_, new, *_) in enumerate(ready)], tmp)
        read = M.msczs_to_mxl([(x, x.with_suffix('.mxl')) for x in sorted(back)], tmp)
        for i, (b, new, target, after, bench, text) in enumerate(ready):
            try:
                x = tmp / f"back{i}.mscz"
                if x.with_suffix('.mxl') not in read or chords_of(x) != after or read_tune(mxl_io.read_root(x.with_suffix('.mxl'))) != bench:
                    problems.append((b, 'the copy did not come back from MuseScore as it was written; not kept'))
                    continue
                if apply:
                    out_dir.mkdir(parents=True, exist_ok=True)
                    try:
                        with open(target, 'xb') as fh:      # never over a file that is there
                            fh.write(new.read_bytes())
                    except FileExistsError:
                        problems.append((b, f"{target.name} is already there; left as it is"))
                        continue
                    except OSError:                          # the error may only come at closing; half a file would count as done next time
                        target.unlink(missing_ok=True)
                        raise
                good[b] = text
            except Exception as e:     # one odd file never stops the others
                problems.append((b, f"could not be done: {type(e).__name__}: {e}"))
    return good, problems, away


def chords_of(path):
    """What a written copy holds, to compare with what was meant: (its chords, the places of those that cannot be read)."""
    have, odd = read_chords(read_mscx(path))
    return have, sorted((c.bar, c.pos) for c, _ in odd)


def compare(placed, have, odd, bench):
    """(the chords to add, [what there is to say about the chords the benchmark has already]). Nothing is added where it has one."""
    at = {(c.bar, c.pos): c for c in have}
    taken = set(at) | {(c.bar, c.pos) for c in odd}
    there = lambda c: f"beat {float(c.pos + 1):g} of bar {bench.numbers[c.bar]}"        # noqa: E731
    new = [c for c in placed if (c.bar, c.pos) not in taken]
    if not taken:
        return new, []
    same, lines = 0, []
    for c in placed:
        old = at.get((c.bar, c.pos))
        if old is not None and old.infos == c.infos:
            same += 1
        elif (c.bar, c.pos) in taken:
            lines.append(f"differs at {there(c)}: the benchmark has {name_of(old) if old else 'a symbol'}, the score {name_of(c)}; the benchmark's is kept")
    spots = {(c.bar, c.pos) for c in placed}
    lines += [f"only the benchmark has {name_of(c)} at {there(c)}" for c in have if (c.bar, c.pos) not in spots]
    return new, [f"{same} chord(s) the same in both"] + lines


def main(args=None):
    args = list(sys.argv[1:] if args is None else args)
    opt = {'--fuller': None, '--pairs': None, '--benchmarks': str(paths.CLEAN_THE_PLAY_BENCHMARKS), '--out': str(paths.CLEAN_THE_PLAY / '_benchmarks_with_chords')}
    for o in opt:
        if o in args:
            k = args.index(o)
            opt[o] = args[k + 1] if k + 1 < len(args) else sys.exit(f"{o} needs a folder")
            del args[k:k + 2]
    apply = '--apply' in args
    songs = [a for a in args if a != '--apply']
    if not opt['--fuller'] or any(a.startswith('-') for a in songs):
        sys.exit(__doc__.split('\n\n')[1])
    full_dir, bench_dir, out_dir = (Path(opt[o]).expanduser() for o in ('--fuller', '--benchmarks', '--out'))
    for d in (full_dir, bench_dir):
        if not d.is_dir():
            sys.exit(f"no such folder: {d}")
        if d.resolve() in (out_dir.resolve(), *out_dir.resolve().parents):
            sys.exit(f"--out has to be a folder of its own, not {d} or a folder in it")
    given = read_pairs(Path(opt['--pairs']).expanduser(), bench_dir, full_dir) if opt['--pairs'] else None
    good, problems, away = run(bench_dir, full_dir, out_dir, {ledger.loose_key(s) for s in songs}, apply, given)
    print(f"{len(good)} benchmark(s) " + (f"written with chords to {out_dir}" if apply else 'can have chords; nothing is written without --apply'))
    for b, (first, left, compared) in sorted(good.items()):
        print(f"- {b.stem}: {first}")
        for x in compared:
            print(f"    {x}")
        if left:
            print(f"    {len(left)} chord(s) not placed:")
        for x in left:
            print(f"      {x}")
    if away:
        print(f"\n{len(away)} file(s) in {full_dir} are in iCloud and not on this Mac: " + ', '.join(str(f.parent / f.name[1:-len('.icloud')]) for f in away))
    if problems:
        print(f"\n{len(problems)} benchmark(s) left as they are:")
    for b, why in sorted(problems):
        print(f"- {b.stem}: {why}")


if __name__ == '__main__':
    main()
