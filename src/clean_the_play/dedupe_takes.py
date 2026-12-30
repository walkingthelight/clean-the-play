#!/usr/bin/env python3
"""Deduplicate the takes of a stacked transcription into a Common staff and a Unique staff.

Usage: python3 -m clean_the_play.dedupe_takes STACK.mxl|STACK.mscz [--out DIR] [--no-bench-notation] [--no-clef-fit]      (default: next to the input, "<stem> dedup.mxl")
       python3 -m clean_the_play.dedupe_takes --all [--out DIR]    redo every transcript in _transcripts and _transcripts/_best into DIR (default _dedupe_takes)

Input: a stacked file (see README, "Output layout"): the benchmark as the first part, then every other part (or every staff of a
multi-staff part) is one take, bar for bar under the benchmark. The Unique staff of a transcript (margins.py: what was played outside
the melody) is not a take and does not vote: its notes are copied to the Unique staff here, with the extra bars they need. A hand-corrected .mscz is fine (converted with MuseScore 4).

Output: three kinds of part, all bar for bar with the benchmark.
  * Common: every note that enough takes agree on, written once. A note is (onset, pitch). In a bar played by n takes (a take
    played a bar when any note sounds in it; rests and SKIPPED bars do not vote) a note is agreed when AT LEAST HALF of those n
    takes have it (rounded up: 1 of 1, 1 of 2, 2 of 3, 2 of 4, 3 of 5). Its length is the median of the takes' lengths.
  * Unique: everything else, in its own onset and length: notes that fewer takes have, notes at an onset no one else used (a
    misaligned take), and notes the takes agree on but that are WRONG against the benchmark. The unique staff has as many voices
    as it needs; MuseScore allows four per staff, so a fifth voice opens another staff (Unique 2, ...) even for a few bars.
    A unique note that is exactly one vote short of being agreed is marked "opt." (its chord carries the mark; such notes sit in
    a chord of their own so the mark is only on them). No other labels are written.
  * The benchmark rule is hard: where the benchmark has a melody note, the top agreed note at that onset must have its pitch class,
    or it is moved to the Unique staff even if every take played it.

The Common and Unique staves then hold each note as long as the benchmark's note that starts with it and uses the benchmark's note splits and ties
(bench_notation.py; --no-bench-notation skips it). The agreed-note counts are the votes and do not change.

Notation rule: a Common / Unique staff has every note between C2 and C6 (a staff that strays is moved by whole octaves) and is written in
plain treble and bass clefs, changing clef where that saves ledger lines, never 8vb/8va (bench_notation.fit_staff; --no-clef-fit skips it).

Octaves are folded: a note is its pitch class, and every note is written at its sounding pitch at or just below the benchmark note that
sounds at that onset (so the melody stays on top), so C3 and C4 played at the same moment are one vote for C. The one exception is a take that itself
plays the same pitch class in two octaves together: its octave nearest the benchmark note is its main note, and each further octave
is a separate "doubling" note (written that many octaves from the main one), voted only by the takes that play it. The dedup staves
use a plain treble clef (no 8vb), so they line up with the benchmark.

Takes are never compared with the benchmark in any other way; Scrap staves count as takes; a file made by the old linear layout
(take marker bars) is refused.
"""
import copy
import math
import os
import re
import statistics
import sys
from bisect import bisect_left, bisect_right
import xml.etree.ElementTree as ET

from . import bench_notation, margins, mxl_io
from .align_lib import parse_score
from .music_core import attributes_el, divisions_for, grid16, legal_split, make_spell, midi_of, note_el, rest_el, tidy, words_dir

VOICES_PER_STAFF = 4      # MuseScore's limit per staff

# ----------------------------------------------------------------------------- reading the takes
def staff_notes(part, measures):
    """{staff number: [(on, dur, pitch, tie starts, tie stops, voice)]} of one part, in sixteenths from the start of the piece."""
    raw = {}
    div = None
    for mi, m in enumerate(part.findall('measure')[:len(measures)]):
        start = measures[mi]['start']
        cur = 0
        last_on = 0
        for el in m:
            if el.tag == 'attributes' and el.findtext('divisions'):
                div = int(el.findtext('divisions'))
            elif el.tag == 'backup':
                cur -= int(el.findtext('duration'))
            elif el.tag == 'forward':
                cur += int(el.findtext('duration'))
            elif el.tag == 'note':
                d = int(el.findtext('duration') or 0)
                chord = el.find('chord') is not None
                on = last_on if chord else cur
                if not chord:
                    last_on = cur
                    cur += d
                if el.find('rest') is not None or el.find('pitch') is None:
                    continue
                p = el.find('pitch')
                midi = midi_of(p)
                ties = {t.get('type') for t in el.findall('tie')}
                st = int(el.findtext('staff') or 1)
                raw.setdefault(st, []).append((grid16((start + on / div) * 4), grid16(d * 4 / div) or 1, midi,
                                               'start' in ties, 'stop' in ties, el.findtext('voice') or '1'))
    return raw


