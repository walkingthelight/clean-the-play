"""Version 2.1: the O(N*K) alignment against the plain one, the batched MuseScore launch, and close triplets keeping their own onsets."""
import json
import random
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from clean_the_play import align_lib as A, dedupe_takes as D, musescore, transcribe as T  # noqa: E402


def plain_align(clusters, flat, first, off):
    """The straightforward version: every earlier note tried for every note (slow, obviously right)."""
    INF, N, K = A.INF, len(clusters), len(flat)
    dp = [[[INF, INF] for _ in range(K)] for _ in range(N)]
    par = [[[None, None] for _ in range(K)] for _ in range(N)]
    for k in range(K):
        dp[0][k][0] = (0.0 if k == 0 else 6.0 + (0.0 if first[k] else 2.0)) + A.emit_cost(clusters[0]['top'], flat[k]['midi'], off)
    for j in range(1, N):
        for k in range(K):
            for e in (0, 1):
                v = dp[j - 1][k][e] + A.EXTRA_COST
                if v < dp[j][k][1]:
                    dp[j][k][1], par[j][k][1] = v, (k, e)
            best, bp = INF, None
            for kp in range(K):
                for e in (0, 1):
                    v = dp[j - 1][kp][e] + A.trans_cost(kp, k, first)
                    if v < best:
                        best, bp = v, (kp, e)
            dp[j][k][0], par[j][k][0] = best + A.emit_cost(clusters[j]['top'], flat[k]['midi'], off), bp
    best, bs = INF, None
    for k in range(K):
        for e in (0, 1):
            if dp[N - 1][k][e] < best:
                best, bs = dp[N - 1][k][e], (k, e)
    path = [None] * N
    k, e = bs
    for j in range(N - 1, -1, -1):
        path[j] = (k, e)
        if par[j][k][e] is None:
            break
        k, e = par[j][k][e]
    return best, path


class Align(unittest.TestCase):
    def test_same_cost_and_path_as_the_plain_version(self):
        rng = random.Random(21)
        for trial in range(600):
            n, k, pitches = rng.randint(1, 16), rng.randint(1, 16), rng.choice([2, 4, 12])
            flat = [dict(midi=60 + rng.randrange(pitches)) for _ in range(k)]
            tops = [60 + rng.randrange(pitches) for _ in range(n)]
            if trial % 2:                       # a performance: mostly the next note, with skips and restarts
                at = 0
                for j in range(n):
                    tops[j] = flat[at % k]['midi']
                    at += rng.choice([1, 1, 1, 1, 2, 0, -3])
            first = [rng.random() < 0.3 for _ in range(k)]
            off = rng.choice([0, 0, 5])
            args = ([dict(top=t) for t in tops], flat, first, off)
            self.assertEqual(A.align(*args), plain_align(*args), trial)


def bench(divisions, notes):
    """One 4/4 bar; notes: (step, duration in divisions)."""
    body = ''.join(f'<note><pitch><step>{s}</step><octave>4</octave></pitch><duration>{d}</duration><voice>1</voice></note>' for s, d in notes)
    return ET.fromstring('<score-partwise><part-list><score-part id="P1"><part-name>B</part-name></score-part></part-list><part id="P1">'
                         f'<measure number="1"><attributes><divisions>{divisions}</divisions><key><fifths>0</fifths></key><time><beats>4</beats>'
                         f'<beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef></attributes>{body}</measure></part></score-partwise>')


