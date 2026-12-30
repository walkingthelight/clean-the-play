"""The margins of a play: what is played before a take picks up the melody and after it leaves it.

These notes are never part of a take's own staff and never reach a combined score (full_takes). In the stacked transcript they go on a
"Unique" staff at the bottom (more than one when they need more than four voices), shared by all the takes; the dedupe puts them on its
own Unique staves. A note keeps the time it has at the tempo of the nearest stretch of melody, on the eighth grid. Notes before the
score's first bar or after its last get extra bars there: unnumbered (MusicXML implicit="yes", numbers X1, X2...), so bar 1 stays bar 1.

How many extra bars there are is kept in the file as the miscellaneous field FIELD ("<before> <after> <bars in all>"), which MuseScore keeps too.
align_lib.parse_score calls strip(), so every reader sees the score as if the extra bars were not there; take_out() reads the notes.
"""
import math
import statistics
import xml.etree.ElementTree as ET


FIELD = 'ctpExtraBars'
STAFF = 'Unique'


# ----------------------------------------------------------------------------- finding the notes
def collect(analyses, staves, flat, measures):
    """The margin notes of a play: [dict(on, dur, pitch, take)] in sixteenths from the start of the score (negative before it).
    analyses: analyse_take's result for each take, after build_instances has run on it; staves: assign_staves' result. A take with no
    stretch on a staff has no time to go by and gives none. Notes too quiet to be meant (QUIET_VEL) are left out, as everywhere."""
    from .transcribe import GRID, QUIET_VEL, TAIL_ANCHORS, rnd_grid
    used = {(x['take'], x['run']) for st in staves for x in st['bars'].values()}
    out = []
    for A in analyses:
        cl, kof = A['cl'], A['kof']
        runs = [(ri, r) for ri, r in enumerate(A['runs']) if (A['take'], ri) in used]
        if not runs:
            continue
        written = {j for ri, r in runs for j in [*range(r[0], r[-1] + 1), *A['under_last'].get(ri, ())]}
        anchors = {j for _, r in runs for j in r}
        written |= {j for j, host in A['merged'].items() if host in anchors}

        def clock(run, at_end):
            """(time, beat, seconds per beat) at the first or last matched note of a run"""
            r = run[-TAIL_ANCHORS:] if at_end else run[:TAIL_ANCHORS]
            steps = [(cl[b]['top_on'] - cl[a]['top_on']) / (flat[kof[b]]['beat'] - flat[kof[a]]['beat']) for a, b in zip(r, r[1:])]
            j = run[-1] if at_end else run[0]
            return cl[j]['top_on'], flat[kof[j]]['beat'], max(statistics.median(steps), 1e-3)
        clocks = [clock(r, e) for _, r in runs for e in (False, True)]
        notes = []
        for j, c in enumerate(cl):
            if j in written or c['vmax'] <= QUIET_VEL:
                continue
            t0, b0, spb = min(clocks, key=lambda k: abs(k[0] - c['top_on']))
            beat = lambda t: b0 + (t - t0) / spb        # noqa: E731
            on = rnd_grid(beat(c['top_on']))
            notes.append((on, max(GRID, rnd_grid(beat(c['top_off']) - beat(c['top_on']))), sorted({n[2] for n in c['notes']})))
        ons = sorted({on for on, _, _ in notes})
        for on, dur, pitches in notes:
            nxt = next((o for o in ons if o > on), None)
            dur = dur if nxt is None else min(dur, nxt - on)
            out += [dict(on=round(on * 4), dur=round(dur * 4), pitch=p, take=A['take']) for p in pitches]
    return out


def kinds(notes, measures):
    """How many of the notes start before the score, inside it, and after it."""
    end = round((measures[-1]['start'] + measures[-1]['len']) * 4)
    out = dict(before=0, inside=0, after=0)
    for n in notes:
        out['before' if n['on'] < 0 else 'after' if n['on'] >= end else 'inside'] += 1
    return out


# ----------------------------------------------------------------------------- writing
def extend(measures, notes):
    """(measures with the extra bars the notes need, bars before, bars after). Extra bars have the meter and key of the score's first or
    last bar; their start is negative before it."""
    def bar(like, start):
        return dict(like, number=None, label='', implicit=True, attacks=[], elem=None, slots={}, start=start, len=like['beats'] * 4.0 / like['beat_type'])
    first, last = measures[0], measures[-1]
    end = last['start'] + last['len']
    low, high = min((n['on'] for n in notes), default=0) / 4, max((n['on'] for n in notes), default=0) / 4
    size = [m['beats'] * 4.0 / m['beat_type'] for m in (first, last)]
    before = max(0, math.ceil(-low / size[0]))
    after = max(0, math.floor((high - end) / size[1]) + 1)
    return ([bar(first, (k - before) * size[0]) for k in range(before)] + list(measures) + [bar(last, end + k * size[1]) for k in range(after)],
            before, after)


