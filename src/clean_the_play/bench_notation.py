#!/usr/bin/env python3
"""Make the Common and Rare staves of a "full" score hold and write their notes the way the benchmark melody does.

Used by full_takes.py after the Rare staff is filled; no command line of its own.

Two rules, both applied only to a note (a chord, with its ties) that starts exactly when a benchmark note (with its ties) starts:
  1. HOLD: when the benchmark note lasts longer, the note is held to the end of the benchmark note, through the rests that follow
     it. If another note of the same staff starts first, the hold stops there (that note is never cut, moved or changed).
  2. NOTATION: when both end together, the staff's note is split into the same pieces as the benchmark's (a dotted half tied to a
     quarter, an eighth tied to a quarter, ...) instead of the default quarter + half + quarter style splits.
A benchmark note that is not on the sixteenth grid (triplets) is skipped. Notes held past a barline are tied across it. Edits the
parts in place. Positions are sixteenths from the start of the piece.
"""
import copy
import xml.etree.ElementTree as ET
from fractions import Fraction as Fr

from .music_core import LEGAL_SIXTEENTHS, LETTER_INDEX, TYPE, rest_el

LEGAL = [v for v in LEGAL_SIXTEENTHS if v <= 16]   # note values in sixteenths that have a plain or dotted symbol, up to a whole note


def _key(note):
    p = note.find('pitch')
    return (p.findtext('step'), p.findtext('alter') or '0', p.findtext('octave'))


def events(part, bar_starts):
    """Voice-1 events of a part: dict(s, e, rest, els, notes, mi) with s and e as Fractions of sixteenths from the piece start; chord
    notes are grouped under their first note; notes = [dict(key, tn, tp)] (tie starts / tie stops)."""
    out, div = [], 4
    for mi, m in enumerate(part.findall('measure')):
        pos, last = Fr(0), None
        for c in m:
            if c.tag == 'attributes' and c.findtext('divisions'):
                div = int(c.findtext('divisions'))
            elif c.tag == 'backup':
                pos -= Fr(int(c.findtext('duration')) * 4, div)
            elif c.tag == 'forward':
                pos += Fr(int(c.findtext('duration')) * 4, div)
            elif c.tag == 'note':
                if c.find('chord') is not None and last is not None:
                    if last['vi'] == '1':
                        last['els'].append(c)
                        last['notes'].append(dict(key=_key(c), tn=any(t.get('type') == 'start' for t in c.findall('tie')),
                                                  tp=any(t.get('type') == 'stop' for t in c.findall('tie'))))
                    continue
                d = Fr(int(c.findtext('duration')) * 4, div)
                vi = c.findtext('voice') or '1'
                rest = c.find('rest') is not None
                last = dict(s=bar_starts[mi] + pos, e=bar_starts[mi] + pos + d, rest=rest, els=[c], mi=mi, vi=vi, notes=[])
                if not rest:
                    last['notes'].append(dict(key=_key(c), tn=any(t.get('type') == 'start' for t in c.findall('tie')),
                                              tp=any(t.get('type') == 'stop' for t in c.findall('tie'))))
                if vi == '1':
                    out.append(last)
                pos += d
    return out


def benchmark_notes(ev):
    """The benchmark's notes with their ties merged: {start: dict(e, pieces=[(start, length)])}."""
    out, open_ = {}, {}
    for e in ev:
        if e['rest']:
            continue
        for n in e['notes']:
            if n['tp'] and n['key'] in open_:
                c = open_.pop(n['key'])
                c['e'] = e['e']
                c['pieces'].append((e['s'], e['e'] - e['s']))
            else:
                c = dict(e=e['e'], pieces=[(e['s'], e['e'] - e['s'])])
                out.setdefault(e['s'], c)
            if n['tn']:
                open_[n['key']] = c
    return out


def tied_groups(ev):
    """Index lists of chords joined by ties (each chord's notes all tie on to the next chord, which starts where it ends)."""
    out, used = [], set()
    for i, e in enumerate(ev):
        if e['rest'] or i in used or any(n['tp'] for n in e['notes']):
            continue
        g, j = [i], i
        used.add(i)
        while (j + 1 < len(ev) and all(n['tn'] for n in ev[j]['notes']) and not ev[j + 1]['rest']
               and ev[j + 1]['s'] == ev[j]['e'] and all(n['tp'] for n in ev[j + 1]['notes'])):
            j += 1
            g.append(j)
            used.add(j)
        out.append(g)
    return out


