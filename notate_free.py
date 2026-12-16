#!/usr/bin/env python3
"""Notate a live MIDI take with NO benchmark: a fixed bpm, 4/4, a sixteenth-note grid, the first note on beat 1 of bar 1.

Usage: python3 notate_free.py PLAY.mid BPM [--take N] [--out DIR] [--split 60] [--grids 2]      (default: the eighth-note grid)
       python3 notate_free.py PLAY.mid BPM --list        rank the file's takes by how well they sit on the grid

Belongs to the free_notation project (not Clean the Play); it lives in this repo for now. The eighth-note grid is the one to use: the
sixteenth grid is cluttered by ordinary timing wobble. How accurate the notation is depends on how steady the playing is (a click helps).
--grids 1,2 writes the take twice into one file, a pair of staves per grid: 1 = sixteenths, 2 = eighths (onsets and lengths snap to
multiples of that many sixteenths; the first note stays on beat 1 either way).
--follow: DEAD END, DO NOT USE (kept only as a record; decided 2026-12-16). It lets the grid follow the player (a phase-locked loop: after each onset the grid's phase moves 30% of the way to it and its tempo
5% of the error, tempo held within 15% of BPM; mechanical, no judgement) and writes "... followed.mxl" instead. Rubato and real mistakes
are indistinguishable to it; the printout compares how well each grid predicted the onsets. On lost-in-the-stars 261107_6 take 1 it predicted
52% of onsets (sixteenths; fixed 43%) and 58% (eighths; fixed 54%), where chance is about 50%: no real gain, and its tempo ran off to 78 bpm.
Time is the only input: a note at t seconds goes to sixteenth slot round((t - first note) * BPM / 60 * 4); a bar is always 16 slots.
Takes are cut as in markers.py (three high notes, or more than 4 s of silence). Notes struck within 50 ms are one chord. Two staves,
split at middle C (--split); one voice each, so a held note is cut at the next onset of its hand (counted in the printout).
A note that ends within an eighth of the next onset in its hand is lengthened to it; a longer gap is a rest. Rests and notes are laid
on the beat (a rest starting on beat 2 is not written across the middle of the bar). Key = the major key with the fewest outside notes.
A steadiness check prints how well the take sits on the grid and which bpm would sit best (drift shows up there).

Project: Clean the Play
Status: experiment (project: free_notation)
Needs: mido (notes_lib)
"""
import os
import statistics
import sys
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from notes_lib import read_notes  # noqa: E402
from markers import split_takes, split_on_pauses  # noqa: E402
from transcribe import note_el, rest_el, make_spell  # noqa: E402
import dedupe_takes as dt  # noqa: E402

BAR = 16                  # sixteenths in 4/4
CHORD_WINDOW = 0.050      # s: notes struck this close together are one chord
EXTEND_GAP = 2            # sixteenths: a note ending this close to the next onset is lengthened to it
MAJOR = {0, 2, 4, 5, 7, 9, 11}


# ----------------------------------------------------------------------------- reading
def takes_of(path):
    notes, _, _ = read_notes(path)
    takes, _ = split_takes(notes)
    takes, _ = split_on_pauses(takes)
    return takes


def chords_of(take):
    """[(onset s, [(off s, pitch, vel)])] with notes struck within CHORD_WINDOW of each other together (onset = their median)."""
    out = []
    for on, off, p, v in sorted(take):
        if out and on - out[-1][0] <= CHORD_WINDOW:
            out[-1][1].append((on, off, p))
        else:
            out.append((on, [(on, off, p)]))
    res = []
    for first_on, ns in out:
        res.append((statistics.median(n[0] for n in ns), [(n[1], n[2]) for n in ns]))
    return res


def grid_fit(onsets, bpm):
    """Share of onsets within a quarter of a sixteenth of the grid anchored on the first onset (about 50% is chance)."""
    q = 60.0 / bpm / 4
    t0 = onsets[0]
    return sum(abs((t - t0) / q - round((t - t0) / q)) < 0.25 for t in onsets) / len(onsets)


def best_bpm(onsets, lo, hi):
    return max((grid_fit(onsets, b / 10), b / 10) for b in range(int(lo * 10), int(hi * 10) + 1))[1]


# ----------------------------------------------------------------------------- quantising
FOLLOW = dict(alpha=0.3, beta=0.05, span=0.15)


