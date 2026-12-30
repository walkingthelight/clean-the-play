"""Version 2.1.2: benchmarks turned into saxes, and filed plays transcribed again."""
import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from clean_the_play import full_to_mp3, musescore, mxl_io, run
from clean_the_play import sax_benchmarks as S

INPUTS = ROOT / 'examples' / 'greensleeves' / 'inputs'


def score(*midi, staves=1):
    notes = ''.join(f'<note><pitch><step>C</step><alter>{p % 12}</alter><octave>{p // 12 - 1}</octave></pitch><duration>1</duration></note>' for p in midi)
    return ET.fromstring('<score-partwise><part-list><score-part id="P1"><part-name>Voice</part-name></score-part></part-list><part id="P1">'
                         f'<measure number="1"><attributes><divisions>1</divisions><staves>{staves}</staves></attributes>{notes}</measure></part></score-partwise>')


class Choice(unittest.TestCase):
    def test_alto_then_tenor_then_baritone_then_soprano(self):
        self.assertEqual([S.choose(score(*r))[0] for r in ((49, 80), (48, 76), (43, 62), (60, 84))], ['alto', 'tenor', 'baritone', 'soprano'])

    def test_a_melody_that_fits_none_and_a_two_staff_benchmark_are_left(self):
        self.assertIsNone(S.choose(score(50, 81))[0])
        self.assertEqual(S.choose(score(50, 81), closest=True)[0], 'alto')
        self.assertIsNone(S.choose(score(60, 70, staves=2))[0])


class Files(unittest.TestCase):
    MSCX = ('<museScore><Score><Part id="1"><trackName>Voice</trackName><Instrument id="voice"><longName>Voice</longName>'
            '<Articulation><velocity>90</velocity></Articulation></Instrument></Part>'
            '<Part id="2"><trackName>Piano</trackName><Instrument id="piano"></Instrument></Part><Staff id="1">notes</Staff></Score></museScore>')

    def test_mscz_changes_only_the_first_part_and_its_sound(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'x_benchmark.mscz'
            piano = {'partId': '2', 'instrumentId': 'piano', 'in': 'kept'}
            with zipfile.ZipFile(p, 'w') as z:
                z.writestr('x.mscx', self.MSCX)
                z.writestr('audiosettings.json', json.dumps({'tracks': [piano, {'partId': '1', 'instrumentId': 'voice', 'in': 'old', 'out': 'mix'}]}))
                z.writestr('other', 'same')
            S.convert_mscz(p, 'tenor')
            with zipfile.ZipFile(p) as z:
                x, a, other = z.read('x.mscx').decode(), json.loads(z.read('audiosettings.json')), z.read('other')
            self.assertEqual(musescore.part_instruments(x), {'1': 'tenor-saxophone', '2': 'piano'})
            self.assertEqual(musescore.part_names(x), {'1': 'Tenor Saxophone', '2': 'Piano'})
            self.assertIn('<velocity>90</velocity>', x)
            self.assertTrue(x.endswith(self.MSCX[self.MSCX.index('<Part id="2">'):]))
            self.assertNotIn('transpose', x)
            self.assertEqual(a['tracks'][0], piano)
            self.assertEqual((a['tracks'][1]['in'], a['tracks'][1]['out']), (full_to_mp3.muse_entry('tenor'), 'mix'))
            self.assertEqual(other, b'same')

    def test_mxl_keeps_its_notes(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / 'x_benchmark.mxl'
            mxl_io.write_mxl(score(60, 70), str(p))
            before = ET.tostring(mxl_io.read_root(p).find('part'))
            S.convert_mxl(p, 'alto')
            r = mxl_io.read_root(p)
            self.assertEqual(ET.tostring(r.find('part')), before)
            self.assertEqual(r.findtext('.//instrument-sound'), 'wind.reed.saxophone.alto')


class Regenerate(unittest.TestCase):
    def test_replaces_transcripts_where_they_are_and_leaves_the_plays(self):
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            d = Path(d)
            for sub in ('plays', 'bench', 'out/_best'):
                (d / sub).mkdir(parents=True)
            shutil.copy(INPUTS / 'greensleeves_benchmark.mxl', d / 'bench')
            shutil.copy(INPUTS / 'greensleeves_play.mid', d / 'plays' / 'greensleeves 261217.mid')
            shutil.copy(INPUTS / 'greensleeves_play2.mid', d / 'plays' / 'greensleeves 261217_2.mid')
            shutil.copy(INPUTS / 'greensleeves_play.mid', d / 'plays' / 'other-song 261217.mid')
            (d / 'out' / 'greensleeves 261217.mxl').write_text('old')
            (d / 'out' / '_best' / 'greensleeves 261217_2.mxl').write_text('old')
            args = [str(d / x) for x in ('plays', 'bench', 'out', 'dedupe', 'reports')]
            self.assertEqual(run.regenerate(*args), ['other-song'])
            self.assertEqual(sorted(p.name for p in (d / 'out').glob('*.mxl')), ['greensleeves 261217.mxl'])
            for p in (d / 'out' / 'greensleeves 261217.mxl', d / 'out' / '_best' / 'greensleeves 261217_2.mxl'):
                mxl_io.read_root(p)
            self.assertEqual(len(list((d / 'plays').iterdir())), 3)
            self.assertEqual([p.name for p in (d / 'reports').iterdir()], ['greensleeves_benchmark_transcription_report.md'])
            # a play that breaks halfway through a song: the whole song keeps what it had, and nothing else is left behind
            keep = {p: p.read_bytes() for p in d.rglob('*') if p.is_file()}
            real, calls = run.analyse_file, []

            def breaks(*a):
                calls.append(a)
                if len(calls) == 2:
                    raise IndexError('boom')
                off, As, log = real(*a)
                return off, As[:1], log
            with mock.patch.object(run, 'analyse_file', side_effect=breaks):
                self.assertEqual(run.regenerate(*args, songs=['greensleeves']), ['greensleeves'])
            self.assertEqual({p: p.read_bytes() for p in d.rglob('*') if p.is_file()}, keep)
            with mock.patch.object(run, 'analyse_file', return_value=(0, [], [])):
                run.regenerate(*args, songs=['greensleeves'])
            self.assertEqual(list((d / 'out').rglob('*.mxl')) + list((d / 'dedupe').iterdir()), [])     # nothing aligns: no stale files


if __name__ == '__main__':
    unittest.main()
