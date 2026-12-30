"""add_chords: chords from a fuller file into a copy of the benchmark. Invented tunes only."""
import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
import zipfile
from unittest import mock
import xml.etree.ElementTree as ET
from contextlib import redirect_stdout
from fractions import Fraction as Fr
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from clean_the_play import add_chords as C
from clean_the_play import musescore, mxl_io

STEPS = dict(C=0, D=2, E=4, F=5, G=7, A=9, B=11)
TUNE = ['C4 D E F', 'G8 F E4 D C', 'E4 G A2', 'G4. F8 E2', 'D4 F A G', 'E8 E D4 C2', 'F4 A G8 F E4', 'D2 G', 'C4 E8 D C2', 'A4 G F E', 'D8 E F4 G2', 'C1']


def bar(text, shift=0):
    """'C4 D8 E4. r2' -> [(midi or None, quarters)]; the length carries on until another is given."""
    out, q = [], 1.0
    for w in text.split():
        name, num = w[0], w[1:]
        if num:
            q = 4 / int(num.rstrip('.')) * (1.5 if num.endswith('.') else 1)
        out.append((None if name == 'r' else 72 + STEPS[name] + shift, q))
    return out


def score(bars, fifths=0, shift=0, chords=None, marks=None, pickup=False, transpose=None, title='t', extra_part=None):
    """A one-part score. chords: {bar index: [(beat, root step, alter, kind, text, bass or None)]}; marks: {bar index: (left xml, right xml)}."""
    spell = {0: 'C', 1: 'Db', 2: 'D', 3: 'Eb', 4: 'E', 5: 'F', 6: 'Gb', 7: 'G', 8: 'Ab', 9: 'A', 10: 'Bb', 11: 'B'}

    def part(pid, bars):
        x = f'<part id="{pid}">'
        for i, b in enumerate(bars):
            left, right = (marks or {}).get(i, ('', ''))
            x += f'<measure number="{i + (0 if pickup else 1)}"' + (' implicit="yes"' if pickup and i == 0 else '') + '>'
            if i == 0:
                x += f'<attributes><divisions>8</divisions><key><fifths>{fifths}</fifths></key><time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef>'
                x += (f'<transpose><chromatic>{transpose}</chromatic></transpose>' if transpose else '') + '</attributes>'
            x += left
            at = 0
            todo = sorted((chords or {}).get(i, []))
            for midi, q in bar(b, shift):
                while todo and todo[0][0] < at + q:
                    beat, step, alter, kind, text, bass = todo.pop(0)
                    x += (f'<harmony><root><root-step>{step}</root-step><root-alter>{alter}</root-alter></root><kind text="{text}">{kind}</kind>'
                          + (f'<bass><bass-step>{bass[0]}</bass-step><bass-alter>{bass[1]}</bass-alter></bass>' if bass else '')
                          + f'<offset>{int((beat - at) * 8)}</offset></harmony>')
                if midi is None:
                    head = '<rest/>'
                else:
                    s = spell[midi % 12]
                    head = f'<pitch><step>{s[0]}</step>' + ('<alter>-1</alter>' if len(s) > 1 else '') + f'<octave>{midi // 12 - 1}</octave></pitch>'
                ty = {4: ('whole', 0), 2: ('half', 0), 1.5: ('quarter', 1), 1: ('quarter', 0), .5: ('eighth', 0), 3: ('half', 1)}[q]
                x += f'<note>{head}<duration>{int(q * 8)}</duration><voice>1</voice><type>{ty[0]}</type>' + '<dot/>' * ty[1] + '</note>'
                at += q
            x += right + '</measure>'
        return x + '</part>'
    parts = [('P1', bars)] + ([('P2', extra_part)] if extra_part else [])
    pl = ''.join(f'<score-part id="{p}"><part-name>{p}</part-name></score-part>' for p, _ in parts)
    return ET.fromstring(f'<score-partwise version="4.0"><work><work-title>{title}</work-title></work><part-list>{pl}</part-list>' + ''.join(part(p, b) for p, b in parts) + '</score-partwise>')


FWD = '<barline location="left"><repeat direction="forward"/></barline>'
BACK = '<barline location="right"><repeat direction="backward"/></barline>'


