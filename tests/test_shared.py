"""The shared pieces: the fast onset clustering (checked against the plain version it replaced), mxl_io, music_core, and the
"leave what is up to date alone" rules."""
import os
import random
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from clean_the_play import bench_notation, dedupe_takes, full_to_mp3, mxl_io, music_core  # noqa: E402


def plain_clusters(items, tol):
    """The straightforward version: rescan everything for every candidate (slow, obviously right)."""
    left = list(items)
    while left:
        center = max(sorted({e['on'] for _, e in left}),
                     key=lambda c: (len({ti for ti, e in left if abs(e['on'] - c) <= tol}), -c))
        grab = [(ti, e) for ti, e in left if abs(e['on'] - center) <= tol]
        left = [x for x in left if abs(x[1]['on'] - center) > tol]
        yield center, grab


class OnsetClusters(unittest.TestCase):
    def test_same_clusters_as_the_plain_version_on_random_notes(self):
        rng = random.Random(5)
        for trial in range(300):
            takes = rng.randint(1, 9)
            span = rng.choice([6, 20, 80])
            items = [(rng.randrange(takes), dict(on=rng.randrange(span), id=k)) for k in range(rng.randint(1, 60))]
            for tol in (0, 1, 2, 3):
                got = [(c, [e['id'] for _, e in g]) for c, g in dedupe_takes.onset_clusters(items, tol)]
                want = [(c, [e['id'] for _, e in g]) for c, g in plain_clusters(items, tol)]
                self.assertEqual(got, want, (trial, tol))

    def test_benchmark_pitch_lookup(self):
        notes = [(0, 60), (4, 62), (4, 64), (10, 65)]
        at = lambda on: dedupe_takes.bench_pitch_at(notes, on)       # noqa: E731
        self.assertEqual([at(-3), at(0), at(3), at(4), at(9), at(10), at(99)], [60, 60, 60, 64, 64, 65, 65])


class Mxl(unittest.TestCase):
    def score(self):
        return ET.fromstring('<score-partwise version="4.0"><work><work-title>T</work-title></work></score-partwise>')

    def test_source_line_and_page_breaks_are_dropped(self):
        root = ET.fromstring(
            '<score-partwise><part id="P1">'
            '<measure number="1"><print new-system="yes"><system-layout><system-margins/></system-layout></print></measure>'
            '<measure number="2"><print new-page="yes" new-system="yes"/></measure>'
            '<measure number="3"><print staff-spacing="60"/></measure></part></score-partwise>')
        text = mxl_io.score_text(root)
        self.assertNotIn('new-system', text)
        self.assertNotIn('new-page', text)
        ms = ET.fromstring(text.split('?>', 1)[1].split('>', 1)[1]).findall('.//measure')
        self.assertIsNotNone(ms[0].find('print/system-layout'))   # other layout stays
        self.assertIsNone(ms[1].find('print'))                    # an emptied <print> goes
        self.assertEqual(ms[2].find('print').get('staff-spacing'), '60')

    def test_beams_are_reset_in_every_written_score(self):
        root = ET.fromstring('<score-partwise><part id="P1"><measure number="1"><note><beam number="1">begin</beam></note>'
                             '<note><beam number="1">end</beam></note></measure></part></score-partwise>')
        text = mxl_io.score_text(root)
        self.assertNotIn('<beam', text)
        self.assertEqual(text.count('<note'), 2)

    def test_round_trip_and_member_name(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'x.mxl')
            self.assertTrue(mxl_io.write_mxl(self.score(), p))
            name, raw = mxl_io.read_member(p)
            self.assertEqual(name, 'x.musicxml')
            self.assertEqual(mxl_io.read_root(p).findtext('work/work-title'), 'T')
            self.assertIn(b'<!DOCTYPE score-partwise', raw)

    def test_identical_content_is_not_rewritten_but_a_change_is(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'x.mxl')
            mxl_io.write_mxl(self.score(), p)
            os.utime(p, (1000, 1000))
            self.assertFalse(mxl_io.write_mxl(self.score(), p))
            self.assertEqual(os.stat(p).st_mtime, 1000)               # untouched
            other = self.score()
            other.find('work/work-title').text = 'U'
            self.assertTrue(mxl_io.write_mxl(other, p))
            self.assertGreater(os.stat(p).st_mtime, 1000)
            self.assertEqual(mxl_io.read_root(p).findtext('work/work-title'), 'U')

    def test_a_damaged_file_is_replaced(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'x.mxl')
            Path(p).write_bytes(b'not a zip')
            self.assertTrue(mxl_io.write_mxl(self.score(), p))

    def test_rewrite_member_keeps_the_other_members(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = os.path.join(d, 'a.mxl'), os.path.join(d, 'b.mxl')
            mxl_io.write_mxl(self.score(), a)
            mxl_io.rewrite_member(a, b, 'a.musicxml', b'<score-partwise/>')
            self.assertEqual(mxl_io.read_member(b), ('a.musicxml', b'<score-partwise/>'))


class MusicCore(unittest.TestCase):
    def test_midi_of_pitch_and_note(self):
        n = ET.fromstring('<note><pitch><step>B</step><alter>-1</alter><octave>3</octave></pitch></note>')
        self.assertEqual(music_core.midi_of(n), 58)
        self.assertEqual(music_core.midi_of(n.find('pitch')), 58)
        self.assertEqual(music_core.midi_of(ET.fromstring('<pitch><step>C</step><octave>4</octave></pitch>')), 60)

    def test_legal_split_uses_the_shared_table(self):
        self.assertEqual(music_core.legal_split(28), [24, 4])
        self.assertEqual(music_core.legal_split(5), [4, 1])
        self.assertEqual(music_core.legal_split(1.5), [1, 0.5])
        self.assertEqual(bench_notation.LEGAL, [16, 12, 8, 6, 4, 3, 2, 1, 0.5])


class Fresh(unittest.TestCase):
    def test_mp3_is_stale_only_when_missing_empty_or_older(self):
        with tempfile.TemporaryDirectory() as d:
            x, m = Path(d) / 's full.mxl', Path(d) / 's full.mp3'
            x.write_text('x')
            os.utime(x, (2000, 2000))
            self.assertTrue(full_to_mp3.is_stale(x, m))              # missing
            m.write_bytes(b'')
            self.assertTrue(full_to_mp3.is_stale(x, m))              # empty
            m.write_bytes(b'mp3')
            os.utime(m, (1000, 1000))
            self.assertTrue(full_to_mp3.is_stale(x, m))              # older than the score
            os.utime(m, (3000, 3000))
            self.assertFalse(full_to_mp3.is_stale(x, m))


if __name__ == '__main__':
    unittest.main()