def fixed_slots(times, bpm, unit):
    """(slot in grid steps per onset, f(seconds) -> position in sixteenths) on a rigid grid anchored on the first onset."""
    qs = 60.0 / bpm / 4
    t0 = times[0]
    return [round((t - t0) / (qs * unit)) for t in times], (lambda off: (off - t0) / qs)


def follow_slots(times, bpm, unit, alpha=0.3, beta=0.05, span=0.15):
    """The same, with a grid that follows the player. q = seconds per grid step. At each onset: n = steps since the last grid point,
    d = how late the onset is against that prediction; the grid point moves alpha*d toward it and q moves beta*d/n, held to +-span.
    Also returns the prediction errors (in steps, before the update) and the tempo range reached (bpm)."""
    import bisect
    q0 = 60.0 / bpm / 4 * unit
    q, s_prev, T = q0, 0, times[0]
    anchors = [(T, 0, q)]
    slots, errs = [0], []
    for t in times[1:]:
        x = (t - T) / q
        n = max(0, round(x))
        d = t - (T + n * q)
        errs.append(x - n)
        T = T + n * q + alpha * d
        if n:
            q = min(q0 * (1 + span), max(q0 * (1 - span), q + beta * d / n))
        s_prev += n
        slots.append(s_prev)
        anchors.append((T, s_prev, q))
    ts = [a[0] for a in anchors]

    def pos(off):
        k = max(0, bisect.bisect_right(ts, off) - 1)
        Tk, sk, qk = anchors[k]
        return (sk + (off - Tk) / qk) * unit
    qs = [a[2] / unit * 4 for a in anchors]
    return slots, pos, errs, (60.0 / max(qs), 60.0 / min(qs))


def fixed_errors(times, bpm, unit):
    q = 60.0 / bpm / 4 * unit
    return [(t - times[0]) / q - round((t - times[0]) / q) for t in times[1:]]


def quantise(chords, bpm, split, unit=1, follow=None):
    """Two hands of [dict(on, dur, pitches)] in sixteenth slots (all multiples of `unit`), plus counts."""
    times = [t for t, _ in chords]
    if follow:
        steps, pos, _, _ = follow_slots(times, bpm, unit, **follow)
    else:
        steps, pos = fixed_slots(times, bpm, unit)
    hands = {'R': {}, 'L': {}}
    for (t, ns), st in zip(chords, steps):
        s = st * unit
        for off, p in ns:
            e = max(s + unit, round(pos(off) / unit) * unit)
            h = hands['R' if p >= split else 'L'].setdefault(s, {})
            h[p] = max(h.get(p, 0), e)
    out, cut = {}, 0
    for k, h in hands.items():
        slots = sorted(h)
        chs = []
        for i, s in enumerate(slots):
            end = max(h[s].values())
            nxt = slots[i + 1] if i + 1 < len(slots) else None
            if nxt is not None:
                if end - nxt > EXTEND_GAP:
                    cut += sum(1 for e in h[s].values() if e - nxt > EXTEND_GAP)
                if end > nxt or nxt - end <= EXTEND_GAP:
                    end = nxt
            chs.append(dict(on=s, dur=max(unit, end - s), pitches=sorted(h[s])))
        out[k] = chs
    return out, cut


def aligned_split(a, b):
    """Pieces (position, length) filling [a, b) of one bar so every piece starts on a multiple of its own undotted size."""
    out = []
    while a < b:
        for v, base in ((16, 16), (12, 16), (8, 8), (6, 8), (4, 4), (3, 4), (2, 2), (1, 1)):
            if a % base == 0 and a + v <= b:
                out.append((a, v))
                a += v
                break
    return out


def key_of(chords):
    """fifths of the major key with the fewest notes outside its scale (ties: fewer accidentals)."""
    pcs = [p % 12 for _, ns in chords for _, p in ns]
    best = None
    for f in range(-6, 7):
        tonic = (f * 7) % 12
        outside = sum(1 for p in pcs if (p - tonic) % 12 not in MAJOR)
        key = (outside, abs(f))
        if best is None or key < best[0]:
            best = (key, f)
    return best[1]