def part_events(part, measures):
    """[dict(on, dur, pitch)] of all of a part's staves, ties merged."""
    return [e for raw in staff_notes(part, measures).values() for e in merge_ties(raw)]


def read_takes(root, measures):
    """[(label, name, [event])] for every take: each part after the first, split by <staff> when a part has several.
    event = dict(on, dur, pitch) in sixteenths from the start of the piece, ties merged."""
    takes = []
    margin = margins.unique_parts(root)         # notes from outside the takes' stretches of melody: no take
    names = {sp.get('id'): (sp.findtext('part-name') or sp.get('id')) for sp in root.findall('part-list/score-part')}
    k = 0
    for part in root.findall('part')[1:]:
        if part in margin:
            continue
        raw = staff_notes(part, measures)
        for st in sorted(raw):
            k += 1
            nm = names.get(part.get('id'), f"take {k}") + (f" staff {st}" if len(raw) > 1 else '')
            m_ = re.match(r'\s*(take|scrap)\s*(\d+)', nm, re.I)
            label = (m_.group(1)[0].upper() + m_.group(2)) if m_ else f"T{k}"
            takes.append((label, nm, merge_ties(raw[st])))
    return takes


def merge_ties(raw):
    """Events from staff_notes' notes, tied ones joined. A tie stays in its voice, so two voices can hold the same pitch over a bar line."""
    events, open_ = [], {}
    for on, d, pitch, ts, tp, voice in sorted(raw):
        ev = open_.get((voice, pitch))
        if tp and ev is not None and ev['on'] + ev['dur'] == on:
            ev['dur'] += d
        else:
            ev = dict(on=on, dur=d, pitch=pitch)
            events.append(ev)
        if ts:
            open_[voice, pitch] = ev
        else:
            open_.pop((voice, pitch), None)
    return events


# ----------------------------------------------------------------------------- octave folding
def bench_pitch_at(bench_notes, on):
    """Sounding pitch of the benchmark note at or just before onset `on` (sixteenths); the first note if `on` precedes it.
    bench_notes: [(onset, midi)] sorted by onset."""
    return bench_notes[max(bisect_right(bench_notes, on, key=lambda n: n[0]) - 1, 0)][1]


def home_pitch(pc, ref):
    """The pitch of pitch class `pc` at or just below `ref` (the benchmark's pitch): the benchmark's own pitch class lands on it and the
    rest sit in the octave under it, so the melody stays the top note."""
    return ref - (ref - pc) % 12


def onset_clusters(items, tol):
    """Greedy clusters of notes by onset. items: [(take index, event)] (events have 'on' and 'pitch'). Yields (center, members): the
    center is the onset that the most takes have a note within `tol` of (ties: the earlier); the members are one strike of each pitch
    from each take, the nearest to the center (ties: the earlier), in their original order. They are removed and the next center is
    chosen from what is left, so a take that strikes a pitch twice within `tol` keeps both strikes: the second one joins or starts
    another cluster. (The same pitch written twice at one onset, in two voices, is one strike.) Scores are kept and only the ones a
    removal can change are recomputed, so this is fast on the full set of a song's takes."""
    order = sorted(range(len(items)), key=lambda k: items[k][1]['on'])
    ons = [items[k][1]['on'] for k in order]
    alive = [True] * len(order)

    def window(c):
        return range(bisect_left(ons, c - tol), bisect_right(ons, c + tol))

    def score(c):
        return len({items[order[p]][0] for p in window(c) if alive[p]})

    cand = {c: score(c) for c in set(ons)}
    while cand:
        center = max(cand, key=lambda c: (cand[c], -c))
        near = {}                                                   # (take, pitch) -> the onset of its nearest strike
        strike = lambda p: (items[order[p]][0], items[order[p]][1]['pitch'])        # noqa: E731
        for p in window(center):                                    # in time order, so a tie keeps the earlier
            if alive[p] and (strike(p) not in near or abs(ons[p] - center) < abs(near[strike(p)] - center)):
                near[strike(p)] = ons[p]
        taken = [p for p in window(center) if alive[p] and near[strike(p)] == ons[p]]
        for p in taken:
            alive[p] = False
        yield center, [items[order[p]] for p in sorted(taken, key=lambda p: order[p])]
        for c in [c for c in cand if abs(c - center) <= 2 * tol]:   # their windows overlapped the removed notes
            if any(alive[p] for p in range(bisect_left(ons, c), bisect_right(ons, c))):
                cand[c] = score(c)
            else:                                                   # no note is left at that onset
                del cand[c]