def end(n, right='', back=False):
    return (f'<barline location="left"><ending number="{n}" type="start"/></barline>',
            f'<barline location="right"><ending number="{n}" type="stop"/>' + ('<repeat direction="backward"/>' if back else '') + '</barline>')


def match(bench, full):
    return C.match(C.read_tune(bench), C.read_tune(full))


class LiningUp(unittest.TestCase):
    def test_the_same_tune_in_the_same_key(self):
        m = match(score(TUNE), score(TUNE))
        self.assertEqual((m.clear, m.shift, m.start, m.percent, m.reasons), (True, 0, 0, 100, []))

    def test_another_key(self):
        m = match(score(TUNE, -2, -2), score(TUNE))
        self.assertEqual((m.clear, m.shift, m.start), (True, -2, 0))
        self.assertTrue(match(score(TUNE, -2, 10), score(TUNE)).clear)                # and an octave away

    def test_a_key_signature_that_does_not_go_with_the_notes(self):
        m = match(score(TUNE, -3, -2), score(TUNE))
        self.assertFalse(m.clear)
        self.assertIn('key', ' '.join(m.reasons))

    def test_an_intro_and_an_ending_are_extra(self):
        m = match(score(TUNE), score(['r1', 'E2 G', *TUNE, 'r1']))
        self.assertEqual((m.clear, m.start), (True, 2))

    def test_extra_bars_in_the_middle_are_not_clear(self):
        m = match(score(TUNE), score([*TUNE[:6], 'r1', *TUNE[6:]]))
        self.assertFalse(m.clear)
        self.assertEqual(m.percent, 50)

    def test_another_pickup_is_not_clear(self):
        m = match(score(['G4', *TUNE], pickup=True), score(['r4 G', *TUNE], pickup=True))
        self.assertFalse(m.clear)
        self.assertIn('bar 1', ' '.join(m.reasons))
        self.assertFalse(match(score(['G4', *TUNE], pickup=True), score(TUNE)).clear)
        self.assertTrue(match(score(['G4', *TUNE], pickup=True), score(['G4', *TUNE], pickup=True)).clear)

    def test_ninety_percent_of_the_sung_bars(self):
        tune = TUNE[:10]
        one, two = list(tune), list(tune)
        one[4] = two[4] = 'D4 F A A'
        two[6] = 'F4 A A8 F E4'
        self.assertEqual((match(score(tune), score(one)).clear, match(score(tune), score(one)).percent, match(score(tune), score(one)).bars[4]), (True, 90, False))
        m = match(score(tune), score(two))
        self.assertEqual((m.clear, m.percent), (False, 80))
        self.assertIn('80%', ' '.join(m.reasons))
        first = ['C4 D E E', *tune[1:]]
        self.assertFalse(match(score(tune), score(first)).clear)                      # the first and last sung bars have to match
        self.assertFalse(match(score(tune), score([*tune[:-1], 'A4 G F D'])).clear)

    def test_a_rhythm_that_differs_is_a_difference(self):
        self.assertFalse(match(score(TUNE), score([*TUNE[:3], 'G4 F E2', *TUNE[4:]])).bars[3])

    def test_the_same_note_split_by_a_tie_is_the_same(self):
        r = score(TUNE)
        n = r.findall('.//measure')[11].find('note')
        n.find('duration').text = '16'
        n.append(ET.fromstring('<tie type="start"/>'))
        n2 = ET.fromstring(ET.tostring(n))
        n2.find('tie').set('type', 'stop')
        r.findall('.//measure')[11].append(n2)
        self.assertEqual(match(score(TUNE), r).percent, 100)

    def test_a_tune_that_only_looks_alike(self):
        other = ['C4 D E F', 'G8 F E4 D C', 'A4 A G2', 'F4 F E2', 'D4 D C2', 'E4 E D2', 'F4 A G8 F E4', 'D4 B D2', 'C4 G C2', 'A4 G F E', 'B8 D F4 E2', 'C1']
        m = match(score(TUNE), score(other))
        self.assertFalse(m.clear)
        self.assertEqual(m.percent, 41)
        self.assertIn('differing: bar(s) 3, 4, 5', ' '.join(m.reasons))

    def test_a_tune_that_fits_in_two_places(self):
        m = match(score(TUNE), score(TUNE * 2))
        self.assertFalse(m.clear)
        self.assertIn('2 places', ' '.join(m.reasons))

    def test_the_melody_can_be_in_another_part(self):
        full = score(['C1'] * 12, extra_part=TUNE)
        self.assertEqual((match(score(TUNE), full).clear, match(score(TUNE), full).part), (True, 1))

    def test_a_transposing_instrument_is_not_clear(self):
        self.assertFalse(match(score(TUNE), score(TUNE, transpose=-3)).clear)
        self.assertFalse(match(score(TUNE, transpose=-3), score(TUNE)).clear)

    def test_an_empty_score(self):
        self.assertFalse(match(score(['r1'] * 3), score(TUNE)).clear)
        self.assertFalse(match(score(TUNE), score(['r1'] * 3)).clear)