class CloseTriplets(unittest.TestCase):
    def setUp(self):                            # dotted quarter, three triplet sixteenths, half note
        self.root = bench(12, [('C', 18), ('D', 2), ('E', 2), ('F', 2), ('G', 24)])
        _, _, self.measures, self.flat, _, self.info = A.parse_score(self.root)

    def test_slots(self):
        self.assertEqual([f['slot'] for f in self.flat], [0, 6, 6.5, 7.5, 8])
        self.assertEqual(A.melody_slots([0, 4 / 3, 8 / 3, 4]), [0, 1, 3, 4])            # eighth triplets already fit
        self.assertEqual(A.melody_slots([4, 4.5, 5]), [4, 4.5, 5])                       # written 32nds
        self.assertEqual(A.melody_slots([4.5, 6]), [4, 6])                               # one alone goes to the sixteenth, as before

    def stack(self):
        events = [dict(start=f['pos'], dur=f['dur'], pitches=[f['midi']], kind='melody') for f in self.flat]
        inst = dict(ok=True, events=events, flags=[], reasons=[])
        return T.build_stack_score(self.measures, [dict(name='Take 1', bars={0: inst}, labels={})], 't', self.info)

    def test_transcription_keeps_every_note_and_the_bar_length(self):
        sc = self.stack()
        div = int(sc.findtext('part/measure/attributes/divisions'))
        for part in sc.findall('part'):
            self.assertEqual(sum(int(n.findtext('duration')) for n in part.iter('note')), 4 * div)
        (_, _, events), = D.read_takes(sc, self.measures)
        self.assertEqual([(e['on'], e['pitch']) for e in events], [(0, 60), (6, 62), (6.5, 64), (7.5, 65), (8, 67)])

    def test_dedupe_agrees_with_the_melody_on_each_of_them(self):
        root, part, measures, flat, _, info = A.parse_score(self.stack())
        sc, stats = D.build(root, part, measures, flat, info, D.read_takes(root, measures), 't')
        self.assertEqual((stats['common_chords'], stats['unique_notes'], stats['moved_not_score']), (5, 0, 0))
        common = sc.findall('part')[1]
        self.assertEqual(sum(int(n.findtext('duration')) for n in common.iter('note')), 4 * int(common.findtext('measure/attributes/divisions')))
        self.assertEqual(sum(n.findtext('type') == '32nd' for n in common.iter('note')), 2)


class Launches(unittest.TestCase):
    def convert(self, fails=()):
        """mxls_to_mscz on three files with a stand-in for MuseScore whose batch launch cannot make `fails`."""
        calls = []

        def run(cmd, **_):
            calls.append(cmd)
            if '-j' in cmd:
                jobs = [(j['in'], j['out']) for j in json.loads(Path(cmd[cmd.index('-j') + 1]).read_text())]
                jobs = [j for j in jobs if Path(j[0]).stem not in fails]
            else:
                jobs = [] if 'never' in cmd[-1] else [(cmd[-1], cmd[cmd.index('-o') + 1])]
            for a, b in jobs:
                Path(b).write_text(f'made from {Path(a).stem}')
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(musescore.subprocess, 'run', run), mock.patch.object(musescore, 'reset_beams'):
            names = ['a', 'b', 'never']
            for n in names:
                (Path(d) / f'{n}.mscz').write_text('old')
            made = musescore.mxls_to_mscz([(Path(d) / f'{n}.mxl', Path(d) / f'{n}.mscz') for n in names], tmp)
            return calls, {p.stem for p in made}, {n: (Path(d) / f'{n}.mscz').read_text() for n in names}

    def test_one_launch_for_every_file(self):
        calls, made, _ = self.convert()
        self.assertEqual((len(calls), made), (1, {'a', 'b', 'never'}))
        self.assertIn('-S', calls[0])

    def test_musescore_is_given_the_name_of_the_target(self):
        """MuseScore names the score inside a .mscz after the file it writes, so the scratch file carries the target's name."""
        outs = []

        def run(cmd, **_):
            if '-j' in cmd:                                                  # the batch makes nothing, so every file is retried alone too
                outs.append([Path(j['out']) for j in json.loads(Path(cmd[cmd.index('-j') + 1]).read_text())])
            else:
                outs.append([Path(cmd[cmd.index('-o') + 1])])
                outs[-1][0].write_text(f'made from {Path(cmd[-1]).stem}')
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(musescore.subprocess, 'run', run), mock.patch.object(musescore, 'reset_beams'):
            targets = [Path(d) / 'x' / 'song full.mscz', Path(d) / 'y' / 'song full.mscz', Path(d) / 'y' / 'other full.mscz']
            for t in targets:
                t.parent.mkdir(exist_ok=True)
            made = musescore.mxls_to_mscz([(Path(d) / f'{i}.mxl', t) for i, t in enumerate(targets)], tmp)
            texts = [t.read_text() for t in targets]
        batch, *alone = outs
        self.assertEqual([p.name for p in batch], [t.name for t in targets])
        self.assertEqual([p for p, in alone], batch)
        self.assertEqual(len(set(batch)), 3)                                 # one name in two folders: two scratch files
        self.assertEqual((made, texts), (set(targets), ['made from 0', 'made from 1', 'made from 2']))

    def test_a_missing_file_is_retried_alone_and_a_failed_one_keeps_its_old_score(self):
        calls, made, text = self.convert(fails=('b', 'never'))
        self.assertEqual((len(calls), made), (3, {'a', 'b'}))
        self.assertEqual(text, {'a': 'made from a', 'b': 'made from b', 'never': 'old'})


if __name__ == '__main__':
    unittest.main()
