#!/usr/bin/env python3
"""Melody-anchored transcription of a live MIDI performance into MusicXML.

Library used by run.py (which reads a folder and writes <stem>_transcribed.mxl plus a report).

Project: Clean the Play (melody-anchored MIDI transcription)
Status: active
Needs: pip: mido (through notes_lib)
"""
import sys, os, json, math, copy, statistics
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from notes_lib import read_notes, nn
from align_lib import parse_score, make_clusters, align
from markers import split_takes

# ----------------------------------------------------------------------------- parameters
LEAD_WINDOW = 0.25        # s: bass/inner note struck this close BEFORE the melody note joins its chord
AFTER_WINDOW = 0.15       # s: a lower note struck this close AFTER it joins that chord (later = moving accompaniment)
MAX_PRESTRIKES = 1        # chords struck in one pause that may fold into the next melody chord
SHIFT_SLOTS = 1           # a colliding extra may move this many eighths to a free slot
QUIET_VEL = 20            # isolated extras at or below this velocity are treated as accidental touches
MAX_NOTES = 4             # polyphony cap
MIN_COVERAGE = 0.60       # fraction of a measure's melody notes that must be matched by the right pitch
TIMING_TOL_BEATS = 1.0    # max deviation of a melody-anchored chord from steady local tempo
MIN_RUN_ANCHORS = 3       # runs shorter than this are logged as false starts and not notated
SPB_MIN, SPB_MAX = 0.25, 3.0   # plausible seconds per beat (240..20 bpm)
PAUSE_MIN_S = 1.0         # a gap between melody notes is a pause if it runs this much over the run's own tempo...
PAUSE_RATIO = 2.0         # ...and is more than this many times as long as that tempo predicts
GRID = 0.5                # beats; eighth note

SHARP_SPELL = {0: ('C', 0), 1: ('C', 1), 2: ('D', 0), 3: ('D', 1), 4: ('E', 0), 5: ('F', 0), 6: ('F', 1),
               7: ('G', 0), 8: ('G', 1), 9: ('A', 0), 10: ('A', 1), 11: ('B', 0)}
FLAT_SPELL = {0: ('C', 0), 1: ('D', -1), 2: ('D', 0), 3: ('E', -1), 4: ('E', 0), 5: ('F', 0), 6: ('G', -1),
              7: ('G', 0), 8: ('A', -1), 9: ('A', 0), 10: ('B', -1), 11: ('B', 0)}


def make_spell(info):
    """Pitch-class spelling: as the benchmark spells it, else by the key's sharp/flat side."""
    base = FLAT_SPELL if info['fifths'] < 0 else SHARP_SPELL
    return {pc: info['spell'].get(pc, base[pc]) for pc in range(12)}


def theil_sen(pts):
    """pts: list of (beat, time). Returns (intercept, slope) robustly."""
    sl = []
    for i in range(len(pts)):
        for j in range(i + 1, len(pts)):
            db = pts[j][0] - pts[i][0]
            if abs(db) > 1e-9:
                sl.append((pts[j][1] - pts[i][1]) / db)
    s = statistics.median(sl)
    a = statistics.median([t - s * b for b, t in pts])
    return a, s


def rnd_grid(x, g=GRID):
    return math.floor(x / g + 0.5) * g


# ----------------------------------------------------------------------------- core
def analyse_file(midi_path, flat, fim):
    """Split the file into takes at markers and analyse each take against the benchmark. Notes match by pitch class
    (the take may be in any octave) and stay in the octave as played, so off is always 0. Returns (0, [take analyses], file log)."""
    notes, _, _ = read_notes(midi_path)
    takes, flog = split_takes(notes)
    cls = [make_clusters(t) for t in takes]
    off = 0
    res = [align(cl, flat, fim, off) for cl in cls]
    As = [analyse_take(cl, flat, off, cost, path, ti) for ti, (cl, (cost, path)) in enumerate(zip(cls, res))]
    return off, As, flog