class Repeats(unittest.TestCase):
    ROLLED = dict(bars=TUNE[:4] + ['A2 G', 'C2 r'], marks={0: (FWD, ''), 4: end(1, back=True), 5: end(2)})
    WRITTEN = [*TUNE[:4], 'A2 G', *TUNE[:4], 'C2 r']

    def test_a_benchmark_written_out_against_repeats(self):
        m = match(score(self.WRITTEN), score(**self.ROLLED))
        self.assertEqual((m.clear, m.order), (True, [0, 1, 2, 3, 4, 0, 1, 2, 3, 5]))

    def test_the_same_repeats_on_both_sides(self):
        m = match(score(**self.ROLLED), score(**self.ROLLED))
        self.assertEqual((m.clear, m.order), (True, [0, 1, 2, 3, 4, 5]))

    def test_other_repeats_or_endings_are_not_clear(self):
        no_endings = dict(bars=self.ROLLED['bars'], marks={0: (FWD, ''), 4: ('', BACK)})
        for bench, full in ((self.ROLLED, no_endings), (no_endings, self.ROLLED), (self.ROLLED, dict(bars=self.WRITTEN)), (self.ROLLED, dict(bars=self.ROLLED['bars']))):
            m = match(score(**bench), score(**full))
            self.assertFalse(m.clear)
            self.assertIn('repeat', ' '.join(m.reasons))

    def test_repeats_that_cannot_be_read_for_sure_are_not_clear(self):
        marks = {0: (FWD, ''), 2: end(1, back=True), 3: end(2), 5: ('', BACK)}         # the second repeat has no start sign
        m = match(score(TUNE), score(TUNE[:6], marks=marks))
        self.assertFalse(m.clear)
        self.assertIn('repeat', ' '.join(m.reasons))


class Spelling(unittest.TestCase):
    def test_roots_move_by_the_keys(self):
        # MuseScore's numbers: 14 C, 13 F, 12 Bb, 11 Eb, 17 A, 7 Cb, 19 B, 20 F#
        self.assertEqual([C.move(t, d) for t, d in ((14, -2), (12, -2), (17, 2), (14, 5), (13, 0))], [12, 10, 19, 19, 13])
        self.assertEqual(C.move(7, -3), 16)              # Cb would become Ebb: written D, never a double flat
        self.assertEqual(C.move(26, 3), 17)              # and B# would become Gx: written A


MSCX = """<museScore version="4.70"><Score><Part id="1"><Staff id="1"/><Instrument id="alto"/></Part><Staff id="1">
<Measure><voice><TimeSig><sigN>4</sigN><sigD>4</sigD></TimeSig><Chord><durationType>half</durationType><Note><pitch>72</pitch></Note></Chord>
<Tuplet><normalNotes>2</normalNotes><actualNotes>3</actualNotes><baseNote>eighth</baseNote></Tuplet>
<Chord><durationType>eighth</durationType></Chord><Chord><durationType>eighth</durationType></Chord><Chord><durationType>eighth</durationType></Chord><endTuplet/>
<Chord><acciaccatura/><durationType>eighth</durationType></Chord><Rest><dots>1</dots><durationType>eighth</durationType></Rest><Chord><durationType>16th</durationType></Chord></voice></Measure>
<Measure><voice><Rest><durationType>measure</durationType><duration>4/4</duration></Rest></voice></Measure></Staff></Score></museScore>"""


