#!/usr/bin/env python3
"""Melody-anchored transcription of a live MIDI performance into MusicXML.

Library used by run.py (which reads a folder and writes <stem>_transcribed.mxl plus a report).
"""
import copy
import math
import statistics
import xml.etree.ElementTree as ET

from .music_core import TYPE, attributes_el, divisions_for, legal_split, make_spell, midi_of, note_el, rest_el, tidy, words_dir  # noqa: F401  (re-exported: other stages and tests import them from here)
from .notes_lib import read_notes, nn
from .align_lib import make_clusters, align
from .markers import split_takes, split_on_pauses

# ----------------------------------------------------------------------------- parameters
LEAD_WINDOW = 0.25        # s: bass/inner note struck this close BEFORE the melody note joins its chord
AFTER_WINDOW = 0.15       # s: a lower note struck this close AFTER it joins that chord (later = moving accompaniment)
MAX_PRESTRIKES = 1        # chords struck in one pause that may fold into the next melody chord
SHIFT_SLOTS = 1           # a colliding extra may move this many eighths to a free slot
QUIET_VEL = 20            # isolated extras at or below this velocity are treated as accidental touches
MAX_NOTES = 4             # polyphony cap
MIN_COVERAGE = 0.60       # fraction of a measure's melody notes that must be matched by the right pitch
TIMING_TOL_BEATS = 1.0    # max deviation of a melody-anchored chord from steady local tempo
MIN_RUN_ANCHORS = 3       # runs shorter than this are logged as false starts and not on a take staff
SPB_MIN, SPB_MAX = 0.25, 3.0   # plausible seconds per beat (240..20 bpm)
PAUSE_MIN_S = 1.0         # a gap between melody notes is a pause if it runs this much over the run's own tempo...
PAUSE_RATIO = 2.0         # ...and is more than this many times as long as that tempo predicts
GRID = 0.5                # beats; eighth note
TAIL_ANCHORS = 4          # the tempo at the melody's last note is that of this many melody notes
MIN_RUN_BARS = 6          # a stretch of fewer bars than this is logged and gets no staff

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
    takes, plog = split_on_pauses(takes)      # more than 4 s of silence = a new take
    flog = flog + plog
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
    # The same for the melody's last note when a later strike has its name in another octave (the root under a final tonic): of all the
    # strikes with that name since the note before it, the melody note is the one nearest to where the tempo puts it.
    anchors = [j for j in range(N) if path[j][1] == 0]
    for i, j in enumerate(anchors):
        lead = anchors[max(0, i - TAIL_ANCHORS):i]
        steps = [(cl[b]['top_on'] - cl[a]['top_on']) / (flat[path[b][0]]['beat'] - flat[path[a][0]]['beat'])
                 for a, b in zip(lead, lead[1:]) if 0 < path[b][0] - path[a][0] <= 3]
        if path[j][0] != len(flat) - 1 or not steps or not 0 < path[j][0] - path[lead[-1]][0] <= 3:
            continue
        due = cl[lead[-1]]['top_on'] + (flat[-1]['beat'] - flat[path[lead[-1]][0]]['beat']) * statistics.median(steps)
        same = [q for q in range(lead[-1] + 1, j + 1) if (cl[q]['top'] - cl[j]['top']) % 12 == 0 and (q == j or cl[q]['vmax'] > QUIET_VEL)]
        best = min(same, key=lambda q: (abs(cl[q]['top_on'] - due), q))
        if best != j:
            path[best], path[j] = [path[j][0], 0], [path[j][0], 1]
            log.append(f"{cl[best]['t0']:.2f}s: taken as the melody's last note, not the same note in another octave at {cl[j]['t0']:.2f}s")
    # A take that opens with something else: the aligner always takes the first strike as a melody note, so the note a stretch of melody
    # starts on is looked for again: the strike with its name nearest to where the notes after it put it, unless the first one has the name
    # and is within TIMING_TOL_BEATS of there (a long note struck again with each chord). With none, a wrong note that
    # is more than TIMING_TOL_BEATS from there is not the melody either, and the stretch starts on the next note.
    anchors = [j for j in range(N) if path[j][1] == 0]
    follows = lambda a, b: 0 < path[b][0] - path[a][0] <= 3        # noqa: E731
    for i, j in enumerate(anchors[:-1]):
        after = anchors[i + 1:i + 1 + TAIL_ANCHORS]
        steps = [(cl[b]['top_on'] - cl[a]['top_on']) / (flat[path[b][0]]['beat'] - flat[path[a][0]]['beat'])
                 for a, b in zip(after, after[1:]) if follows(a, b)]
        if (i and follows(anchors[i - 1], j)) or not follows(j, after[0]) or not steps:
            continue
        k, spb = path[j][0], statistics.median(steps)
        due = cl[after[0]]['top_on'] - (flat[path[after[0]][0]]['beat'] - flat[k]['beat']) * spb
        same = [q for q in range(j, after[0]) if (cl[q]['top'] - off - flat[k]['midi']) % 12 == 0 and cl[q]['vmax'] > QUIET_VEL]
        best = min(same, key=lambda q: (abs(cl[q]['top_on'] - due), q), default=None)
        if best == j or ((best is None or j in same) and abs(cl[j]['top_on'] - due) <= TIMING_TOL_BEATS * spb):
            continue
        path[j] = [k, 1]
        if best is not None:
            path[best] = [k, 0]
        log.append(f"{cl[j]['t0']:.2f}s: not the melody's {nn(flat[k]['midi'])[:-1]}, which "
                   + (f"is at {cl[best]['t0']:.2f}s" if best is not None else "was not played"))
    path = [tuple(x) for x in path]

    anchor_js = [j for j in range(N) if path[j][1] == 0]
    extra_js = [j for j in range(N) if path[j][1] == 1]
    kof = {j: path[j][0] for j in anchor_js}

    # chord content (pitch -> velocity) per anchor
    chord = {j: {n[2]: n[3] for n in cl[j]['notes']} for j in anchor_js}

    # ---- classify extras
    free_extras, merged = [], {}                # merged: extra -> the melody chord it joined
    for j in extra_js:
        c = cl[j]
        prev_a = max([a for a in anchor_js if a < j], default=None)
        next_a = min([a for a in anchor_js if a > j], default=None)
        if next_a is not None and cl[next_a]['t0'] - c['t0'] <= LEAD_WINDOW and c['top'] < cl[next_a]['top']:
            for n in c['notes']:
                chord[next_a].setdefault(n[2], n[3])
            merged[j] = next_a
            log.append(f"{c['t0']:.2f}s: {', '.join(nn(n[2]) for n in c['notes'])} struck just before the melody note; merged into that chord")
            continue
        if c['vmax'] <= QUIET_VEL:
            log.append(f"{c['t0']:.2f}s: {', '.join(nn(n[2]) for n in c['notes'])} (velocity {c['vmax']}) treated as an accidental touch and dropped")
            continue
        if prev_a is not None and c['t0'] - cl[prev_a]['t0'] <= AFTER_WINDOW and c['top'] < cl[prev_a]['top']:
            for n in c['notes']:
                chord[prev_a].setdefault(n[2], n[3])
            merged[j] = prev_a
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
                free_extras=free_extras, merged=merged, under_last={}, log=log, spb0=spb0, ncl=N)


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