# ----------------------------------------------------------------------------- writing
def part_el(pid, chords, n_bars, fifths, clef, bpm=None):
    part = ET.Element('part')
    part.set('id', pid)
    ci = 0
    carry = None
    for b in range(n_bars):
        lo, hi = b * BAR, (b + 1) * BAR
        me = ET.SubElement(part, 'measure')
        me.set('number', str(b + 1))
        if b == 0:
            at = ET.SubElement(me, 'attributes')
            ET.SubElement(at, 'divisions').text = '4'
            ET.SubElement(ET.SubElement(at, 'key'), 'fifths').text = str(fifths)
            t = ET.SubElement(at, 'time')
            ET.SubElement(t, 'beats').text = '4'
            ET.SubElement(t, 'beat-type').text = '4'
            c = ET.SubElement(at, 'clef')
            ET.SubElement(c, 'sign').text = clef[0]
            ET.SubElement(c, 'line').text = clef[1]
            if bpm:
                d = ET.SubElement(me, 'direction')
                d.set('placement', 'above')
                dtp = ET.SubElement(d, 'direction-type')
                mt = ET.SubElement(dtp, 'metronome')
                ET.SubElement(mt, 'beat-unit').text = 'quarter'
                ET.SubElement(mt, 'per-minute').text = str(bpm)
                ET.SubElement(d, 'sound').set('tempo', str(bpm))
        pos = lo
        for c in chords:
            a, z = max(c['on'], lo), min(c['on'] + c['dur'], hi)
            if a >= hi or z <= lo or z <= a:
                continue
            for p0, v in aligned_split(pos - lo, a - lo):
                rest_el(me, v)
            pieces = aligned_split(a - lo, z - lo)
            for j, (p0, v) in enumerate(pieces):
                note_el(me, c['pitches'], v, c['spell'],
                        tie_start=j < len(pieces) - 1 or c['on'] + c['dur'] > hi,
                        tie_stop=j > 0 or c['on'] < lo)
            pos = z
        for p0, v in aligned_split(pos - lo, BAR):
            rest_el(me, v)
        if b == n_bars - 1:
            bl = ET.SubElement(me, 'barline')
            bl.set('location', 'right')
            ET.SubElement(bl, 'bar-style').text = 'light-heavy'
    return part


def notate(path, bpm, take_index, out_dir, split=60, grids=(2,), follow=None):
    takes = takes_of(path)
    take = takes[take_index]
    chords = chords_of(take)
    fifths = key_of(chords)
    spell = make_spell(dict(fifths=fifths, spell={}))
    made = []                                     # (unit, hands, cut)
    for u in grids:
        hands, cut = quantise(chords, bpm, split, u, follow)
        for chs in hands.values():
            for c in chs:
                c['spell'] = spell
        made.append((u, hands, cut))
    end = max(c['on'] + c['dur'] for _, hands, _ in made for chs in hands.values() for c in chs)
    n_bars = -(-end // BAR)
    stem = os.path.splitext(os.path.basename(path))[0]
    title = f"{stem} take {take_index + 1} (" + (f"tempo-following from {bpm:g} bpm" if follow else f"fixed {bpm:g} bpm") + ", 4/4)"
    sc = ET.Element('score-partwise')
    sc.set('version', '4.0')
    ET.SubElement(ET.SubElement(sc, 'work'), 'work-title').text = title
    enc = ET.SubElement(ET.SubElement(sc, 'identification'), 'encoding')
    ET.SubElement(enc, 'software').text = 'Claude (fixed-bpm notation)'
    pl = ET.SubElement(sc, 'part-list')
    NAMES = {1: '16ths', 2: '8ths'}
    plist = []
    for k, (u, hands, cut) in enumerate(made):
        sfx = f" ({NAMES.get(u, f'grid {u}')})" if len(made) > 1 else ''
        plist += [(f"P{2 * k + 1}", 'Right hand' + sfx, hands['R'], ('G', '2')), (f"P{2 * k + 2}", 'Left hand' + sfx, hands['L'], ('F', '4'))]
    for pid, nm, _, _ in plist:
        sp = ET.SubElement(pl, 'score-part')
        sp.set('id', pid)
        ET.SubElement(sp, 'part-name').text = nm
        mi = ET.SubElement(sp, 'midi-instrument')
        mi.set('id', f"{pid}-I1")
        ET.SubElement(mi, 'midi-channel').text = '1'
        ET.SubElement(mi, 'midi-program').text = '1'
    for i, (pid, nm, chs, clef) in enumerate(plist):
        sc.append(part_el(pid, chs, n_bars, fifths, clef, bpm if i == 0 else None))
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, f"{stem} take {take_index + 1} @{bpm:g}bpm{' followed' if follow else ''}.mxl")
    dt.write_mxl(sc, out)
    onsets = [t for t, _ in chords]
    per = []
    times = [t for t, _ in chords]
    for k, (u, hands, cut) in enumerate(made):
        els = [p for p in sc.findall('part')[2 * k:2 * k + 2]]
        notes = [n for p in els for n in p.iter('note') if n.find('rest') is None and n.find('chord') is None]
        fx = fixed_errors(times, bpm, u)
        fo = follow_slots(times, bpm, u, **(follow or FOLLOW))
        per.append(dict(unit=u, cut=cut, fixed_fit=sum(abs(e) < 0.25 for e in fx) / len(fx), follow_fit=sum(abs(e) < 0.25 for e in fo[2]) / len(fo[2]),
                        bpm_range=fo[3], end_shift=(fo[0][-1] * u) - round((times[-1] - times[0]) / (60.0 / bpm / 4)), ties=sum(1 for n in notes if n.find('tie[@type="start"]') is not None), pieces=len(notes),
                        short=sum(1 for n in notes if n.findtext('type') in ('16th', '32nd')),
                        rests=sum(1 for p in els for n in p.iter('note') if n.find('rest') is not None)))
    stats = dict(per=per, out=out, bars=n_bars, chords=len(chords), notes=sum(len(ns) for _, ns in chords), fifths=fifths,
                 seconds=onsets[-1] - onsets[0], fit=grid_fit(onsets, bpm), best=best_bpm(onsets, bpm * 0.9, bpm * 1.1), cut=made[0][2],
                 onsets=onsets)
    return stats