def pad(part, long, before, after):
    """Put full-bar rests in a part for the extra bars of `long` (extend's measures); what opens the part moves to its new first bar."""
    bars = part.findall('measure')
    div = int(bars[0].findtext('attributes/divisions'))

    def rest(m):
        me = ET.Element('measure')
        n = ET.SubElement(me, 'note')
        ET.SubElement(n, 'rest').set('measure', 'yes')
        ET.SubElement(n, 'duration').text = str(round(m['len'] * div))
        ET.SubElement(n, 'voice').text = '1'
        return me
    for k in range(before):
        part.insert(k, rest(long[k]))
    if before:
        for k, el in enumerate([e for e in bars[0] if e.tag == 'attributes' or (e.tag == 'direction' and (e.find('.//metronome') is not None or e.find('sound[@tempo]') is not None))]):
            bars[0].remove(el)
            part[0].insert(k, el)
    for k in range(after):
        part.append(rest(long[len(long) - after + k]))


def finish(sc, before, after):
    """Number the bars (extra ones X1, X2..., the score's own from 1), draw a double bar where the score starts and ends, and note the
    count in the file."""
    if not before + after:
        return
    for part in sc.findall('part'):
        bars = part.findall('measure')
        x = 0
        for i, m in enumerate(bars):
            if before <= i < len(bars) - after:
                m.set('number', str(i - before + 1))
            else:
                x += 1
                m.set('number', f"X{x}")
                m.set('implicit', 'yes')
        for i, style in ((before - 1, 'light-light'), (len(bars) - after - 1, 'light-light' if after else 'light-heavy'), (len(bars) - 1, 'light-heavy')):
            if i >= 0:
                _barline(bars[i], style)
    ident = sc.find('identification')
    misc = ident.find('miscellaneous')
    if misc is None:
        misc = ET.SubElement(ident, 'miscellaneous')
    f = ET.SubElement(misc, 'miscellaneous-field')
    f.set('name', FIELD)
    f.text = f"{before} {after} {len(sc.findall('part/measure')) // len(sc.findall('part'))}"


def _barline(measure, style):
    for b in measure.findall('barline'):
        if b.get('location', 'right') == 'right':
            measure.remove(b)
    b = ET.SubElement(measure, 'barline')
    b.set('location', 'right')
    ET.SubElement(b, 'bar-style').text = style


def chords(notes):
    """Margin notes as dedupe_takes.unique_lanes takes them: one entry per onset, length and pitch."""
    out = {}
    for n in notes:
        out.setdefault((n['on'], n['dur'], n['pitch']), dict(on=n['on'], dur=n['dur'], pitch=n['pitch'], takes=set(), notscore=False, opt=False))
    return [out[k] for k in sorted(out)]


def clipped(notes, long):
    """The notes, none held past the last bar there is."""
    end = round((long[-1]['start'] + long[-1]['len']) * 4)
    return [dict(n, dur=min(n['dur'], end - n['on'])) for n in notes]


def add(sc, notes, measures, info):
    """Put margin notes on Unique staves at the bottom of a stacked score, in place. Returns kinds(); with no notes nothing changes."""
    from . import bench_notation, dedupe_takes as dt
    from .music_core import make_spell
    if notes:
        long, before, after = extend(measures, notes)
        lanes = dt.unique_lanes(chords(clipped(notes, long)))
        n = math.ceil(len(lanes) / dt.VOICES_PER_STAFF)
        for p in sc.findall('part'):
            pad(p, long, before, after)
        pl, k = sc.find('part-list'), len(sc.findall('part'))
        starts, lens = [round(m['start'] * 4) for m in long], [round(m['len'] * 4) for m in long]
        for s in range(n):
            pid = f"P{k + s + 1}"
            sp = ET.SubElement(pl, 'score-part')
            sp.set('id', pid)
            ET.SubElement(sp, 'part-name').text = STAFF if n == 1 else f"{STAFF} {s + 1}"
            mi = ET.SubElement(sp, 'midi-instrument')
            mi.set('id', pid + '-I1')
            ET.SubElement(mi, 'midi-channel').text = '2'
            ET.SubElement(mi, 'midi-program').text = '1'
            part = dt.staff_part(pid, lanes[s * dt.VOICES_PER_STAFF:(s + 1) * dt.VOICES_PER_STAFF], long, starts, lens, make_spell(info))
            bench_notation.fit_staff(part, move=False)      # the octave that was played, as on the take staves
            sc.append(part)
        finish(sc, before, after)
    return kinds(notes, measures)