def split(a, b, n):
    """Pieces (start, length), in sixteenths from the bar line, covering [a, b) in a bar of n sixteenths. A piece that does not start
    on the barline never crosses the middle of the bar."""
    out, t = [], a
    while t < b:
        cap = b - t
        if t != 0 and t < n // 2 < t + cap:
            cap = n // 2 - t
        d = next(x for x in LEGAL if x <= cap)
        out.append((t, d))
        t += d
    return out


def _note_els(template, d, tie_stop, tie_start):
    """Note elements (one per chord note, same pitches and spelling as template) of length d sixteenths with the given ties."""
    out = []
    for k, src in enumerate(template):
        n = ET.Element('note')
        if k:
            ET.SubElement(n, 'chord')
        n.append(copy.deepcopy(src.find('pitch')))
        ET.SubElement(n, 'duration').text = str(d)
        if tie_stop:
            ET.SubElement(n, 'tie').set('type', 'stop')
        if tie_start:
            ET.SubElement(n, 'tie').set('type', 'start')
        ET.SubElement(n, 'voice').text = '1'
        ty, dots = TYPE[d]
        ET.SubElement(n, 'type').text = ty
        if dots:
            ET.SubElement(n, 'dot')
        if tie_start or tie_stop:
            nt = ET.SubElement(n, 'notations')
            if tie_stop:
                ET.SubElement(nt, 'tied').set('type', 'stop')
            if tie_start:
                ET.SubElement(nt, 'tied').set('type', 'start')
        out.append(n)
    return out


def _replace(part, bar_starts, bar_lens, group, drop, pieces, leftover):
    """Replace the chords of `group` and the rests `drop` (events) by the chord pieces [(start, length)] (absolute sixteenths) and
    the rests of `leftover` = (start, end) or None. Rebuilds voice 1 of every bar touched."""
    measures = part.findall('measure')
    template = group[0]['els'][:1] + [x for e in group[:1] for x in e['els'][1:]]
    removed = {id(el) for e in group + drop for el in e['els']}
    new = {}                                                     # bar index -> [(position in bar, [elements])]

    def mi_of(t):
        return max(i for i in range(len(bar_starts)) if bar_starts[i] <= t)
    for k, (ps, pd) in enumerate(pieces):
        mi = mi_of(ps)
        els = _note_els(template, int(pd), k > 0, k < len(pieces) - 1)
        new.setdefault(mi, []).append((ps - bar_starts[mi], els))
    if leftover:
        t = leftover[0]
        while t < leftover[1]:
            mi = mi_of(t)
            end = min(bar_starts[mi] + bar_lens[mi], leftover[1])
            for a, d in split(int(t - bar_starts[mi]), int(end - bar_starts[mi]), bar_lens[mi]):
                tmp = ET.Element('x')
                rest_el(tmp, d, 4)
                new.setdefault(mi, []).append((a, list(tmp)))
            t = end
    for mi in {e['mi'] for e in group + drop} | set(new):
        m = measures[mi]
        kids = list(m)
        notes1 = [i for i, c in enumerate(kids) if c.tag == 'note' and (c.findtext('voice') or '1') == '1']
        if not notes1:
            raise ValueError(f"bar {mi + 1}: no voice 1")
        v1 = list(range(notes1[0], notes1[-1] + 1))          # voice 1 as one block; labels (directions) may sit inside it
        if any(kids[i].tag in ('backup', 'forward') or (kids[i].tag == 'note' and (kids[i].findtext('voice') or '1') != '1') for i in v1):
            raise ValueError(f"bar {mi + 1}: voice 1 is not one block")
        items, pos, cur, pending, orphans = [], Fr(0), None, [], []
        for i in v1:
            c = kids[i]
            if c.tag != 'note':                              # a direction belongs to the note after it
                pending.append(c)
                continue
            if c.find('chord') is not None:
                if cur is not None:
                    cur.append(c)
                continue
            cur = None
            if id(c) not in removed:
                cur = pending + [c]
                items.append((pos, cur))
            else:
                orphans += pending
            pending = []
            pos += int(c.findtext('duration'))
        fresh = sorted(new.get(mi, []), key=lambda x: x[0])
        for n_, (a_, els) in enumerate(fresh):
            items.append((Fr(a_), (orphans + els) if n_ == 0 else els))
        items.sort(key=lambda x: x[0])
        for i in reversed(v1):
            m.remove(kids[i])
        at = v1[0]
        for _, els in items:
            for el in els:
                m.insert(at, el)
                at += 1


def bench_chains(bench, bar_starts):
    """The benchmark's notes with ties merged, for match(). Worked out once per score and passed to every match() call."""
    return benchmark_notes(events(bench, bar_starts))