class Placing(unittest.TestCase):
    def test_a_long_note_has_a_length(self):
        self.assertEqual(C.length_of(ET.fromstring('<Rest><durationType>long</durationType></Rest>')), 16)

    def test_positions_through_tuplets_grace_notes_and_dots(self):
        m = ET.fromstring(MSCX).findall('.//Measure')
        self.assertEqual([p for p, _ in C.voice_starts(m[0].find('voice'))[0]], [0, Fr(2), Fr(7, 3), Fr(8, 3), Fr(3), Fr(15, 4)])
        self.assertEqual(C.voice_starts(m[1].find('voice'))[1], 4)

    def test_put_and_read_back(self):
        root = ET.fromstring(MSCX)
        want = [(0, Fr(0), [(12, None, None)]), (0, Fr(1), [(17, 'm7(b5)', None)]), (0, Fr(7, 3), [(14, '7', 12)]), (1, Fr(0), [(None, 'N.C.', None)]), (1, Fr(5, 2), [(11, 'maj7', None)])]
        for b, pos, infos in want:
            C.put(root, C.Chord(b, pos, infos))
        self.assertEqual([(c.bar, c.pos, c.infos) for c in C.read_chords(root)[0]], want)


@unittest.skipUnless(musescore.MSCORE.exists(), 'needs MuseScore 4')
class WholeRun(unittest.TestCase):
    CHORDS = {0: [(0, 'C', 0, 'major', '', None), (2, 'A', 0, 'half-diminished', 'm7(b5)', None)], 1: [(1.5, 'B', -1, 'dominant', '7', ('F', 0))],
              4: [(0, 'D', 0, 'minor-seventh', 'm7', None)], 11: [(0, 'C', 0, 'major-sixth', '6', None), (3, 'E', -1, 'major-seventh', 'maj7', None)]}

    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.d = Path(self.t.name)
        for n in ('bench', 'full', 'tmp'):
            (self.d / n).mkdir()

    def files(self, folder, scores):
        jobs = []
        for i, (name, root) in enumerate(scores.items()):
            p = self.d / folder / name
            p.parent.mkdir(exist_ok=True, parents=True)
            if name.endswith('.mxl'):
                mxl_io.write_mxl(root, p)
            else:
                mxl_io.write_mxl(root, self.d / 'tmp' / f'{folder}{i}.mxl')
                jobs.append((self.d / 'tmp' / f'{folder}{i}.mxl', p))
        if jobs:
            musescore.mxls_to_mscz(jobs, self.d / 'tmp')

    def run_it(self, *more):
        before = {p: hashlib.sha1(p.read_bytes()).hexdigest() for f in ('bench', 'full') for p in (self.d / f).rglob('*') if p.is_file()}
        out = io.StringIO()
        with redirect_stdout(out):
            C.main(['--fuller', str(self.d / 'full'), '--benchmarks', str(self.d / 'bench'), '--out', str(self.d / 'out'), *more])
        after = {p: hashlib.sha1(p.read_bytes()).hexdigest() for f in ('bench', 'full') for p in (self.d / f).rglob('*') if p.is_file()}
        self.assertEqual(before, after)                                             # the originals are never touched
        return out.getvalue()

    def made(self):
        return sorted(p.name for p in (self.d / 'out').glob('*.mscz')) if (self.d / 'out').exists() else []

    def chords_in(self, name):
        with tempfile.TemporaryDirectory() as t:
            (again,) = musescore.resave([(self.d / 'out' / name, Path(t) / 'x.mscz')], t)
            return [(c.bar, c.pos, c.infos) for c in C.read_chords(C.read_mscx(again))[0]]

    def test_the_pairs(self):
        other = ['A4 A G2', 'F4 F E2'] * 6
        self.files('bench', {'same-tune_benchmark.mscz': score(TUNE), 'Low Tune (benchmark).mxl': score(TUNE, -2, -2), 'late_benchmark.mscz': score(TUNE),
                             'twice_benchmark.mscz': score(TUNE), 'alone_benchmark.mscz': score(TUNE), 'alike_benchmark.mscz': score(TUNE)})
        self.files('full', {'Same Tune.mscz': score(TUNE, chords=self.CHORDS), 'low_tune.mscz': score(TUNE, chords=self.CHORDS),
                            'late.mscz': score(['r1', *TUNE], chords={0: [(0, 'G', 0, 'dominant', '7', None)], 1: [(2, 'F', 0, 'major', '', None)]}),
                            'twice.mscz': score(TUNE), 'more/Twice.mscz': score(TUNE), 'alike.mscz': score([*TUNE[:6], *other[:6]], chords=self.CHORDS)})
        dry = self.run_it()
        self.assertEqual((self.made(), (self.d / 'out').exists()), ([], False))                # nothing is written without --apply
        self.assertIn('--apply', dry)
        text = self.run_it('--apply')
        self.assertEqual(self.made(), ['Low Tune (benchmark).mscz', 'late_benchmark.mscz', 'same-tune_benchmark.mscz'])
        self.assertEqual(self.chords_in('same-tune_benchmark.mscz'), [
            (0, 0, [(14, None, None)]), (0, 2, [(17, 'm7(b5)', None)]), (1, Fr(3, 2), [(12, '7', 13)]), (4, 0, [(16, 'm7', None)]), (11, 0, [(14, '6', None)]), (11, 3, [(11, 'maj7', None)])])
        self.assertEqual(self.chords_in('Low Tune (benchmark).mscz')[:3], [(0, 0, [(12, None, None)]), (0, 2, [(15, 'm7(b5)', None)]), (1, Fr(3, 2), [(10, '7', 11)])])
        self.assertEqual(self.chords_in('late_benchmark.mscz'), [(0, 2, [(13, None, None)])])
        line = {k: next(x for x in text.splitlines() if x.lstrip('- ').startswith(k)) for k in ('twice', 'alone', 'alike')}
        self.assertIn('2 files', line['twice'])
        self.assertIn('no file', line['alone'])
        self.assertIn('50%', line['alike'])
        self.assertIn('G7', text)                                                           # the intro's chord is listed, with why
        self.assertIn('before the benchmark starts', text)
        # the copy is the benchmark, note for note
        with tempfile.TemporaryDirectory() as t:
            made = musescore.msczs_to_mxl([(self.d / 'out' / 'same-tune_benchmark.mscz', Path(t) / 'a.mxl'), (self.d / 'bench' / 'same-tune_benchmark.mscz', Path(t) / 'b.mxl')], t)
            self.assertEqual(len(made), 2)
            a, b = (C.read_tune(mxl_io.read_root(Path(t) / f'{k}.mxl')) for k in 'ab')
        self.assertEqual(a, b)
        # a second run leaves what is there alone
        stamp = (self.d / 'out' / 'late_benchmark.mscz').stat().st_mtime_ns
        self.assertIn('already there', self.run_it('--apply'))
        self.assertEqual((self.d / 'out' / 'late_benchmark.mscz').stat().st_mtime_ns, stamp)

    def test_a_chord_over_a_bar_that_differs_is_listed_not_placed(self):
        full = list(TUNE)
        full[4] = 'D4 F A A'
        self.files('bench', {'x_benchmark.mscz': score(TUNE)})
        self.files('full', {'x.mscz': score(full, chords=self.CHORDS)})
        text = self.run_it('--apply')
        self.assertEqual({b for b, _, _ in self.chords_in('x_benchmark.mscz')}, {0, 1, 11})
        self.assertRegex(text, r'Dm7.*bar 5.*differs')

    def test_repeats_bring_their_chords_each_time(self):
        self.files('bench', {'x_benchmark.mscz': score(Repeats.WRITTEN)})
        self.files('full', {'x.mscz': score(**Repeats.ROLLED, chords={1: [(1, 'G', 0, 'dominant', '7', None)], 5: [(0, 'C', 0, 'major', '', None)]})})
        self.run_it('--apply')
        self.assertEqual([(b, p) for b, p, _ in self.chords_in('x_benchmark.mscz')], [(1, 1), (6, 1), (9, 0)])

    def test_a_benchmark_that_has_chords_is_left(self):
        self.files('bench', {'x_benchmark.mscz': score(TUNE, chords=self.CHORDS)})
        self.files('full', {'x.mscz': score(TUNE, chords=self.CHORDS)})
        self.assertRegex(self.run_it('--apply'), r'already done: nothing to add to its 6 chord')
        self.assertEqual(self.made(), [])

    def test_a_benchmark_with_some_chords_gets_only_the_others(self):
        mine = {0: [(0, 'C', 0, 'major', '', None), (2, 'F', 0, 'major', '', None)], 2: [(0, 'G', 0, 'major', '', None)]}
        self.files('bench', {'x_benchmark.mscz': score(TUNE, chords=mine)})
        self.files('full', {'x.mscz': score(TUNE, chords=self.CHORDS)})
        text = self.run_it('--apply')
        self.assertRegex(text, r'x_benchmark: 4 chord\(s\) from x.mscz')
        self.assertIn('1 chord(s) the same in both', text)
        self.assertRegex(text, r'differs at beat 3 of bar 1: the benchmark has F, the score Am7\(b5\)')
        self.assertIn('only the benchmark has G at beat 1 of bar 3', text)
        got = self.chords_in('x_benchmark.mscz')
        self.assertEqual([(b, p) for b, p, _ in got], [(0, 0), (0, 2), (1, Fr(3, 2)), (2, 0), (4, 0), (11, 0), (11, 3)])
        self.assertEqual(got[1][2], [(13, None, None)])                                   # its own F stays

    def test_as_many_chords_elsewhere_and_nothing_is_added(self):
        mine = {k: [(1, 'C', 0, 'major', '', None)] for k in range(6)}
        self.files('bench', {'x_benchmark.mscz': score(TUNE, chords=mine)})
        self.files('full', {'x.mscz': score(TUNE, chords=self.CHORDS)})
        self.assertIn('already done', self.run_it('--apply'))
        self.assertEqual(self.made(), [])

    def test_a_pairs_file_says_which_score_goes_with_which_benchmark(self):
        self.files('bench', {'x_benchmark.mscz': score(TUNE), 'y_benchmark.mscz': score(TUNE)})
        self.files('full', {'more/Another name v2.mscz': score(TUNE, chords=self.CHORDS), 'x.mscz': score(TUNE)})
        pairs = self.d / 'pairs.json'
        pairs.write_text(json.dumps({'x_benchmark.mscz': 'more/Another name v2.mscz'}))
        text = self.run_it('--pairs', str(pairs), '--apply')
        self.assertEqual(self.made(), ['x_benchmark.mscz'])
        self.assertNotIn('y_benchmark', text)
        for bad in ({'x_benchmark.mscz': 'gone.mscz'}, {'z_benchmark.mscz': 'x.mscz'}, {'x_benchmark.mscz': '../bench/x_benchmark.mscz'}, ['x']):
            pairs.write_text(json.dumps(bad))
            with self.assertRaises(SystemExit, msg=bad):
                self.run_it('--pairs', str(pairs))

    def test_a_fuller_file_with_no_chords(self):
        self.files('bench', {'x_benchmark.mscz': score(TUNE)})
        self.files('full', {'x.mscz': score(TUNE)})
        self.assertIn('no chords', self.run_it('--apply'))
        self.assertEqual(self.made(), [])

    def test_files_that_cannot_be_read_are_listed(self):
        self.files('bench', {'a_benchmark.mscz': score(TUNE), 'b_benchmark.mscz': score(TUNE), 'c_benchmark.mscz': score(TUNE)})
        (self.d / 'full' / '.A.mscz.icloud').write_bytes(b'x')
        (self.d / 'full' / '.other.mscz.icloud').write_bytes(b'x')
        (self.d / 'full' / 'b.mscz').write_bytes(b'not a score')
        self.files('full', {'c.mscz': score(TUNE, chords=self.CHORDS)})
        (self.d / 'full' / 'c.mscz').chmod(0)
        self.addCleanup((self.d / 'full' / 'c.mscz').chmod, 0o600)
        out = io.StringIO()
        with redirect_stdout(out):
            C.main(['--fuller', str(self.d / 'full'), '--benchmarks', str(self.d / 'bench'), '--out', str(self.d / 'out'), '--apply'])
        self.assertRegex(out.getvalue(), r'a_benchmark: A.mscz is in iCloud')
        self.assertRegex(out.getvalue(), r'2 file\(s\) in .* not on this Mac: A.mscz, other.mscz')
        self.assertRegex(out.getvalue(), r'b_benchmark: MuseScore could not read b.mscz')
        self.assertRegex(out.getvalue(), r'c_benchmark: c.mscz could not be read')
        self.assertEqual(self.made(), [])

    def test_one_odd_file_does_not_stop_the_run(self):
        self.files('bench', {'a_benchmark.mscz': score(TUNE), 'b_benchmark.mscz': score(TUNE)})
        self.files('full', {'a.mscz': score(TUNE, chords=self.CHORDS), 'b.mscz': score(TUNE, chords=self.CHORDS)})
        real = C.read_chords

        def breaks(root):
            if not breaks.done:
                breaks.done = True
                raise AttributeError('boom')
            return real(root)
        breaks.done = False
        with mock.patch.object(C, 'read_chords', side_effect=breaks):
            text = self.run_it('--apply')
        self.assertRegex(text, r'a_benchmark: could not be done: AttributeError: boom')
        self.assertEqual(self.made(), ['b_benchmark.mscz'])

    def test_a_benchmark_in_icloud_and_a_name_that_matches_nothing_are_listed(self):
        self.files('bench', {'a_benchmark.mscz': score(TUNE)})
        (self.d / 'bench' / '.gone_benchmark.mscz.icloud').write_bytes(b'x')
        self.files('full', {'a.mscz': score(TUNE, chords=self.CHORDS)})
        out = io.StringIO()
        with redirect_stdout(out):
            C.main(['nosuch', 'a', '--fuller', str(self.d / 'full'), '--benchmarks', str(self.d / 'bench'), '--out', str(self.d / 'out')])
            C.main(['--fuller', str(self.d / 'full'), '--benchmarks', str(self.d / 'bench'), '--out', str(self.d / 'out')])
        self.assertRegex(out.getvalue(), r'nosuch: no benchmark has this name')
        self.assertRegex(out.getvalue(), r'gone_benchmark: it is in iCloud')

    def test_an_mxl_beside_an_mscz_held_in_icloud_is_not_used(self):
        self.files('bench', {'a_benchmark.mxl': score(TUNE)})
        (self.d / 'bench' / '.a_benchmark.mscz.icloud').write_bytes(b'x')
        self.files('full', {'a.mscz': score(TUNE, chords=self.CHORDS)})
        self.assertIn('it is in iCloud', self.run_it('--apply'))
        self.assertEqual(self.made(), [])

    def test_a_copy_that_cannot_be_written_in_full_is_removed(self):
        self.files('bench', {'a_benchmark.mscz': score(TUNE)})
        self.files('full', {'a.mscz': score(TUNE, chords=self.CHORDS)})
        real = open

        class Full:                 # like a full disk: the write is buffered and the error comes when the file is closed
            def __init__(self, f):
                self.f = f

            def write(self, data):
                return self.f.write(data[:100])

            def __enter__(self):
                return self

            def __exit__(self, *a):
                self.f.close()
                raise OSError(28, 'No space left on device')

        def half(path, mode='r', *a, **k):
            f = real(path, mode, *a, **k)
            return Full(f) if mode == 'xb' else f
        with mock.patch.object(C, 'open', half, create=True):
            self.assertIn('No space left', self.run_it('--apply'))
        self.assertEqual(self.made(), [])

    def test_the_output_folder_cannot_be_one_of_the_others(self):
        for f in ('bench', 'full'):
            with self.assertRaises(SystemExit):
                C.main(['--fuller', str(self.d / 'full'), '--benchmarks', str(self.d / 'bench'), '--out', str(self.d / f), '--apply'])


if __name__ == '__main__':
    unittest.main()