def analyse_take(cl, flat, off, cost, path, take):
    N = len(cl)
    log = []   # human-readable notes about dropped / merged stuff

    # A held melody note is often re-struck with each chord change (same top note, one chord per bar).
    # The melody note is the FIRST such strike; the later ones are re-struck accompaniment.
    path = [list(x) for x in path]
    prev_anchor = -1
    for j in range(N):
        if path[j][1] != 0:
            continue
        first = next((q for q in range(prev_anchor + 1, j)
                      if path[q][1] == 1 and cl[q]['top'] == cl[j]['top'] and cl[q]['vmax'] > QUIET_VEL), None)
        if first is not None:
            path[first], path[j] = [path[j][0], 0], [path[j][0], 1]
            log.append(f"{cl[first]['t0']:.2f}s: first strike of a re-struck held note taken as the melody note")
        prev_anchor = first if first is not None else j
    path = [tuple(x) for x in path]

    anchor_js = [j for j in range(N) if path[j][1] == 0]
    extra_js = [j for j in range(N) if path[j][1] == 1]
    kof = {j: path[j][0] for j in anchor_js}

    # chord content (pitch -> velocity) per anchor
    chord = {j: {n[2]: n[3] for n in cl[j]['notes']} for j in anchor_js}

    # ---- classify extras
    free_extras = []
    for j in extra_js:
        c = cl[j]
        prev_a = max([a for a in anchor_js if a < j], default=None)
        next_a = min([a for a in anchor_js if a > j], default=None)
        if next_a is not None and cl[next_a]['t0'] - c['t0'] <= LEAD_WINDOW and c['top'] < cl[next_a]['top']:
            for n in c['notes']:
                chord[next_a].setdefault(n[2], n[3])
            log.append(f"{c['t0']:.2f}s: {', '.join(nn(n[2]) for n in c['notes'])} struck just before the melody note; merged into that chord")
            continue
        if c['vmax'] <= QUIET_VEL:
            log.append(f"{c['t0']:.2f}s: {', '.join(nn(n[2]) for n in c['notes'])} (velocity {c['vmax']}) treated as an accidental touch and dropped")
            continue
        if prev_a is not None and c['t0'] - cl[prev_a]['t0'] <= AFTER_WINDOW and c['top'] < cl[prev_a]['top']:
            for n in c['notes']:
                chord[prev_a].setdefault(n[2], n[3])
            log.append(f"{c['t0']:.2f}s: {', '.join(nn(n[2]) for n in c['notes'])} struck just after the melody note; merged into that chord")
            continue
        free_extras.append(j)

    # ---- cap chords at MAX_NOTES
    for j in anchor_js:
        ch = chord[j]
        if len(ch) > MAX_NOTES:
            top = max(ch)
            bass = min(ch)
            rest = sorted([p for p in ch if p not in (top, bass)], key=lambda p: -ch[p])
            keep = [top, bass] + rest[:MAX_NOTES - 2]
            dropped = [p for p in ch if p not in keep]
            chord[j] = {p: ch[p] for p in keep}
            log.append(f"{cl[j]['t0']:.2f}s: chord had {len(ch)} notes; dropped {', '.join(nn(p) for p in dropped)}")

    # ---- runs (contiguous advancing stretches)
    runs = []
    for j in anchor_js:
        if runs and kof[j] - kof[runs[-1][-1]] in (1, 2, 3):
            runs[-1].append(j)
        else:
            runs.append([j])

    # file-level fallback tempo
    ds = []
    for r in runs:
        for a, b in zip(r, r[1:]):
            if kof[b] - kof[a] == 1:
                db = flat[kof[b]]['beat'] - flat[kof[a]]['beat']
                ds.append((cl[b]['top_on'] - cl[a]['top_on']) / db)
    spb0 = statistics.median(ds) if ds else 1.0

    return dict(take=take, cl=cl, off=off, cost=cost, path=path, chord=chord, kof=kof, runs=runs,
                free_extras=free_extras, log=log, spb0=spb0, ncl=N)