def long_enough(run, kof, flat):
    """True when a run is written out: MIN_RUN_ANCHORS matched notes or more, over MIN_RUN_BARS bars or more."""
    return len(run) >= MIN_RUN_ANCHORS and flat[kof[run[-1]]]['mi'] - flat[kof[run[0]]]['mi'] + 1 >= MIN_RUN_BARS


def build_instances(A, flat, measures):
    """The bars of every run of a take, in the order played, and a log of the false starts. A run that reaches the melody's last note
    also keeps what is played while that note is held (it starts before the note's written end); bars after the one the note is struck
    in are marked tail=True. Anything before a run's first matched note, or later than that, is left to margins.collect."""
    cl, chord, kof, runs = A['cl'], A['chord'], A['kof'], A['runs']
    off = A['off']
    out = []          # output measure instances in performance order
    stray = []
    for ri, run in enumerate(runs):
        if len(run) < MIN_RUN_ANCHORS:
            stray.append(f"{cl[run[0]]['t0']:.2f}s: false start of {len(run)} note(s) at score {'m.' if flat[kof[run[0]]]['measure'] != 'pickup' else ''}{flat[kof[run[0]]]['measure']}; not on a take staff")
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

        # free extras that sit between two anchors of this run
        run_extras = [j for j in A['free_extras'] if first_j < j < last_j]
        for j in A['free_extras']:
            if not (first_j < j < last_j):
                nxt = [r for r in runs if r[0] > j]
        tail_end = None                         # beat at which the melody's last note ends, when this run plays it
        if anc[-1]['k'] == len(flat) - 1:
            tail_end = anc[-1]['b'] + anc[-1]['f']['dur']
            until = min((r[0] for r in runs[ri + 1:] if long_enough(r, kof, flat)), default=len(cl))
            # chance matches with an earlier bit of the melody, too short to be written out, are accompaniment under this note
            loose = set(A['free_extras']) | {j for r in runs[ri + 1:] for j in r if cl[j]['vmax'] > QUIET_VEL}
            loose |= {j for j, host in A['merged'].items() if host in loose}
            run_extras += [j for j in range(last_j + 1, until) if j in loose]
        steps = [(b['t'] - a['t']) / (b['b'] - a['b']) for i, (a, b) in enumerate(zip(anc, anc[1:]), 1) if i not in pause_before]
        s_tail = statistics.median(steps[-(TAIL_ANCHORS - 1):]) if steps else s_run
        # place every free extra of this run: bar and eighth slot from the time map. An extra that
        # rounds onto the bar line belongs on beat 1 of the next bar, not nowhere.
        placed = {}
        for j in run_extras:
            tail = j > last_j
            tb, pre = (anc[-1]['b'] + (cl[j]['top_on'] - anc[-1]['t']) / s_tail, None) if tail else place_extra(cl[j]['top_on'])
            mj = next((i for i in range(mi0, len(measures) if tail else mi1 + 1)
                       if measures[i]['start'] <= tb < measures[i]['start'] + measures[i]['len']), None)
            if mj is None:
                continue
            if pre is not None:
                st = anc[pre]['f']['pos']       # exactly the melody chord's own slot
            else:
                st = rnd_grid(tb - measures[mj]['start'])
            if tail and measures[mj]['start'] + st >= tail_end - 1e-6:
                continue                        # after the melody has ended
            if st >= measures[mj]['len']:
                if mj + 1 < len(measures) and (mj + 1 <= mi1 or tail):
                    mj, st = mj + 1, 0.0
                else:
                    st = measures[mj]['len'] - GRID
            if tail:
                A['under_last'].setdefault(ri, set()).add(j)
            placed.setdefault(mj, []).append(dict(
                pre=pre is not None, start=st, true=tb - measures[mj]['start'], pitches=sorted(n[2] for n in cl[j]['notes'])[:MAX_NOTES],
                top_on=cl[j]['top_on'], top_off=cl[j]['top_off'], kind='extra', j=j))
        for mi in range(mi0, max([mi1, *placed]) + 1):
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
            room = mlen if tail_end is None else min(mlen, tail_end - m['start'])      # nothing is moved past the melody's end
            ex, merge_notes = resolve_slots(placed.get(mi, []), events, room)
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
                    raw = (e['top_off'] - e['top_on']) / s_tail if e.get('j', -1) > last_j else beat_of(e['top_off']) - beat_of(e['top_on'])
                    d = max(GRID, rnd_grid(raw))
                    nxt = events[i + 1]['start'] if i + 1 < len(events) else mlen
                    e['dur'] = min(d, nxt - e['start'], mlen - e['start'])
            out.append(dict(run=ri, score_m=m['number'], mi=mi, ok=ok, reasons=reasons, flags=flags,
                            events=events if ok else [], n_expected=len(expected), n_good=len(good),
                            n_wrong=len(wrong), bpm=bpm, maxdev=maxdev, early=early,
                            t0=in_m[0]['t'] if in_m else None, take=A['take'], pause=pause_note, tail=mi > mi1))
    return out, stray