def fold_notes(takes, tol, bench_notes):
    """{(onset, written pitch): [(take index, event)]} with octaves folded (see the module docstring). Notes of one pitch class
    whose onsets are within `tol` sixteenths are one note (the onset most takes share is its onset; ties: the earlier) and a take
    votes once for it; a second strike by the same take is another note (onset_clusters). A take's own extra octaves of that pitch
    class are separate notes keyed by their written pitch."""
    by_pc = {}
    for ti, (_, _, ev) in enumerate(takes):
        for e in ev:
            by_pc.setdefault(e['pitch'] % 12, []).append((ti, e))
    out = {}
    for pc, items in by_pc.items():
        for center, grab in onset_clusters(items, tol):
            home = home_pitch(pc, bench_pitch_at(bench_notes, center))
            per_take = {}
            for ti, e in grab:
                cur = per_take.setdefault(ti, {})
                if e['pitch'] not in cur or abs(e['on'] - center) < abs(cur[e['pitch']]['on'] - center):
                    cur[e['pitch']] = e
            for ti in sorted(per_take):
                pitches = per_take[ti]
                main = min(pitches, key=lambda p: (abs(p - home), p))
                for p, e in pitches.items():
                    out.setdefault((center, home + p - main), []).append((ti, e))
    return out


# ----------------------------------------------------------------------------- voting
def bar_of(bar_starts, bar_lens, t):
    for i in range(len(bar_starts) - 1, -1, -1):
        if t >= bar_starts[i]:
            return i
    return 0


def played_bars(events, bar_starts, bar_lens):
    """The bars in which any note of this take sounds."""
    out = set()
    for e in events:
        for i, (s, n) in enumerate(zip(bar_starts, bar_lens)):
            if e['on'] < s + n and e['on'] + e['dur'] > s:
                out.add(i)
    return out


def median_length(durs):
    """The median of some takes' lengths, in whole sixteenths; to the 32nd when one of them has a 32nd."""
    if all(d == int(d) for d in durs):
        return max(1, round(statistics.median(durs)))
    return tidy(max(0.5, round(statistics.median(durs) * 2) / 2))