def resolve_slots(extras, events, mlen):
    """Give every extra of a bar a slot. A slot already taken (by a melody chord or another extra) sends
    the extra to the nearest free eighth within SHIFT_SLOTS of its snapped slot; if none is free it is
    merged into the chord already there. `events` holds the melody-anchored chords; returns the extras
    that stand as their own chord, and a note for each merge."""
    taken = {e['start']: e for e in events}
    kept, notes = [], []
    for e in sorted(extras, key=lambda e: (e['true'], not e.get('pre'))):
        if e.get('pre') and e['start'] in taken:
            # struck during a pause before the melody note: part of that note's chord, never above it
            host = taken[e['start']]
            top = max(host['pitches'])
            add = [p for p in e['pitches'] if p <= top]
            merged = sorted(set(host['pitches']) | set(add))
            if len(merged) > MAX_NOTES:
                keep = {max(merged), min(merged)}
                for p in merged:
                    if len(keep) < MAX_NOTES:
                        keep.add(p)
                merged = sorted(keep)
            host['pitches'] = merged
            notes.append("chord struck in a pause before the melody note was merged into it")
            continue
        if e['start'] not in taken:
            taken[e['start']] = e
            kept.append(e)
            continue
        cands = [e['start'] + d * GRID for d in range(-SHIFT_SLOTS, SHIFT_SLOTS + 1) if d]
        cands = [c for c in cands if 0 <= c <= mlen - GRID and c not in taken]
        if cands:
            c = min(cands, key=lambda c: abs(c - e['true']))
            e['moved_from'], e['start'] = e['start'], c
            taken[c] = e
            kept.append(e)
            continue
        host = taken[e['start']]
        merged = sorted(set(host['pitches']) | set(e['pitches']))
        if len(merged) > MAX_NOTES:
            keep = {max(merged), min(merged)}
            for p in merged:
                if len(keep) < MAX_NOTES:
                    keep.add(p)
            merged = sorted(keep)
        host['pitches'] = merged
        notes.append("extra chord merged into the chord at beat %.1f" % (1 + host['start']))
    return kept, notes