def match(bench, part, bar_starts, bar_lens, chains=None):
    """Apply both rules to one part. Returns dict(held, shortened_hold, resplit, skipped). `chains` is bench_chains(bench, bar_starts),
    which is worked out here when not given."""
    stats = dict(held=0, hold_stopped=0, resplit=0, skipped=0)
    bn = chains if chains is not None else bench_chains(bench, bar_starts)
    for rule in ('hold', 'notation'):
        ev = events(part, bar_starts)
        plans = []
        for g in tied_groups(ev):
            s, e_ = ev[g[0]]['s'], ev[g[-1]]['e']
            b = bn.get(s)
            if b is None:
                continue
            on_grid = all(x.denominator == 1 for p in b['pieces'] for x in p) and s.denominator == 1
            if rule == 'hold':
                if b['e'] <= e_:
                    continue
                if not on_grid or b['e'].denominator != 1:
                    stats['skipped'] += 1
                    continue
                j = g[-1] + 1
                tail = []
                while j < len(ev) and ev[j]['s'] < b['e'] and ev[j]['rest']:
                    tail.append(ev[j])
                    j += 1
                stop = ev[j]['s'] if j < len(ev) and ev[j]['s'] < b['e'] else b['e']
                if stop <= e_:
                    continue
                if stop < b['e']:
                    stats['hold_stopped'] += 1
                else:
                    stats['held'] += 1
                drop = [x for x in tail if x['s'] < stop]
                left = next(((stop, x['e']) for x in drop if x['e'] > stop), None)
                pieces, t = [], s
                while t < stop:
                    mi = max(i for i in range(len(bar_starts)) if bar_starts[i] <= t)
                    end = min(bar_starts[mi] + bar_lens[mi], stop)
                    pieces += [(bar_starts[mi] + a, d) for a, d in split(int(t - bar_starts[mi]), int(end - bar_starts[mi]), bar_lens[mi])]
                    t = end
                plans.append(([ev[i] for i in g], drop, pieces, left))
            else:
                if b['e'] != e_:
                    continue
                mine = [(ev[i]['s'], ev[i]['e'] - ev[i]['s']) for i in g]
                if mine == b['pieces'] or not on_grid or any(p[1] not in TYPE for p in b['pieces']):
                    continue
                stats['resplit'] += 1
                plans.append(([ev[i] for i in g], [], list(b['pieces']), None))
        for group, drop, pieces, left in plans:
            _replace(part, bar_starts, bar_lens, group, drop, pieces, left)
    return stats


EXTENSIVE_LEDGER = 3          # a note on or beyond the 3rd ledger line is "extensive"
EXTENSIVE_SHARE = 0.20        # clef is changed when at least this share of the bars has such a note


def _ledgers(pos):
    """Ledger lines a note needs on a treble staff; pos = diatonic steps above C4 as written (E4 = 2 is the bottom line, F5 = 10 the top)."""
    if pos >= 12:
        return (pos - 12) // 2 + 1
    if pos <= 0:
        return (0 - pos) // 2 + 1
    return 0


def fit_clef(part):
    """Pick the treble clef for a staff so it avoids ledger lines: plain, 8vb (written an octave up) or 8va (an octave down).
    The clef only changes how the staff is written; the notes' pitches are untouched. A staff keeps the plain clef when fewer than
    EXTENSIVE_SHARE of its bars have a note on EXTENSIVE_LEDGER or more ledger lines; otherwise it takes the clef with the fewest such
    bars (ties go to plain, then 8vb). Edits the first <clef> in place; returns the clef octave change used (0, -1 or 1)."""
    bars = part.findall('measure')
    pos = [[LETTER_INDEX[n.findtext('pitch/step')] + 7 * (int(n.findtext('pitch/octave')) - 4) for n in m.findall('note') if n.find('pitch') is not None]
           for m in bars]

    def heavy(shift):                                        # shift in octaves of the written position: 8vb writes notes 1 octave up
        return sum(1 for ps in pos if any(_ledgers(p + 7 * shift) >= EXTENSIVE_LEDGER for p in ps))
    if not bars or heavy(0) < EXTENSIVE_SHARE * len(bars):
        return 0
    shift = min((0, 1, -1), key=lambda s: (heavy(s), s != 0, s < 0))      # written position shift: 1 = 8vb clef, -1 = 8va clef
    clef = part.find('.//clef')
    if clef is None:
        return 0
    for x in clef.findall('clef-octave-change'):
        clef.remove(x)
    if shift:
        ET.SubElement(clef, 'clef-octave-change').text = str(-shift)
    return -shift