def needed(n_played):
    """Votes an agreed note needs in a bar played by n_played takes: at least half of them (rounded up), never fewer than one."""
    return max(1, (n_played + 1) // 2)


def vote(takes, bar_starts, bar_lens, bench_attacks, bench_notes=None, tol=0):
    """takes: [(label, name, events)]; bench_attacks: {onset in sixteenths: pitch class} of the benchmark's melody notes.
    bench_notes [(onset, midi)] turns octave folding on (fold_notes; tol = onset tolerance in sixteenths); without it notes are exact pitches.
    Returns (common, unique, stats). common: [dict(on, dur, pitches)]; unique: [dict(on, dur, pitch, takes)] with
    notscore=True on a note the takes agreed on but the benchmark does not have; opt=True on a note one vote short of agreed."""
    played = [played_bars(ev, bar_starts, bar_lens) for _, _, ev in takes]
    n_played = [sum(1 for p in played if i in p) for i in range(len(bar_starts))]
    if bench_notes:
        by_note = fold_notes(takes, tol, bench_notes)         # (on, written pitch) -> [(take index, event)]
    else:
        by_note = {}
        for ti, (_, _, ev) in enumerate(takes):
            for e in ev:
                by_note.setdefault((e['on'], e['pitch']), []).append((ti, e))
    agreed, rest = {}, []
    for (on, pitch), voters in by_note.items():
        b = bar_of(bar_starts, bar_lens, on)
        if len(voters) >= needed(n_played[b]):
            agreed.setdefault(on, {})[pitch] = voters
        else:
            rest.append((on, pitch, voters, False, len(voters) == needed(n_played[b]) - 1))
    stats = dict(moved_not_score=0)
    for on in sorted(agreed):
        # the hard rule: at a benchmark melody note the top agreed note must be that pitch class
        if on in bench_attacks and agreed[on]:
            top = max(agreed[on])
            if top % 12 != bench_attacks[on]:
                rest.append((on, top, agreed[on].pop(top), True, False))
                stats['moved_not_score'] += 1
    common = []
    ons = sorted(o for o in agreed if agreed[o])
    for i, on in enumerate(ons):
        durs = [e['dur'] for voters in agreed[on].values() for _, e in voters]
        d = median_length(durs)
        if i + 1 < len(ons):
            d = tidy(min(d, ons[i + 1] - on))
        common.append(dict(on=on, dur=d, pitches=sorted(agreed[on])))
    unique = {}
    for on, pitch, voters, notscore, opt in rest:
        for ti, e in voters:
            u = unique.setdefault((on, e['dur'], pitch), dict(on=on, dur=e['dur'], pitch=pitch, takes=set(), notscore=False, opt=opt))
            u['takes'].add(takes[ti][0])
            u['notscore'] = u['notscore'] or notscore
    return common, sorted(unique.values(), key=lambda u: (u['on'], u['dur'], u['pitch'])), stats


def unique_lanes(unique):
    """Chords (same onset, length and opt mark) laid into lanes so that none overlaps in its lane; lane k is staff k // 4, voice k % 4 + 1.
    Returns [lane] with lane = [chord dict(on, dur, pitches, label)]."""
    chords = {}
    for u in unique:
        c = chords.setdefault((u['on'], u['dur'], u['opt']), dict(on=u['on'], dur=u['dur'], pitches=[], takes=set(), notscore=False, opt=u['opt']))
        c['pitches'].append(u['pitch'])
        c['takes'] |= u['takes']
        c['notscore'] = c['notscore'] or u['notscore']
    lanes, ends = [], []
    for key in sorted(chords):
        c = chords[key]
        c['pitches'].sort()
        c['label'] = "opt." if c['opt'] else None
        for k, end in enumerate(ends):
            if end <= c['on']:
                lanes[k].append(c)
                ends[k] = c['on'] + c['dur']
                break
        else:
            lanes.append([c])
            ends.append(c['on'] + c['dur'])
    return lanes


# ----------------------------------------------------------------------------- writing
def chord_div(chords):
    """Divisions a part needs for these chords / notes (dicts with on and dur)."""
    return divisions_for(v for c in chords for v in (c['on'], c['dur']))


def staff_part(pid, chord_voices, measures, bar_starts, bar_lens, spell, div=4):
    """One <part>: chord_voices = [voice 1 chords, voice 2 chords, ...], each chord dict(on, dur, pitches, label?).
    div: divisions per quarter (chord_div: 8 when something sits on a 32nd)."""
    part = ET.Element('part')
    part.set('id', pid)
    prev = None
    last = len(measures) - 1
    for i, m in enumerate(measures):
        s, n = bar_starts[i], bar_lens[i]
        me = ET.SubElement(part, 'measure')
        me.set('number', str(i + 1))
        if m['implicit']:
            me.set('implicit', 'yes')
        at = attributes_el(m, prev, i == 0, div=div)
        if at is not None:
            me.append(at)
        wrote = 0
        for v, chords in enumerate(chord_voices, 1):
            pieces = [(max(c['on'], s), min(c['on'] + c['dur'], s + n), c) for c in chords
                      if c['on'] < s + n and c['on'] + c['dur'] > s]
            if not pieces and not (v == 1):
                continue
            if wrote:
                bk = ET.SubElement(me, 'backup')
                ET.SubElement(bk, 'duration').text = str(n * div // 4)
            wrote += 1
            before = len(me)
            if not pieces:
                nt = ET.SubElement(me, 'note')
                ET.SubElement(nt, 'rest').set('measure', 'yes')
                ET.SubElement(nt, 'duration').text = str(n * div // 4)
                ET.SubElement(nt, 'voice').text = '1'
                continue
            pos = s
            hidden = []

            def gap(upto):
                nonlocal pos
                if upto > pos:
                    for d in legal_split(upto - pos):
                        k = len(me)
                        rest_el(me, d, div)
                        hidden.append(me[k])
                pos = max(pos, upto)
            for a, b, c in pieces:
                gap(a)
                if c.get('label') and c['on'] >= s:
                    words_dir(me, c['label'], placement='above')
                parts_ = legal_split(b - a)
                for j, d in enumerate(parts_):
                    note_el(me, c['pitches'], d, spell,
                            tie_start=j < len(parts_) - 1 or c['on'] + c['dur'] > s + n,
                            tie_stop=j > 0 or c['on'] < s, div=div)
                pos = b
            gap(s + n)
            for nt in list(me)[before:]:
                if nt.tag == 'note':
                    nt.find('voice').text = str(v)
                    if v > 1 and nt.find('rest') is not None:
                        nt.set('print-object', 'no')
        if i == last:
            bl = ET.SubElement(me, 'barline')
            bl.set('location', 'right')
            ET.SubElement(bl, 'bar-style').text = 'light-heavy'
        prev = m
    return part


def build(root, bench_part, measures, flat, info, takes, title, bench_match=True, clef_fit=True, margin=()):
    """The deduplicated score and its stats. margin: notes from the stacked file's own Unique staff (margins.take_out); they are not voted
    on and go on the Unique staves here, with the extra bars they need."""
    before = after = 0
    if margin:
        bench_part = copy.deepcopy(bench_part)
        measures, before, after = margins.extend(measures, margin)
        margins.pad(bench_part, measures, before, after)
    bar_starts = [round(m['start'] * 4) for m in measures]
    bar_lens = [round(m['len'] * 4) for m in measures]
    bench_attacks = {f['slot']: f['midi'] % 12 for f in flat}
    bench_notes = sorted((f['slot'], f['midi']) for f in flat)
    common, unique, stats = vote(takes, bar_starts, bar_lens, bench_attacks, bench_notes)
    voted = len(unique)
    have = {(u['on'], u['dur'], u['pitch']) for u in unique}
    unique = unique + [n for n in margins.chords(margins.clipped(margin, measures)) if (n['on'], n['dur'], n['pitch']) not in have]
    lanes = unique_lanes(unique)
    n_staves = max(1, math.ceil(len(lanes) / VOICES_PER_STAFF))
    spell = make_spell(info)
    sc = ET.Element('score-partwise')
    sc.set('version', '4.0')
    ET.SubElement(ET.SubElement(sc, 'work'), 'work-title').text = title
    enc = ET.SubElement(ET.SubElement(sc, 'identification'), 'encoding')
    ET.SubElement(enc, 'software').text = 'Clean the Play (take deduplication)'
    pl = ET.SubElement(sc, 'part-list')
    first_sp = root.find('part-list/score-part')
    if first_sp is not None:
        sp = copy.deepcopy(first_sp)
        sp.set('id', 'P1')
        pl.append(sp)
    names = ['Common'] + ['Unique' if n_staves == 1 else f"Unique {k + 1}" for k in range(n_staves)]
    for k, nm in enumerate(names, 2):
        sp = ET.SubElement(pl, 'score-part')
        sp.set('id', f"P{k}")
        ET.SubElement(sp, 'part-name').text = nm
        mi = ET.SubElement(sp, 'midi-instrument')
        mi.set('id', f"P{k}-I1")
        ET.SubElement(mi, 'midi-channel').text = '2'
        ET.SubElement(mi, 'midi-program').text = '1'
    bp = copy.deepcopy(bench_part)
    bp.set('id', 'P1')
    sc.append(bp)
    div = chord_div(common + unique)
    common_part = staff_part('P2', [common], measures, bar_starts, bar_lens, spell, div)
    held = dict(held=0, hold_stopped=0, resplit=0, skipped=0)
    chains = bench_notation.bench_chains(bp, bar_starts) if bench_match else None
    if bench_match:
        held = bench_notation.match(bp, common_part, bar_starts, bar_lens, chains)
    if clef_fit:                    # after the matching, which compares pitches
        bench_notation.fit_staff(common_part)
    sc.append(common_part)
    for k in range(n_staves):
        vs = [[dict(c, pitches=c['pitches']) for c in lane] for lane in lanes[k * VOICES_PER_STAFF:(k + 1) * VOICES_PER_STAFF]] or [[]]
        up = staff_part(f"P{k + 3}", vs, measures, bar_starts, bar_lens, spell, div)
        if bench_match:
            for k_, v_ in bench_notation.match(bp, up, bar_starts, bar_lens, chains).items():
                held[k_] += v_
        if clef_fit:
            bench_notation.fit_staff(up)
        sc.append(up)
    stats.update(takes=len(takes), common_chords=len(common), unique_notes=voted, margin_notes=len(margin), unique_staves=n_staves,
                 voices=len(lanes), bench_held=held['held'], bench_hold_stopped=held['hold_stopped'], bench_resplit=held['resplit'])
    margins.finish(sc, before, after)
    return sc, stats


def write_mxl(sc, path):
    """Write a score element to an .mxl named after the file (see mxl_io). Returns False when the file was already up to date."""
    return mxl_io.write_mxl(sc, path)


def dedupe(src, out_dir=None, bench_match=True, clef_fit=True):
    """Read a stacked file (.mxl, or .mscz converted first), write "<stem> dedup.mxl" (next to it, or in out_dir).
    Returns (output path, stats)."""
    from . import bench_convert
    return dedupe_mxl(bench_convert.resolve([src])[src], out_dir, name=os.path.splitext(os.path.basename(src))[0],
                      default_dir=os.path.dirname(os.path.abspath(src)), bench_match=bench_match, clef_fit=clef_fit)


def dedupe_mxl(readable, out_dir=None, name=None, default_dir=None, bench_match=True, clef_fit=True):
    src = name or os.path.splitext(os.path.basename(readable))[0]
    raw = mxl_io.read_member(readable)[1]
    if b'take marker' in raw:
        raise SystemExit("this is the old linear layout (take marker bars); dedupe_takes needs the stacked layout")
    return dedupe_score(ET.fromstring(raw), out_dir or default_dir or os.path.dirname(os.path.abspath(readable)), src, bench_match, clef_fit)


def dedupe_score(score_root, out_dir, stem, bench_match=True, clef_fit=True):
    """Write "<stem> dedup.mxl" in out_dir from a stacked score that is already parsed (the root element), so a caller that has just
    built the score does not have to write it out and read it back. Returns (output path, stats)."""
    margin = margins.take_out(score_root)
    root, part, measures, flat, fim, info = parse_score(score_root)
    takes = read_takes(root, measures)
    if len(takes) < 1:
        raise SystemExit("no takes found: the file needs the benchmark as the first part and at least one take after it")
    title = root.findtext('work/work-title') or stem
    sc, stats = build(root, part, measures, flat, info, takes, f"{title} (deduplicated)", bench_match, clef_fit, margin)
    out = os.path.join(out_dir, f"{stem} dedup.mxl")
    stats['unchanged'] = not write_mxl(sc, out)
    return out, stats


def main():
    args = sys.argv[1:]
    out_dir = None
    bench_match = '--no-bench-notation' not in args
    if not bench_match:
        args.remove('--no-bench-notation')
    clef_fit = '--no-clef-fit' not in args
    if not clef_fit:
        args.remove('--no-clef-fit')
    if '--out' in args:
        k = args.index('--out')
        out_dir = args[k + 1] if k + 1 < len(args) else sys.exit("--out needs a folder")
        del args[k:k + 2]
    if '--all' in args:
        import glob
        from . import paths
        args.remove('--all')
        if args:
            sys.exit(__doc__.split('\n\n')[0])
        out_dir = out_dir or str(paths.CLEAN_THE_PLAY_DEDUPES)
        os.makedirs(out_dir, exist_ok=True)
        base = str(paths.CLEAN_THE_PLAY_TRANSCRIPTS)
        files = sorted(glob.glob(os.path.join(base, '*.mxl')) + glob.glob(os.path.join(base, '_best', '*.mxl')))
        bad = []
        for f in files:
            try:
                dedupe_mxl(f, out_dir, name=os.path.splitext(os.path.basename(f))[0], bench_match=bench_match, clef_fit=clef_fit)
            except (SystemExit, Exception) as e:     # one bad file never stops the rest
                bad.append((os.path.basename(f), str(e)))
        print(f"{len(files) - len(bad)} of {len(files)} dedups written to {out_dir}")
        for n, e in bad:
            print(f"  NOT written: {n}: {e}")
        return
    if len(args) != 1:
        sys.exit(__doc__.split('\n\n')[0])
    os.makedirs(out_dir, exist_ok=True) if out_dir else None
    out, st = dedupe(os.path.abspath(args[0]), out_dir, bench_match, clef_fit)
    print(f"{out}{' (unchanged)' if st['unchanged'] else ''}\n  {st['takes']} takes; {st['common_chords']} common chords; {st['unique_notes']} unique notes on "
          f"{st['unique_staves']} staff/staves ({st['voices']} voices); {st['moved_not_score']} agreed-but-not-the-score note(s) moved to unique; "
          f"Common vs the melody: {st['bench_held']} notes held to its length ({st['bench_hold_stopped']} stopped at the next note), "
          f"{st['bench_resplit']} written with its splits")


if __name__ == '__main__':
    main()