def build_instances(A, flat, measures):
    cl, chord, kof, runs = A['cl'], A['chord'], A['kof'], A['runs']
    off = A['off']
    out = []          # output measure instances in performance order
    stray = []
    first_notated = True
    for ri, run in enumerate(runs):
        if len(run) < MIN_RUN_ANCHORS:
            stray.append(f"{cl[run[0]]['t0']:.2f}s: false start of {len(run)} note(s) at score {'m.' if flat[kof[run[0]]]['measure'] != 'pickup' else ''}{flat[kof[run[0]]]['measure']}; not notated")
            continue
        # anchors
        anc = []
        for j in run:
            f = flat[kof[j]]
            anc.append(dict(j=j, t=cl[j]['top_on'], b=f['beat'], k=kof[j], f=f))
        # enforce increasing times
        for i in range(1, len(anc)):
            if anc[i]['t'] <= anc[i - 1]['t']:
                anc[i]['t'] = anc[i - 1]['t'] + 1e-3
        # the run's own tempo, and the pauses (rubato / breaths) that interrupt it
        ratios = [(b['t'] - a['t']) / (b['b'] - a['b']) for a, b in zip(anc, anc[1:]) if b['b'] - a['b'] >= 0.5]
        s_run = statistics.median(ratios) if ratios else A['spb0']
        seg = 0
        pause_before = {}      # index into anc of the first note after a pause -> pause length in s
        for i in range(1, len(anc)):
            exp = (anc[i]['b'] - anc[i - 1]['b']) * s_run
            gap = anc[i]['t'] - anc[i - 1]['t']
            if gap - exp > PAUSE_MIN_S and gap > PAUSE_RATIO * exp:
                seg += 1
                pause_before[i] = gap - exp
            anc[i]['seg'] = seg
        anc[0]['seg'] = 0

        def place_extra(t):
            """(beat, pre): a chord struck inside a pause is timed from the note before it at the run's
            tempo; if that overruns the next melody note it is a pre-strike of that note (pre=True)."""
            for i in range(1, len(anc)):
                if t <= anc[i]['t']:
                    if i in pause_before:
                        b = anc[i - 1]['b'] + (t - anc[i - 1]['t']) / s_run
                        if b >= anc[i]['b'] - GRID / 2:
                            return anc[i]['b'], i
                        return b, None
                    break
            return beat_of(t), None

        def beat_of(t, anc=anc):
            if len(anc) == 1:
                return anc[0]['b'] + (t - anc[0]['t']) / A['spb0']
            if t <= anc[0]['t']:
                s = (anc[1]['t'] - anc[0]['t']) / (anc[1]['b'] - anc[0]['b'])
                return anc[0]['b'] + (t - anc[0]['t']) / s
            if t >= anc[-1]['t']:
                s = (anc[-1]['t'] - anc[-2]['t']) / (anc[-1]['b'] - anc[-2]['b'])
                return anc[-1]['b'] + (t - anc[-1]['t']) / s
            for i in range(1, len(anc)):
                if t <= anc[i]['t']:
                    t0, t1, b0, b1 = anc[i - 1]['t'], anc[i]['t'], anc[i - 1]['b'], anc[i]['b']
                    return b0 + (b1 - b0) * (t - t0) / (t1 - t0)
        mi0 = anc[0]['f']['mi']
        mi1 = anc[-1]['f']['mi']
        first_j, last_j = run[0], run[-1]
        if first_notated and mi0 > 0:
            # the take did not line up with the benchmark's opening: its first bar is skipped
            m0 = measures[0]
            out.append(dict(run=ri, score_m=m0['label'], mi=0, ok=False, flags=[], events=[],
                            reasons=["take did not line up with the benchmark's opening"],
                            n_expected=len(m0['attacks']), n_good=0, n_wrong=0, bpm=None,
                            maxdev=None, early=[], t0=None, take=A['take'], pause=None))
        first_notated = False

        # free extras that sit between two anchors of this run
        run_extras = [j for j in A['free_extras'] if first_j < j < last_j]
        for j in A['free_extras']:
            if not (first_j < j < last_j):
                nxt = [r for r in runs if r[0] > j]
                prv = [r for r in runs if r[-1] < j]
        # place every free extra of this run: bar and eighth slot from the time map. An extra that
        # rounds onto the bar line belongs on beat 1 of the next bar, not nowhere.
        placed = {}
        for j in run_extras:
            tb, pre = place_extra(cl[j]['top_on'])
            mj = next((i for i in range(mi0, mi1 + 1)
                       if measures[i]['start'] <= tb < measures[i]['start'] + measures[i]['len']), None)
            if mj is None:
                continue
            if pre is not None:
                st = anc[pre]['f']['pos']       # exactly the melody chord's own slot
            else:
                st = rnd_grid(tb - measures[mj]['start'])
            if st >= measures[mj]['len']:
                if mj + 1 <= mi1:
                    mj, st = mj + 1, 0.0
                else:
                    st = measures[mj]['len'] - GRID
            placed.setdefault(mj, []).append(dict(
                pre=pre is not None, start=st, true=tb - measures[mj]['start'], pitches=sorted(n[2] for n in cl[j]['notes'])[:MAX_NOTES],
                top_on=cl[j]['top_on'], top_off=cl[j]['top_off'], kind='extra', j=j))
        for mi in range(mi0, mi1 + 1):
            m = measures[mi]
            expected = m['attacks']
            mlen = m['len']
            in_m = [a for a in anc if a['f']['mi'] == mi]
            good = [a for a in in_m if (cl[a['j']]['top'] - off - a['f']['midi']) % 12 == 0]
            wrong = [a for a in in_m if a not in good]
            flags, reasons = [], []
            matched_pos = {a['f']['pos'] for a in in_m}
            missing = [e for e in expected if e['pos'] not in matched_pos]
            cov = len(good) / len(expected) if expected else 1.0   # a bar of tied notes has nothing to match
            if cov < MIN_COVERAGE:
                reasons.append(f"only {len(good)} of {len(expected)} melody notes found")
            # timing vs steady local tempo (robust fit over this bar +-1 bar of the same run)
            win = [a for a in anc if mi - 1 <= a['f']['mi'] <= mi + 1]
            bpm, maxdev = None, None
            devs = {}
            # a tied-through bar has no melody attack of its own, so there is nothing in it to time
            # the fit never reaches across a pause: each side of it is judged on its own tempo
            if expected:
                for sg in sorted({a['seg'] for a in in_m}):
                    w = [a for a in win if a['seg'] == sg]
                    if len(w) < 3:
                        continue
                    a0, sl = theil_sen([(a['b'], a['t']) for a in w])
                    if sl <= 0:
                        continue
                    bpm = 60.0 / sl
                    for a in in_m:
                        if a['seg'] == sg:
                            devs[a['k']] = (a['t'] - (a0 + sl * a['b'])) / sl
                    if not (SPB_MIN <= sl <= SPB_MAX):
                        reasons.append(f"implausible tempo ({bpm:.0f} bpm)")
                if devs:
                    maxdev = max(abs(v) for v in devs.values())
                    if maxdev / m['felt'] > TIMING_TOL_BEATS:
                        reasons.append(f"timing off by {maxdev / m['felt']:.1f} beats from steady tempo")
            pause_note = None
            for a in in_m:
                i = anc.index(a)
                if i in pause_before:
                    pause_note = f"pause of {pause_before[i]:.1f} s before beat {1 + a['f']['pos']:g}"
                    break
            # one chord struck in a pause is a pre-strike of the melody note; several are a moving
            # figure whose beats cannot be told, so the bar is left blank instead of collapsing them
            n_pre = sum(1 for e in placed.get(mi, []) if e.get('pre'))
            if n_pre > MAX_PRESTRIKES:
                reasons.append(f"{n_pre} chords struck in a pause before this bar's melody note; their beats cannot be placed")
            # events
            events = []
            for a in in_m:
                ch = chord[a['j']]
                events.append(dict(start=a['f']['pos'], pitches=sorted(ch), top_on=cl[a['j']]['top_on'],
                                   top_off=cl[a['j']]['top_off'], kind='melody', k=a['k']))
            ex, merge_notes = resolve_slots(placed.get(mi, []), events, mlen)
            events.extend(ex)
            flags.extend(merge_notes)
            ok = not reasons
            # wrong notes / missing melody notes (informational)
            for a in wrong:
                played = nn(cl[a['j']]['top'] - off)
                flags.append(f"{played[:-1]} played where score has {nn(a['f']['midi'])[:-1]}")
            if ok and missing:
                flags.append("melody note(s) not played: " + ", ".join(nn(e['midi'])[:-1] for e in missing))
            for e in events:
                if e['kind'] != 'extra':
                    continue
                if e.get('moved_from') is not None:
                    flags.append("extra chord kept at beat %.1f (moved from %.1f)" % (1 + e['start'], 1 + e['moved_from']))
                else:
                    flags.append("extra chord kept at beat %.1f" % (1 + e['start']))
            early = []
            for a in in_m:
                d = devs.get(a['k'])
                d = None if d is None else d / m['felt']
                if d is not None and abs(d) >= 0.5:
                    early.append(f"{nn(a['f']['midi'])[:-1]}@{1+a['f']['pos']:g} {'late' if d>0 else 'early'} {abs(d):.1f}b")
            # durations
            if ok:
                events.sort(key=lambda e: e['start'])
                for i, e in enumerate(events):
                    raw = beat_of(e['top_off']) - beat_of(e['top_on'])
                    d = max(GRID, rnd_grid(raw))
                    nxt = events[i + 1]['start'] if i + 1 < len(events) else mlen
                    e['dur'] = min(d, nxt - e['start'], mlen - e['start'])
            out.append(dict(run=ri, score_m=m['number'], mi=mi, ok=ok, reasons=reasons, flags=flags,
                            events=events if ok else [], n_expected=len(expected), n_good=len(good),
                            n_wrong=len(wrong), bpm=bpm, maxdev=maxdev, early=early,
                            t0=in_m[0]['t'] if in_m else None, take=A['take'], pause=pause_note))
    return out, stray