# ----------------------------------------------------------------------------- MusicXML writing
def is_tempo_dir(d):
    return d.find('.//metronome') is not None or d.find('sound[@tempo]') is not None


def strip_layout(el):
    for e in el.iter():
        for k in list(e.attrib):
            if k.startswith('default-') or k.startswith('relative-') or k in ('width',):
                del e.attrib[k]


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
                pc = midi_of(p) % 12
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
    slots = {round(b, 6): s for b, s in m.get('slots', {}).items()}       # the melody's written onsets; anything else goes to the nearest sixteenth
    slot = lambda x: slots.get(round(x, 6), int(round(x * 4)))            # noqa: E731
    fine = any(v != int(v) for v in slots.values())        # this bar has 32nds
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
        s = max(pos, slot(e['start']))
        # round the end point, not the length, so rounding never makes a note overrun or leave a bar short
        end = slot(e['start'] + e['dur'])
        nxt = slot(evs[i + 1]['start']) if i + 1 < len(evs) else total
        d = tidy(max(0.5 if fine else 1, min(end, nxt, total) - s))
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


def assign_staves(takes):
    """Lay every notated stretch (run) on a staff. takes: [(take number, insts of that take)], insts as build_instances made them.
    Returns (staves, log). A staff is dict(name, kind 'take' | 'scrap', bars {benchmark bar index: inst}, labels {bar index: text}).

    * A stretch of fewer than MIN_RUN_BARS bars is logged and gets no staff; its notes go on the Unique staff (margins.py).
    * Each take gets one staff, "Take N", holding that take's longest stretch and any other stretch that does not share a bar
      with it (a pass that jumps ahead, or comes back to bars not yet played, stays on the same staff).
    * A stretch that does share a bar with a longer one is a restart without a marker. It goes to a shared "Scrap" staff (the
      first with those bars free; a new one when none is), its first bar labelled with the take it came from.
    Every staff is aligned bar for bar with the benchmark; a bar nobody played is left out here and written as a full-bar rest."""
    takes_staves, scraps, log = [], [], []
    for tno, insts in takes:
        runs = {}
        for x in insts:
            runs.setdefault(x['run'], []).append(x)
        cands = []
        for r, bars in sorted(runs.items()):
            bars.sort(key=lambda x: x['mi'])
            span = f"{bars[0]['score_m']}-{bars[-1]['score_m']}" if len(bars) > 1 else f"{bars[0]['score_m']}"
            n_melody = sum(1 for x in bars if not x.get('tail'))          # bars added under the held last note do not count
            if n_melody < MIN_RUN_BARS:
                log.append(f"take {tno}: {n_melody} bar(s) at score m.{span}, fewer than {MIN_RUN_BARS}; not on a take staff")
                continue
            cands.append((r, bars, span))
        if not cands:
            continue
        cands.sort(key=lambda c: (-len(c[1]), c[0]))        # the longest stretch first; ties go to the earlier one
        main = dict(name=f"Take {tno}", kind='take', bars={}, labels={})
        for r, bars, span in cands:
            mis = {x['mi'] for x in bars}
            if not mis & main['bars'].keys():
                main['bars'].update({x['mi']: x for x in bars})
                continue
            for sc in scraps:
                if not mis & sc['bars'].keys():
                    break
            else:
                sc = dict(name=f"Scrap {len(scraps) + 1}", kind='scrap', bars={}, labels={})
                scraps.append(sc)
            sc['bars'].update({x['mi']: x for x in bars})
            sc['labels'][bars[0]['mi']] = f"take {tno}, restart: score m.{span}"
            log.append(f"take {tno}: restart at score m.{span} ({len(bars)} bars) put on {sc['name']}")
        takes_staves.append(main)
    return takes_staves + scraps, log


