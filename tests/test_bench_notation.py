"""bench_notation: Common/Rare notes are held as long as the benchmark's and written with its splits."""
import sys
import unittest
import xml.etree.ElementTree as ET
from fractions import Fraction as Fr
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bench_notation as B  # noqa: E402
from transcribe import TYPE  # noqa: E402

STARTS, LENS = [0, 16, 32], [16, 16, 16]          # three 4/4 bars in sixteenths


def part(bars, div=4):
    """bars: per bar a list of ('r', len) or ('n', len, 'C4' [, ties]) with len in sixteenths; ties is 'start', 'stop' or 'both'."""
    p = ET.Element('part')
    for i, items in enumerate(bars):
        m = ET.SubElement(p, 'measure')
        if i == 0:
            ET.SubElement(ET.SubElement(m, 'attributes'), 'divisions').text = str(div)
        for it in items:
            n = ET.SubElement(m, 'note')
            if it[0] == 'r':
                ET.SubElement(n, 'rest')
            else:
                pe = ET.SubElement(n, 'pitch')
                ET.SubElement(pe, 'step').text = it[2][0]
                ET.SubElement(pe, 'octave').text = it[2][1:]
            ET.SubElement(n, 'duration').text = str(it[1] * div // 4)
            ties = it[3] if len(it) > 3 else ''
            if ties in ('stop', 'both'):
                ET.SubElement(n, 'tie').set('type', 'stop')
            if ties in ('start', 'both'):
                ET.SubElement(n, 'tie').set('type', 'start')
            ET.SubElement(n, 'voice').text = '1'
            if it[0] == 'n':
                ty, dots = TYPE[it[1]]
                ET.SubElement(n, 'type').text = ty
    return p


def spans(p):
    """[(start, length, 'R' or pitch, tie flags)] of voice 1."""
    out = []
    for e in B.events(p, STARTS):
        out.append((int(e['s']), int(e['e'] - e['s']), 'R' if e['rest'] else e['els'][0].findtext('pitch/step') + e['els'][0].findtext('pitch/octave'),
                    ('<' if e['notes'] and e['notes'][0]['tp'] else '') + ('>' if e['notes'] and e['notes'][0]['tn'] else '')))
    return out


class Hold(unittest.TestCase):
    def test_note_is_held_through_rests_and_tied_over_the_barline(self):
        bench = part([[('n', 12, 'C5'), ('n', 4, 'D5', 'start')], [('n', 12, 'D5', 'stop'), ('n', 4, 'E5')], [('r', 16)]])
        com = part([[('n', 12, 'C4'), ('n', 4, 'D4')], [('r', 12), ('n', 4, 'E4')], [('r', 16)]])
        st = B.match(bench, com, STARTS, LENS)
        self.assertEqual(spans(com)[:4], [(0, 12, 'C4', ''), (12, 4, 'D4', '>'), (16, 12, 'D4', '<'), (28, 4, 'E4', '')])
        self.assertEqual(st['held'], 1)

    def test_hold_stops_at_the_next_note_of_the_staff(self):
        bench = part([[('n', 16, 'C5')], [('r', 16)], [('r', 16)]])
        com = part([[('n', 4, 'C4'), ('r', 4), ('n', 8, 'E4')], [('r', 16)], [('r', 16)]])
        B.match(bench, com, STARTS, LENS)
        self.assertEqual(spans(com)[:2], [(0, 8, 'C4', ''), (8, 8, 'E4', '')])      # held to the next note, which stays
        self.assertEqual(B.match(bench, com, STARTS, LENS)['held'], 0)                # nothing more to do

    def test_note_at_another_onset_is_not_touched(self):
        bench = part([[('n', 16, 'C5')], [('r', 16)], [('r', 16)]])
        com = part([[('r', 4), ('n', 4, 'C4'), ('r', 8)], [('r', 16)], [('r', 16)]])
        before = ET.tostring(com)
        B.match(bench, com, STARTS, LENS)
        self.assertEqual(ET.tostring(com), before)


class Notation(unittest.TestCase):
    def test_staff_gets_the_benchmark_splits(self):
        bench = part([[('r', 4), ('n', 12, 'C5', 'start')], [('n', 4, 'C5', 'stop'), ('r', 12)], [('r', 16)]])
        com = part([[('r', 4), ('n', 4, 'C4', 'start'), ('n', 8, 'C4', 'both')], [('n', 4, 'C4', 'stop'), ('r', 12)], [('r', 16)]])
        st = B.match(bench, com, STARTS, LENS)
        self.assertEqual(spans(com)[:3], [(0, 4, 'R', ''), (4, 12, 'C4', '>'), (16, 4, 'C4', '<')])
        self.assertEqual(st['resplit'], 1)

    def test_a_dotted_quarter_becomes_the_benchmarks_eighth_tied_to_quarter(self):
        bench = part([[('r', 6), ('n', 2, 'C5', 'start'), ('n', 4, 'C5', 'stop'), ('r', 4)], [('r', 16)], [('r', 16)]])
        com = part([[('r', 6), ('n', 6, 'C4'), ('r', 4)], [('r', 16)], [('r', 16)]])
        B.match(bench, com, STARTS, LENS)
        self.assertEqual(spans(com)[1:3], [(6, 2, 'C4', '>'), (8, 4, 'C4', '<')])

    def test_chords_and_pitches_survive_and_other_voices_are_left_alone(self):
        bench = part([[('n', 16, 'C5')], [('r', 16)], [('r', 16)]])
        com = part([[('n', 4, 'C4'), ('r', 12)], [('r', 16)], [('r', 16)]])
        m = com.findall('measure')[0]
        ch = ET.fromstring('<note><chord/><pitch><step>E</step><alter>-1</alter><octave>4</octave></pitch><duration>4</duration><voice>1</voice><type>quarter</type></note>')
        m.insert(2, ch)
        B.match(bench, com, STARTS, LENS)
        notes = com.findall('measure')[0].findall('note')
        self.assertEqual([n.findtext('pitch/step') for n in notes], ['C', 'E'])
        self.assertEqual(notes[1].findtext('pitch/alter'), '-1')
        self.assertEqual(notes[0].findtext('duration'), '16')

    def test_labels_between_voice_1_notes_are_kept(self):
        bench = part([[('n', 16, 'C5')], [('r', 16)], [('r', 16)]])
        com = part([[('n', 4, 'C4'), ('r', 4), ('n', 8, 'E4')], [('r', 16)], [('r', 16)]])
        m = com.findall('measure')[0]
        m.insert(3, ET.fromstring('<direction><direction-type><words>opt.</words></direction-type></direction>'))   # before the E4
        B.match(bench, com, STARTS, LENS)
        self.assertEqual([c.tag for c in com.findall('measure')[0]], ['attributes', 'note', 'direction', 'note'])


class DedupeBuild(unittest.TestCase):
    def test_dedupe_build_reports_the_benchmark_match(self):
        import dedupe_takes as dt
        import inspect
        self.assertIn('bench_match', inspect.signature(dt.build).parameters)
        self.assertIn('bench_match', inspect.signature(dt.dedupe_mxl).parameters)


class ClefFit(unittest.TestCase):
    @staticmethod
    def staff(bars):
        """bars: list of lists of 'C3' style pitches (one bar each)."""
        p = ET.Element('part')
        for i, notes in enumerate(bars):
            m = ET.SubElement(p, 'measure')
            if i == 0:
                at = ET.SubElement(m, 'attributes')
                c = ET.SubElement(at, 'clef')
                ET.SubElement(c, 'sign').text = 'G'
                ET.SubElement(c, 'line').text = '2'
            for nt in notes:
                n = ET.SubElement(m, 'note')
                pe = ET.SubElement(n, 'pitch')
                ET.SubElement(pe, 'step').text = nt[0]
                ET.SubElement(pe, 'octave').text = nt[1:]
        return p

    def test_a_few_low_bars_keep_the_plain_clef(self):
        p = self.staff([['C3']] + [['E4']] * 9)               # 1 of 10 bars needs 4 ledger lines
        self.assertEqual(B.fit_clef(p), 0)
        self.assertIsNone(p.find('.//clef-octave-change'))

    def test_many_low_bars_get_the_8vb_clef(self):
        p = self.staff([['C3']] * 3 + [['E4']] * 7)           # 30% of the bars
        self.assertEqual(B.fit_clef(p), -1)
        self.assertEqual(p.findtext('.//clef-octave-change'), '-1')

    def test_many_high_bars_get_the_8va_clef(self):
        p = self.staff([['E6']] * 4 + [['C5']] * 6)
        self.assertEqual(B.fit_clef(p), 1)
        self.assertEqual(p.findtext('.//clef-octave-change'), '1')

    def test_a_wide_staff_takes_the_clef_with_the_fewest_heavy_bars(self):
        p = self.staff([['C3']] * 5 + [['E6']] * 3 + [['C5']] * 2)   # 8vb: 3 heavy bars, plain: 8, 8va: 5
        self.assertEqual(B.fit_clef(p), -1)


if __name__ == '__main__':
    unittest.main()