# ----------------------------------------------------------------------------- MusicXML writing
def is_tempo_dir(d):
    return d.find('.//metronome') is not None or d.find('sound[@tempo]') is not None


def strip_layout(el):
    for e in el.iter():
        for k in list(e.attrib):
            if k.startswith('default-') or k.startswith('relative-') or k in ('width',):
                del e.attrib[k]


def legal_split(d):
    """Split a duration in sixteenths (quarter=4) into legal note values; callers scale to the score's divisions."""
    vals = [32, 24, 16, 12, 8, 6, 4, 3, 2, 1]
    out = []
    while d > 0:
        for v in vals:
            if v <= d:
                out.append(v)
                d -= v
                break
    return out


def bench_pieces(elem, src_div):
    """How the benchmark writes each note of one bar: {onset in sixteenths: (pitch class, [length of each tied piece in sixteenths])}.
    A note held across an in-bar tie ('two tied eighths') has several pieces; a plain note has one. Only the part of the note
    inside this bar is counted. Tuplets and anything not a whole number of sixteenths are left out (the caller falls back)."""
    out = {}
    pos = 0
    chain = None
    for n in elem.findall('note'):
        if n.find('chord') is not None:
            continue
        dur = int(n.find('duration').text)
        if n.find('rest') is None:
            if (dur * 4) % src_div or n.find('time-modification') is not None:
                chain = None
            else:
                d16 = dur * 4 // src_div
                p = n.find('pitch')
                pc = (12 * (int(p.findtext('octave')) + 1) + {'C': 0, 'D': 2, 'E': 4, 'F': 5, 'G': 7, 'A': 9, 'B': 11}[p.findtext('step')]
                      + int(p.findtext('alter') or 0)) % 12
                ties = {t.get('type') for t in n.findall('tie')}
                if chain is not None and 'stop' in ties and chain[0] == pc:
                    out[chain[2]][1].append(d16)
                else:
                    chain = (pc, None, pos * 4 // src_div) if (pos * 4) % src_div == 0 else None
                    if chain:
                        out[chain[2]] = (pc, [d16])
                if chain and 'start' not in ties:
                    chain = None
        else:
            chain = None
        pos += dur
    return out


TYPE = {1: ('16th', 0), 2: ('eighth', 0), 3: ('eighth', 1), 4: ('quarter', 0), 6: ('quarter', 1),
        8: ('half', 0), 12: ('half', 1), 16: ('whole', 0), 24: ('whole', 1), 32: ('breve', 0)}


def note_el(parent, pitches, dur, spell, tie_start=False, tie_stop=False, div=4):
    first = True
    for p in pitches:
        n = ET.SubElement(parent, 'note')
        if not first:
            ET.SubElement(n, 'chord')
        step, alter = spell[p % 12]
        pe = ET.SubElement(n, 'pitch')
        ET.SubElement(pe, 'step').text = step
        if alter:
            ET.SubElement(pe, 'alter').text = str(alter)
        # octave belongs to the written letter (B#/Cb cross the octave line)
        ET.SubElement(pe, 'octave').text = str((p - alter) // 12 - 1)
        ET.SubElement(n, 'duration').text = str(dur * div // 4)
        if tie_stop:
            ET.SubElement(n, 'tie').set('type', 'stop')
        if tie_start:
            ET.SubElement(n, 'tie').set('type', 'start')
        ET.SubElement(n, 'voice').text = '1'
        ty, dots = TYPE[dur]
        ET.SubElement(n, 'type').text = ty
        if dots:
            ET.SubElement(n, 'dot')
        if tie_start or tie_stop:
            nt = ET.SubElement(n, 'notations')
            if tie_stop:
                ET.SubElement(nt, 'tied').set('type', 'stop')
            if tie_start:
                ET.SubElement(nt, 'tied').set('type', 'start')
        first = False


def rest_el(parent, dur, div=4):
    n = ET.SubElement(parent, 'note')
    ET.SubElement(n, 'rest')
    ET.SubElement(n, 'duration').text = str(dur * div // 4)
    ET.SubElement(n, 'voice').text = '1'
    ty, dots = TYPE[dur]
    ET.SubElement(n, 'type').text = ty
    if dots:
        ET.SubElement(n, 'dot')


def words_dir(parent, text, placement='below'):
    d = ET.SubElement(parent, 'direction')
    d.set('placement', placement)
    dt = ET.SubElement(d, 'direction-type')
    w = ET.SubElement(dt, 'words')
    w.set('font-size', '8')
    w.text = text


def attributes_el(m, prev, first, clef_octave=None, div=4):
    """<attributes> for a bar, or None when nothing changes from `prev` (a measure dict).
    First bar of the part gets divisions and clef as well."""
    key_changed = first or prev['fifths'] != m['fifths']
    time_changed = first or (prev['beats'], prev['beat_type']) != (m['beats'], m['beat_type'])
    if not (key_changed or time_changed):
        return None
    at = ET.Element('attributes')
    if first:
        ET.SubElement(at, 'divisions').text = str(div)
    if key_changed:
        ET.SubElement(ET.SubElement(at, 'key'), 'fifths').text = str(m['fifths'])
    if time_changed:
        t = ET.SubElement(at, 'time')
        ET.SubElement(t, 'beats').text = str(m['beats'])
        ET.SubElement(t, 'beat-type').text = str(m['beat_type'])
    if first:
        c = ET.SubElement(at, 'clef')
        ET.SubElement(c, 'sign').text = 'G'
        ET.SubElement(c, 'line').text = '2'
        if clef_octave:
            ET.SubElement(c, 'clef-octave-change').text = str(clef_octave)
    return at


MARKER_LABEL = 'take marker'
MARKER_SPELL = {0: ('C', 0), 4: ('E', 0), 7: ('G', 0)}


def take_marker_bars(num, m, prev, div, spell):
    """The two bars between takes, as (P1 bar, P1 bar, P2 bar, P2 bar) numbered num and num+1. Each is a full bar of the
    benchmark's meter (m): P1 holds two bar rests; P2 holds a C major chord (C4 E4 G4) filling the first bar, then a bar rest."""
    total = m['beats'] * 16 // m['beat_type']          # sixteenths in a full bar (a whole note in 4/4)
    out = []
    for part in ('P1', 'P2'):
        for k in (0, 1):
            me = ET.Element('measure')
            me.set('number', str(num + k))
            at = attributes_el(m, prev, False, div=div) if k == 0 else None
            if at is not None:
                me.append(at)
            if part == 'P2' and k == 0:
                words_dir(me, MARKER_LABEL)
                parts = legal_split(total)
                for j, v in enumerate(parts):
                    note_el(me, [60, 64, 67], v, MARKER_SPELL, tie_start=j < len(parts) - 1, tie_stop=j > 0, div=div)
            else:
                nt = ET.SubElement(me, 'note')
                ET.SubElement(nt, 'rest').set('measure', 'yes')
                ET.SubElement(nt, 'duration').text = str(total * div // 4)
                ET.SubElement(nt, 'voice').text = '1'
            out.append(me)
    return tuple(out)


def piano_measure(num, m, inst, label_note, spell, prev, first, div=4, src_div=None):
    """m: the benchmark measure this bar copies (its length and meter apply)."""
    me = ET.Element('measure')
    me.set('number', str(num))
    if m['implicit']:
        me.set('implicit', 'yes')
    at = attributes_el(m, prev, first, clef_octave=-1, div=div)
    if at is not None:
        me.append(at)
    texts = []
    if label_note:
        texts.append(label_note)
    if not inst['ok']:
        texts.append('SKIPPED: ' + '; '.join(inst['reasons']))
    else:
        texts.extend(inst['flags'])
    if texts:
        words_dir(me, ' | '.join(texts))
    total = int(round(m['len'] * 4))
    if not inst['ok'] or not inst['events']:
        n = ET.SubElement(me, 'note')
        r = ET.SubElement(n, 'rest')
        r.set('measure', 'yes')
        ET.SubElement(n, 'duration').text = str(total * div // 4)
        ET.SubElement(n, 'voice').text = '1'
        return me
    pos = 0
    evs = inst['events']
    bench = bench_pieces(m['elem'], src_div) if src_div else {}
    for i, e in enumerate(evs):
        s = max(pos, int(round(e['start'] * 4)))
        # round the end point, not the length, so rounding never makes a note overrun or leave a bar short
        end = int(round((e['start'] + e['dur']) * 4))
        nxt = int(round(evs[i + 1]['start'] * 4)) if i + 1 < len(evs) else total
        d = max(1, min(end, nxt, total) - s)
        if s > pos:
            for v in legal_split(s - pos):
                rest_el(me, v, div)
        parts = legal_split(d)
        bp = bench.get(s)
        # the same note as the benchmark's (same start, same pitch class on top, same length): notate it as the benchmark does,
        # e.g. two tied eighths rather than one quarter
        if bp and bp[0] == max(e['pitches']) % 12 and sum(bp[1]) == d and all(v in TYPE for v in bp[1]):
            parts = bp[1]
        for i, v in enumerate(parts):
            note_el(me, e['pitches'], v, spell, tie_start=i < len(parts) - 1, tie_stop=i > 0, div=div)
        pos = s + d
    if pos < total:
        for v in legal_split(total - pos):
            rest_el(me, v, div)
    return me


def drop_ties(mel, kind):
    """Cut a tie that crosses the bar line with nothing to join: a 'start' on the bar's last
    note, or a 'stop' on its first note. Ties inside the bar are left alone."""
    notes = [n for n in mel.findall('note') if n.find('rest') is None]
    if not notes:
        return
    nt = notes[-1] if kind == 'start' else notes[0]
    for tie in nt.findall('tie'):
        if tie.get('type') == kind:
            nt.remove(tie)
    nots = nt.find('notations')
    if nots is not None:
        for td in nots.findall('tied'):
            if td.get('type') == kind:
                nots.remove(td)
        if len(nots) == 0:
            nt.remove(nots)


def build_score(measures, insts, title, info, breaks=None):
    spell = make_spell(info)
    # the output needs a sixteenth to be a whole number of divisions: scale the benchmark's up (1->4, 2->4, 3->12, 6->12) when it is not
    src_div = info['divisions']
    out_div = src_div * (4 // math.gcd(src_div, 4))     # smallest multiple of the benchmark's divisions that holds a sixteenth
    sc = ET.Element('score-partwise')
    sc.set('version', '4.0')
    work = ET.SubElement(sc, 'work')
    ET.SubElement(work, 'work-title').text = title
    ident = ET.SubElement(sc, 'identification')
    enc = ET.SubElement(ident, 'encoding')
    ET.SubElement(enc, 'software').text = 'Claude (melody-anchored MIDI transcription)'
    pl = ET.SubElement(sc, 'part-list')
    inst_name, inst_prog = info.get('instrument') or (None, None)     # part 1 keeps the benchmark's own instrument
    for pid, nm, prog in (('P1', inst_name or 'Melody (benchmark)', inst_prog or 53), ('P2', 'Piano (live transcription)', 1)):
        sp = ET.SubElement(pl, 'score-part')
        sp.set('id', pid)
        ET.SubElement(sp, 'part-name').text = nm
        mi = ET.SubElement(sp, 'midi-instrument')
        mi.set('id', pid + '-I1')
        ET.SubElement(mi, 'midi-channel').text = '1' if pid == 'P1' else '2'
        ET.SubElement(mi, 'midi-program').text = str(prog)
    p1 = ET.SubElement(sc, 'part')
    p1.set('id', 'P1')
    p2 = ET.SubElement(sc, 'part')
    p2.set('id', 'P2')
    first_m = measures[0]['elem']
    first_clef = first_m.find('attributes/clef')
    tempo_dirs = [d for d in first_m.findall('direction') if is_tempo_dir(d)]
    prev = None
    breaks = set(breaks or ())          # indexes (0-based) of the bars that open a new take after the first
    n = 0                               # output bar number: real bars plus the two marker bars at each take change
    for i, inst in enumerate(insts, start=1):
        m = measures[inst['mi']]
        src = m['elem']
        if (i - 1) in breaks:
            mk1, mk2, pm1, pm2 = take_marker_bars(n + 1, m, prev, out_div, spell)
            p1.extend((mk1, mk2))
            p2.extend((pm1, pm2))
            n += 2
            prev = m
        n += 1
        first = n == 1
        after_break = (i - 1) in breaks
        mel = copy.deepcopy(src)
        strip_layout(mel)
        mel.set('number', str(n))
        if out_div != src_div:
            for dur_el in mel.iter('duration'):
                dur_el.text = str(int(dur_el.text) * out_div // src_div)
        # P1 is a melody-only copy: no layout, repeats/endings, chord symbols or repeated attributes/tempo
        for tag in ('print', 'barline', 'attributes', 'harmony'):
            for e in mel.findall(tag):
                mel.remove(e)
        for d in mel.findall('direction'):
            if is_tempo_dir(d):
                mel.remove(d)
        at = attributes_el(m, prev, first, div=out_div)
        if at is not None:
            if first and first_clef is not None:
                at.remove(at.find('clef'))
                at.append(copy.deepcopy(first_clef))
            mel.insert(0, at)
        if first:
            for k, d in enumerate(tempo_dirs):
                d = copy.deepcopy(d)
                strip_layout(d)
                mel.insert(1 + k, d)
        # a tie with nowhere to land (the next output bar is not the next score bar) is cut
        nxt = insts[i]['mi'] if i < len(insts) else None
        if nxt != inst['mi'] + 1 or i in breaks:
            drop_ties(mel, 'start')
        if first or after_break or insts[i - 2]['mi'] != inst['mi'] - 1:
            drop_ties(mel, 'stop')
        if i == len(insts):
            bl = ET.SubElement(mel, 'barline')
            bl.set('location', 'right')
            ET.SubElement(bl, 'bar-style').text = 'light-heavy'
        p1.append(mel)
        label = None
        if m['implicit']:
            label = 'pickup' if n > 1 else None
        elif str(inst['score_m']) != str(n):
            label = f"= score m.{inst['score_m']}"
        p2.append(piano_measure(n, m, inst, label, spell, prev, first, div=out_div, src_div=src_div))
        prev = m
    return sc


def write_xml(sc, path):
    ET.indent(sc, space='  ')
    body = ET.tostring(sc, encoding='unicode')
    hdr = ('<?xml version="1.0" encoding="UTF-8"?>\n'
           '<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 Partwise//EN" '
           '"http://www.musicxml.org/dtds/partwise.dtd">\n')
    with open(path, 'w', encoding='utf-8') as f:
        f.write(hdr + body + '\n')