def blank_bar():
    return dict(ok=True, events=[], flags=[], reasons=[])


def build_stack_score(measures, staves, title, info):
    """One part for the benchmark, then one single-treble-staff part per staff of assign_staves, every part bar for bar the
    benchmark's own bars (unrolled benchmark required): bar N of every staff sits under bar N of the benchmark."""
    spell = make_spell(info)
    # the output needs a sixteenth to be a whole number of divisions: scale the benchmark's up (1->4, 2->4, 3->12, 6->12) when it is not
    src_div = info['divisions']
    unit = divisions_for(v for m in measures for v in m['slots'].values())     # 4, or 8 when some melody notes are written on 32nds
    out_div = math.lcm(src_div, unit)     # smallest multiple of the benchmark's divisions that holds a sixteenth (or that 32nd)
    sc = ET.Element('score-partwise')
    sc.set('version', '4.0')
    work = ET.SubElement(sc, 'work')
    ET.SubElement(work, 'work-title').text = title
    ident = ET.SubElement(sc, 'identification')
    enc = ET.SubElement(ident, 'encoding')
    ET.SubElement(enc, 'software').text = 'Clean the Play (melody-anchored MIDI transcription)'
    pl = ET.SubElement(sc, 'part-list')
    inst_name, inst_prog = info.get('instrument') or (None, None)     # part 1 keeps the benchmark's own instrument
    names = [('P1', inst_name or 'Melody (benchmark)', inst_prog or 53)] + [(f"P{k + 2}", s['name'], 1) for k, s in enumerate(staves)]
    for pid, nm, prog in names:
        sp = ET.SubElement(pl, 'score-part')
        sp.set('id', pid)
        ET.SubElement(sp, 'part-name').text = nm
        mi_ = ET.SubElement(sp, 'midi-instrument')
        mi_.set('id', pid + '-I1')
        ET.SubElement(mi_, 'midi-channel').text = '1' if pid == 'P1' else '2'
        ET.SubElement(mi_, 'midi-program').text = str(prog)
    parts = [ET.SubElement(sc, 'part') for _ in names]
    for p, (pid, _, _) in zip(parts, names):
        p.set('id', pid)
    first_clef = measures[0]['elem'].find('attributes/clef')
    tempo_dirs = [d for d in measures[0]['elem'].findall('direction') if is_tempo_dir(d)]
    last = len(measures) - 1

    def final_barline(me):
        bl = ET.SubElement(me, 'barline')
        bl.set('location', 'right')
        ET.SubElement(bl, 'bar-style').text = 'light-heavy'

    prev = None
    for i, m in enumerate(measures):
        n = i + 1
        first = i == 0
        mel = copy.deepcopy(m['elem'])
        strip_layout(mel)
        mel.set('number', str(n))
        if out_div != src_div:
            for dur_el in mel.iter('duration'):
                dur_el.text = str(int(dur_el.text) * out_div // src_div)
        # the benchmark part is a melody-only copy: no layout, chord symbols or repeated attributes/tempo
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
        if i == last:
            final_barline(mel)
        parts[0].append(mel)
        for part, s in zip(parts[1:], staves):
            me = piano_measure(n, m, s['bars'].get(i) or blank_bar(), s['labels'].get(i), spell, prev, first,
                               div=out_div, src_div=src_div)
            if i == last:
                final_barline(me)
            part.append(me)
        prev = m
    return sc
