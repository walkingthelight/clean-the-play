"""Dynamics: the benchmark melody marked mf, the generated Piano part mp."""
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from clean_the_play import mxl_io
from clean_the_play import sax_benchmarks as S


def part(first='', staves=1):
    return ET.fromstring(f'<part id="P1"><measure number="1"><attributes><divisions>1</divisions><staves>{staves}</staves></attributes>{first}'
                         '<note><rest/><duration>4</duration></note></measure><measure number="2"/></part>')


class MusicXml(unittest.TestCase):
    def test_the_mark_goes_before_the_first_note_once(self):
        p = part()
        self.assertTrue(mxl_io.mark_dynamic(p, 'mf'))
        self.assertEqual([e.tag for e in p.find('measure')], ['attributes', 'direction', 'note'])
        self.assertEqual(p.find('.//dynamics')[0].tag, 'mf')
        self.assertIsNone(p.find('.//staff'))
        self.assertFalse(mxl_io.mark_dynamic(p, 'mp'))
        self.assertEqual(len(p.findall('.//dynamics')), 1)

    def test_a_grand_staff_is_marked_on_its_top_staff(self):
        p = part(staves=2)
        mxl_io.mark_dynamic(p, 'mp')
        self.assertEqual(p.findtext('.//direction/staff'), '1')


class Benchmarks(unittest.TestCase):
    MSCX = ('<museScore><Score><Part id="1"><Staff id="1"></Staff></Part><Staff id="1">\n<VBox><Text>x</Text></VBox>\n<Measure>\n<voice>\n<TimeSig></TimeSig>\n'
            '<Chord><Note/></Chord>\n</voice></Measure><Measure>\n<Chord/></Measure></Staff><Staff id="2"><Measure>\n<Chord/></Measure></Staff></Score></museScore>')

    def test_mscz_gets_one_mf_and_keeps_everything_else(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'x_benchmark.mscz'
            with zipfile.ZipFile(p, 'w') as z:
                z.writestr('x.mscx', self.MSCX)
                z.writestr('other', 'same')
            self.assertTrue(S.mark_melody(p))
            self.assertFalse(S.mark_melody(p))
            with zipfile.ZipFile(p) as z:
                x, other = z.read('x.mscx').decode(), z.read('other')
            a, b = x.index('\n          <Dynamic>'), x.index('</Dynamic>') + len('</Dynamic>')
            self.assertEqual(x[:a] + x[b:], self.MSCX)
            self.assertTrue(x[:a].endswith('</TimeSig>'))
            self.assertIn('<subtype>mf</subtype>', x)
            self.assertEqual(other, b'same')

    def test_mxl_gets_one_mf_and_keeps_its_notes(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'x_benchmark.mxl'
            root = ET.fromstring('<score-partwise><part-list><score-part id="P1"><part-name>x</part-name></score-part></part-list></score-partwise>')
            root.append(part())
            mxl_io.write_mxl(root, str(p))
            notes = [ET.tostring(n) for n in mxl_io.read_root(p).iter('note')]
            self.assertTrue(S.mark_melody(p))
            self.assertFalse(S.mark_melody(p))
            r = mxl_io.read_root(p)
            self.assertEqual([ET.tostring(n) for n in r.iter('note')], notes)
            self.assertEqual([x[0].tag for x in r.iter('dynamics')], ['mf'])


if __name__ == '__main__':
    unittest.main()
