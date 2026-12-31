"""The piano part of a full-takes score: Common and Rare together on one grand staff.

Every note of the Common chords and the Rare notes is kept at its onset and length
(a Common note that is struck again within the onset tolerance ends where that strike starts). The notes sounding together at an onset are split
in half by pitch: the higher half on the treble staff, the lower half on the bass staff written an octave down (an odd group gives
its extra note to the treble; a single note is doubled, itself in the treble and an octave down in the bass). The audio export plays this part under the melody. Each staff is laid out like any
other full-takes staff (chords of one onset and length, extra lanes as voices, up to four per staff), then the benchmark's note
lengths and splits are applied to it, and the two staves are written as one MusicXML part with <staves>2</staves>.
"""
import copy
import xml.etree.ElementTree as ET

from . import dedupe_takes as dt

VOICE_OFFSET = 4          # the bass staff's voices are 5-8, the usual MusicXML numbering for a second staff


def split_notes(common, rare):
    """(treble notes, bass notes) from the Common chords and the Rare notes. The notes that start together at one onset are ranked
    by pitch and split in half: the higher half goes to the treble staff at its own pitch, the lower half to the bass staff written an
    octave down (pitch - 12). An odd group gives its extra note to the treble: 2 notes = 1 + 1; 3 = 2 + 1; 4 = 2 + 2; 5 = 3 + 2. A single
    note is the exception: it is doubled, itself in the treble and an octave down in the bass."""
    notes = [dict(on=c['on'], dur=c.get('short', {}).get(p, c['dur']), pitch=p, takes=set(), notscore=False, opt=False) for c in common for p in c['pitches']]
    notes += [dict(n, takes=set(), notscore=False, opt=False) for n in rare]
    groups = {}
    for n in notes:
        groups.setdefault(n['on'], []).append(n)
    treble, bass = [], []
    for on in sorted(groups):
        g = sorted(groups[on], key=lambda n: -n['pitch'])
        if len(g) == 1:                                   # a lone note is doubled: itself in the treble, an octave down in the bass
            treble.append(g[0])
            bass.append(dict(g[0], pitch=g[0]['pitch'] - 12))
            continue
        k = len(g) // 2                                   # bass gets the lower half; the extra note of an odd group stays in the treble
        treble += g[:len(g) - k]
        bass += [dict(n, pitch=n['pitch'] - 12) for n in g[len(g) - k:]]
    return treble, bass


def staff_voices(notes):
    """Lanes for one staff, at most four voices (a fifth lane would not fit in MuseScore's staff). Returns (voices, lanes_over)."""
    lanes = dt.unique_lanes(notes)
    return [list(l) for l in lanes[:dt.VOICES_PER_STAFF]] or [[]], max(0, len(lanes) - dt.VOICES_PER_STAFF)


def _staff_tag(el, staff):
    """Put <staff> where MusicXML wants it in a note (after type/dot/stem, before beam/notations)."""
    st = ET.Element('staff')
    st.text = str(staff)
    at = len(el)
    for k, child in enumerate(el):
        if child.tag in ('beam', 'notations', 'lyric'):
            at = k
            break
    el.insert(at, st)


def join(pid, treble, bass, bar_lens, div=4):
    """One two-staff <part> from a treble part and a bass part (single-staff parts from dt.staff_part, both with `div` divisions)."""
    part = ET.Element('part')
    part.set('id', pid)
    for i, (tm, bm) in enumerate(zip(treble.findall('measure'), bass.findall('measure'))):
        me = ET.SubElement(part, 'measure')
        me.set('number', tm.get('number'))
        if tm.get('implicit'):
            me.set('implicit', tm.get('implicit'))
        at = tm.find('attributes')
        if at is not None:
            at = copy.deepcopy(at)
            if i == 0:
                clef = at.find('clef')
                if clef is not None:
                    at.remove(clef)
                pos = len(at)
                ET.SubElement(at, 'staves').text = '2'
                for num, (sign, line) in enumerate((('G', '2'), ('F', '4')), 1):
                    c = ET.SubElement(at, 'clef')
                    c.set('number', str(num))
                    ET.SubElement(c, 'sign').text = sign
                    ET.SubElement(c, 'line').text = line
            me.append(at)
        for src, staff, shift in ((tm, 1, 0), (bm, 2, VOICE_OFFSET)):
            if staff == 2:
                bk = ET.SubElement(me, 'backup')
                ET.SubElement(bk, 'duration').text = str(bar_lens[i] * div // 4)
            for el in src:
                if el.tag in ('attributes', 'barline'):
                    continue
                el = copy.deepcopy(el)
                if el.tag == 'note':
                    _staff_tag(el, staff)
                    v = el.find('voice')
                    if v is not None and shift:
                        v.text = str(int(v.text) + shift)
                elif el.tag == 'direction':
                    ET.SubElement(el, 'staff').text = str(staff)
                me.append(el)
        for src in (tm,):
            bl = src.find('barline')
            if bl is not None:
                me.append(copy.deepcopy(bl))
    return part