# ----------------------------------------------------------------------------- reading
def extra_bars(root):
    """(bars before, bars after) the score proper."""
    for f in root.findall('identification/miscellaneous/miscellaneous-field'):
        if f.get('name') == FIELD:
            before, after = f.text.split()[:2]
            return int(before), int(after)
    return 0, 0


def unique_parts(root):
    ids = {sp.get('id') for sp in root.findall('part-list/score-part') if (sp.findtext('part-name') or '').strip().split(' ')[0] == STAFF}
    return [p for p in root.findall('part')[1:] if p.get('id') in ids]


def strip(root):
    """Take the extra bars out of every part, in place, leaving the score as it is without them."""
    before, after = extra_bars(root)
    if not before + after:
        return
    total = next(int(f.text.split()[2]) for f in root.findall('identification/miscellaneous/miscellaneous-field') if f.get('name') == FIELD)
    for part in root.findall('part'):
        bars = part.findall('measure')
        extra = bars[:before] + (bars[len(bars) - after:] if after else [])
        if len(bars) != total or any(m.get('implicit') != 'yes' for m in extra):
            raise SystemExit(f"the extra bars before and after the score ({before} and {after}) are not where the file says; was a bar added or deleted by hand?")
    for part in root.findall('part'):
        bars = part.findall('measure')
        opening, moved = {}, []
        for m in bars[:before]:
            for at in m.findall('attributes'):
                for c in at:
                    opening[(c.tag, c.get('number'))] = c
            moved += [d for d in m.findall('direction') if d.find('.//metronome') is not None or d.find('sound[@tempo]') is not None]
            part.remove(m)
        for m in bars[len(bars) - after:] if after else ():
            part.remove(m)
        bars = part.findall('measure')
        if before:
            at = bars[0].find('attributes')
            for c in at if at is not None else ():
                opening[(c.tag, c.get('number'))] = c
            if at is not None:
                bars[0].remove(at)
            at = ET.Element('attributes')
            order = ('divisions', 'key', 'time', 'staves', 'part-symbol', 'instruments', 'clef', 'staff-details', 'transpose')
            at.extend(sorted(opening.values(), key=lambda c: order.index(c.tag) if c.tag in order else len(order)))
            for k, el in enumerate([at, *moved]):
                bars[0].insert(k, el)
        if after:
            _barline(bars[-1], 'light-heavy')
    for misc in root.findall('identification/miscellaneous'):
        for f in misc.findall('miscellaneous-field'):
            if f.get('name') == FIELD:
                misc.remove(f)
        if len(misc) == 0:
            root.find('identification').remove(misc)


def bar_lengths(part, before, after):
    """Quarter notes in each bar, as parse_score counts them: by the meter, or by what is in it for the score's own unnumbered (pickup) bar."""
    bars, out, div, meter = part.findall('measure'), [], None, None
    for i, m in enumerate(bars):
        div = int(m.findtext('attributes/divisions') or 0) or div
        if m.find('attributes/time/beats') is not None:
            meter = int(m.findtext('attributes/time/beats')) * 4.0 / int(m.findtext('attributes/time/beat-type'))
        pickup = m.get('implicit') == 'yes' and before <= i < len(bars) - after
        out.append(sum(int(n.findtext('duration')) for n in m.findall('note') if n.find('chord') is None) / div if pickup else meter)
    return out


def take_out(root):
    """The notes on the Unique staves of a stacked score: [dict(on, dur, pitch)], sixteenths from the start of the score. Removes those staves
    and the extra bars from root."""
    from . import dedupe_takes as dt
    before, after = extra_bars(root)
    lens, notes = bar_lengths(root.find('part'), before, after), []
    for part in unique_parts(root):
        starts = [t - sum(lens[:before]) for t in (sum(lens[:k]) for k in range(len(lens)))]
        notes += dt.part_events(part, [dict(start=s) for s in starts])
        root.remove(part)
        for sp in root.findall('part-list/score-part'):
            if sp.get('id') == part.get('id'):
                root.find('part-list').remove(sp)
    strip(root)
    return notes