def main():
    args = sys.argv[1:]
    opts = {'--take': None, '--out': None, '--split': '60', '--grids': '2'}
    follow = FOLLOW if '--follow' in args else None
    if follow:
        args.remove('--follow')
    for o in list(opts):
        if o in args:
            k = args.index(o)
            opts[o] = args[k + 1] if k + 1 < len(args) else sys.exit(f"{o} needs a value")
            del args[k:k + 2]
    lst = '--list' in args
    if lst:
        args.remove('--list')
    if len(args) != 2:
        sys.exit(__doc__.split('\n\n')[0])
    path, bpm = args[0], float(args[1])
    takes = takes_of(path)
    if lst or opts['--take'] is None:
        for i, t in enumerate(takes, 1):
            on = [c[0] for c in chords_of(t)]
            if len(on) > 1:
                print(f"take {i}: {len(t)} notes, {on[-1] - on[0]:.0f} s, fit at {bpm:g} bpm {grid_fit(on, bpm):.0%} (chance is about 50%)")
        return
    st = notate(path, bpm, int(opts['--take']) - 1, opts['--out'] or os.path.dirname(os.path.abspath(path)), int(opts['--split']), tuple(int(x) for x in opts['--grids'].split(',')), follow)
    print(f"{st['out']}\n  {st['bars']} bars, {st['notes']} notes in {st['chords']} chords, {st['seconds']:.0f} s; grid fit {st['fit']:.0%}; "
          f"best-fitting tempo {st['best']:g} bpm")
    for p in st['per']:
        print(f"  grid {p['unit']} ({'eighths' if p['unit'] == 2 else 'sixteenths' if p['unit'] == 1 else ''}): {p['pieces']} written notes, {p['ties']} tied, "
              f"{p['short']} sixteenth or shorter, {p['rests']} rests; {p['cut']} held note(s) cut short")
        if follow:
            print(f"     onsets the grid predicted within a quarter step: fixed {p['fixed_fit']:.0%}, following {p['follow_fit']:.0%} (chance about 50%); "
                  f"tempo reached {p['bpm_range'][0]:.0f}-{p['bpm_range'][1]:.0f} bpm; by the last note the followed grid is {p['end_shift']:+d} sixteenths from the fixed one")
        else:
            print(f"     onsets within a quarter step of the fixed grid: {p['fixed_fit']:.0%} (chance about 50%)")


if __name__ == '__main__':
    main()
