"""Music basics shared by every stage: pitch letters and MIDI numbers, note-value tables, pitch spelling, and the MusicXML note, rest,
direction and attributes elements. Kept here so no stage has to import another stage just to build a note."""
import xml.etree.ElementTree as ET

STEP = {'C': 0, 'D': 2, 'E': 4, 'F': 5, 'G': 7, 'A': 9, 'B': 11}        # letter -> semitones above C
LETTER_INDEX = {'C': 0, 'D': 1, 'E': 2, 'F': 3, 'G': 4, 'A': 5, 'B': 6}  # letter -> place on the staff (diatonic step)

# Note values in sixteenths -> (MusicXML type, dots).
TYPE = {0.5: ('32nd', 0), 1: ('16th', 0), 2: ('eighth', 0), 3: ('eighth', 1), 4: ('quarter', 0), 6: ('quarter', 1),
        8: ('half', 0), 12: ('half', 1), 16: ('whole', 0), 24: ('whole', 1), 32: ('breve', 0)}


# Every note value that has a plain or dotted symbol, longest first (sixteenths).
LEGAL_SIXTEENTHS = [32, 24, 16, 12, 8, 6, 4, 3, 2, 1, 0.5]


def tidy(x):
    """A position or length in sixteenths as an int when it is whole (almost always), else as it is (a 32nd: 6.5)."""
    return int(x) if x == int(x) else x


def grid16(x):
    """Snap to the sixteenth grid; an exact 32nd is kept, because one is only ever written on purpose (align_lib.melody_slots)."""
    twice = round(x * 2)
    return tidy(twice / 2) if abs(x * 2 - twice) < 1e-6 else round(x)


def divisions_for(values):
    """Divisions per quarter for a part holding these positions and lengths (sixteenths): 4, or 8 when one of them is a 32nd."""
    return 4 if all(v == int(v) for v in values) else 8


def midi_of(pitch):
    """MIDI number of a MusicXML <pitch> element (or of a <note> that has one)."""
    if pitch.tag == 'note':
        pitch = pitch.find('pitch')
    return 12 * (int(pitch.findtext('octave')) + 1) + STEP[pitch.findtext('step')] + int(float(pitch.findtext('alter') or 0))


SHARP_SPELL = {0: ('C', 0), 1: ('C', 1), 2: ('D', 0), 3: ('D', 1), 4: ('E', 0), 5: ('F', 0), 6: ('F', 1),
               7: ('G', 0), 8: ('G', 1), 9: ('A', 0), 10: ('A', 1), 11: ('B', 0)}
FLAT_SPELL = {0: ('C', 0), 1: ('D', -1), 2: ('D', 0), 3: ('E', -1), 4: ('E', 0), 5: ('F', 0), 6: ('G', -1),
              7: ('G', 0), 8: ('A', -1), 9: ('A', 0), 10: ('B', -1), 11: ('B', 0)}


def make_spell(info):
    """Pitch-class spelling: as the benchmark spells it, else by the key's sharp/flat side."""
    base = FLAT_SPELL if info['fifths'] < 0 else SHARP_SPELL
    return {pc: info['spell'].get(pc, base[pc]) for pc in range(12)}


def legal_split(d):
    """Split a duration in sixteenths (quarter=4) into legal note values; callers scale to the score's divisions."""
    out = []
    while d > 0:
        for v in LEGAL_SIXTEENTHS:
            if v <= d:
                out.append(v)
                d -= v
                break
    return out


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
        ET.SubElement(n, 'duration').text = str(int(dur * div // 4))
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
    ET.SubElement(n, 'duration').text = str(int(dur * div // 4))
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
