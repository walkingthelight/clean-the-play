"""margins: what is played before and after the melody goes on a Unique staff in the transcripts and dedupes, never in a combined score."""
import copy
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / 'src'), str(Path(__file__).resolve().parent)]
from test_every_strike import BEAT, WALK, tune
from clean_the_play import align_lib, extend_notes, margins, musescore, mxl_io, transcribe as T
from clean_the_play import dedupe_takes as D
from clean_the_play import full_takes as F

SONG = [*WALK, [('C', 2), (None, 2)], [(None, 4)]]           # the melody ends at beat 26 of 32


def transcript(bench, *takes):
    """The stacked score of these takes. A take: (first and last melody note played, extra (beat, pitch[, beats held]) notes)."""
    _, _, ms, flat, fim, info = bench
    As = []
    for ti, (span, extra) in enumerate(takes):
        notes = [(f['beat'], .9, f['midi']) for f in flat[slice(*span)]] + [(b, *(d or [.4]), p) for b, p, *d in extra]
        cl = align_lib.make_clusters(sorted((b * BEAT + 50, (b + d) * BEAT + 50, p, 70) for b, d, p in notes))
        cost, path = align_lib.align(cl, flat, fim, 0)
        As.append(T.analyse_take(cl, flat, 0, cost, path, ti))
    staves, _ = T.assign_staves([(i, T.build_instances(A, flat, ms)[0]) for i, A in enumerate(As, 1)])
    sc = T.build_stack_score(ms, staves, 't', info)
    plain = copy.deepcopy(sc)
    counts = margins.add(sc, margins.collect(As, staves, flat, ms), ms, info)
    return sc, counts, plain


def names(sc):
    return [sp.findtext('part-name') for sp in sc.findall('part-list/score-part')]


def on_unique(sc):
    """{beat: pitches} of the margin notes, as a reader gets them back."""
    out = {}
    for e in margins.take_out(copy.deepcopy(sc)):
        out.setdefault(e['on'] / 4, []).append(e['pitch'])
    return {b: sorted(p) for b, p in out.items()}


def shape(sc):
    div = [int(p.findtext('measure/attributes/divisions')) for p in sc.findall('part')]
    return [[(m.get('number'), m.get('implicit'), sum(int(n.findtext('duration')) for n in m.findall('note') if n.find('chord') is None
                                                      and (n.findtext('voice') or '1') == '1') / d) for m in p.findall('measure')] for p, d in zip(sc.findall('part'), div)]


class Transcripts(unittest.TestCase):
    def test_nothing_outside_the_melody_changes_nothing(self):
        sc, counts, plain = transcript(tune(*SONG), ((None, None), [(25, 55)]))
        self.assertEqual((sum(counts.values()), mxl_io.score_text(sc)), (0, mxl_io.score_text(plain)))

    def test_notes_inside_the_song_go_on_one_unique_staff_at_the_bottom(self):
        sc, counts, plain = transcript(tune(*SONG), ((None, None), [(27, 55), (29, 52)]))
        self.assertEqual(names(sc), ['M', 'Take 1', 'Unique'])
        self.assertEqual((on_unique(sc), counts), ({27: [55], 29: [52]}, dict(before=0, inside=2, after=0)))
        self.assertEqual({len(p.findall('measure')) for p in sc.findall('part')}, {8})
        for a, b in zip(sc.findall('part'), plain.findall('part')):
            self.assertEqual(mxl_io.score_text(a), mxl_io.score_text(b))                # the other staves are as they were

    def test_notes_outside_the_score_get_unnumbered_bars_and_bar_1_stays_bar_1(self):
        sc, counts, _ = transcript(tune(*SONG), ((None, None), [(-6, 50), (-1, 54), (33, 49), (30, 51)]))
        self.assertEqual((on_unique(sc), counts), ({-6: [50], -1: [54], 30: [51], 33: [49]}, dict(before=2, inside=1, after=1)))
        want = [('X1', 'yes', 4), ('X2', 'yes', 4), *((str(k), None, 4) for k in range(1, 9)), ('X3', 'yes', 4)]
        self.assertEqual(shape(sc), [want] * 3)
        self.assertEqual(len(sc.findall('part/measure/attributes/time')), 3)             # one time signature a staff, at its start

    def test_a_take_that_joins_late_and_leaves_early(self):
        sc, counts, _ = transcript(tune(*WALK, *WALK, [('C', 4)]), ((4, 36), [(1, 49), (38, 51)]))
        self.assertEqual((on_unique(sc), counts['inside']), ({1: [49], 38: [51]}, 2))

    def test_a_benchmark_bar_written_too_short_does_not_shift_them(self):
        bench = tune(*SONG)
        bar = bench[0].findall('part/measure')[7]
        for d in bar.iter('duration'):
            d.text = '4'                                        # a full-bar rest with half the length, as an edited score can have
        sc, _, _ = transcript(align_lib.parse_score(bench[0]), ((None, None), [(33, 49)]))
        self.assertEqual(on_unique(sc), {33: [49]})

    def test_all_the_takes_share_the_staff_and_a_fifth_voice_opens_another(self):
        sc, _, _ = transcript(tune(*SONG), ((None, None), [(27, 55, 2)]), ((None, None), [(27.5, 57, 2)]))
        self.assertEqual((names(sc), on_unique(sc)), (['M', 'Take 1', 'Take 2', 'Unique'], {27: [55], 27.5: [57]}))
        sc, _, _ = transcript(tune(*SONG), *(((None, None), [(27 + k / 2, 50 + k, 4)]) for k in range(5)))
        self.assertEqual(names(sc)[-2:], ['Unique 1', 'Unique 2'])
        self.assertEqual(len(on_unique(sc)), 5)

    def test_a_pickup_bar_keeps_its_place_after_the_extra_bars(self):
        bench = tune(*SONG)
        root = bench[0]
        first = root.find('part/measure')
        first.set('implicit', 'yes')
        for n in first.findall('note')[:3]:
            first.remove(n)
        sc, _, _ = transcript(align_lib.parse_score(root), ((None, None), [(-3, 50)]))
        self.assertEqual([m[:2] for m in shape(sc)[0][:3]], [('X1', 'yes'), ('1', 'yes'), ('2', None)])
        self.assertEqual(on_unique(sc), {-3: [50]})


    def test_a_low_note_keeps_its_octave_and_gets_a_bass_clef(self):
        sc, _, _ = transcript(tune(*SONG), ((None, None), [(-3, 33), (-2, 55)]))
        self.assertEqual(on_unique(sc), {-3: [33], -2: [55]})
        self.assertEqual(sc.findall('part')[-1].findtext('.//clef/sign'), 'F')

    def test_the_same_pitch_held_over_a_bar_line_by_two_takes(self):
        sc, _, _ = transcript(tune(*SONG), ((None, None), [(-6, 54, 3)]), ((None, None), [(-6, 54, 4)]))
        want = [(-24, 12, 54), (-24, 16, 54)]
        self.assertEqual(sorted((e['on'], e['dur'], e['pitch']) for e in margins.take_out(copy.deepcopy(sc))), want)
        with tempfile.TemporaryDirectory() as d:
            root = mxl_io.read_root(D.dedupe_score(copy.deepcopy(sc), d, 'a')[0])
        self.assertEqual(sorted((e['on'], e['dur'], e['pitch']) for e in margins.take_out(root)), want)

    def test_double_bars_and_the_tempo_mark(self):
        bench = tune(*SONG)
        bench[0].find('part/measure').insert(1, ET.fromstring('<direction><direction-type><metronome><beat-unit>quarter</beat-unit>'
                                                              '<per-minute>90</per-minute></metronome></direction-type><sound tempo="90"/></direction>'))
        sc, _, _ = transcript(align_lib.parse_score(bench[0]), ((None, None), [(-6, 50), (33, 49)]))
        for p in sc.findall('part'):
            styles = [m.findtext('barline/bar-style') for m in p.findall('measure')]
            self.assertEqual([(i, x) for i, x in enumerate(styles) if x], [(1, 'light-light'), (9, 'light-light'), (10, 'light-heavy')])
        self.assertEqual([i for i, m in enumerate(sc.find('part').findall('measure')) if m.find('.//metronome') is not None], [0])

    def test_quiet_and_merged_notes_are_not_margin_notes(self):
        sc, counts, _ = transcript(tune(*SONG), ((None, None), [(27, 55), (-.4, 50)]))      # 50 joins the first melody chord
        self.assertEqual((on_unique(sc), counts['inside']), ({27: [55]}, 1))
        _, _, ms, flat, fim, _ = tune(*SONG)
        cl = align_lib.make_clusters(sorted([(f['beat'] * BEAT + 50, f['beat'] * BEAT + 50.4, f['midi'], 70) for f in flat] + [(63.5, 63.7, 55, T.QUIET_VEL)]))
        A = T.analyse_take(cl, flat, 0, *align_lib.align(cl, flat, fim, 0), 0)
        staves, _ = T.assign_staves([(1, T.build_instances(A, flat, ms)[0])])
        self.assertEqual(margins.collect([A], staves, flat, ms), [])

    def test_each_note_goes_by_the_tempo_nearest_to_it(self):
        _, _, ms, flat, fim, _ = tune(*WALK, *WALK, [('C', 2), (None, 2)], [(None, 4)])
        at = lambda b: 50 + (b * .5 if b <= 24 else 12 + (b - 24) * .8)        # noqa: E731    the second half is slower
        cl = align_lib.make_clusters(sorted([(at(f['beat']), at(f['beat']) + .3, f['midi'], 70) for f in flat] + [(at(-3), at(-3) + .3, 50, 70), (at(52), at(52) + .3, 49, 70)]))
        A = T.analyse_take(cl, flat, 0, *align_lib.align(cl, flat, fim, 0), 0)
        staves, _ = T.assign_staves([(1, T.build_instances(A, flat, ms)[0])])
        self.assertEqual([(n['on'] / 4, n['pitch']) for n in margins.collect([A], staves, flat, ms)], [(-3, 50), (52, 49)])


class Readers(unittest.TestCase):
    def setUp(self):
        self.sc, _, self.plain = transcript(tune(*SONG), ((None, None), [(-6, 50), (25, 55), (27, 53), (33, 49)]), ((4, None), [(1.5, 49)]))

    def test_the_score_reads_as_if_the_extra_bars_were_not_there(self):
        a, b = align_lib.parse_score(copy.deepcopy(self.sc)), align_lib.parse_score(copy.deepcopy(self.plain))
        self.assertEqual([(m['start'], m['len'], m['number'], m['beats'], m['fifths']) for m in a[2]], [(m['start'], m['len'], m['number'], m['beats'], m['fifths']) for m in b[2]])
        self.assertEqual(a[3], b[3])
        self.assertEqual(D.read_takes(a[0], a[2]), D.read_takes(b[0], b[2]))             # and the Unique staff is no take

    def test_the_dedupe_copies_them_and_votes_as_before(self):
        with tempfile.TemporaryDirectory() as d:
            a, sa = D.dedupe_score(copy.deepcopy(self.sc), d, 'a')
            b, sb = D.dedupe_score(copy.deepcopy(self.plain), d, 'b')
            ra, rb = mxl_io.read_root(a), mxl_io.read_root(b)
        self.assertEqual((sa['common_chords'], sa['unique_notes'], sa['margin_notes'], sb['margin_notes']), (sb['common_chords'], sb['unique_notes'], 4, 0))
        self.assertEqual(names(ra), ['M', 'Common', 'Unique'])
        self.assertEqual(shape(ra)[0], shape(self.sc)[0])
        self.assertEqual(shape(ra)[2], shape(self.sc)[0])
        got = on_unique(ra)
        for b, p in {-6: 50, 27: 53, 33: 49, 1.5: 49}.items():
            self.assertIn(p, got[b])
        ms = align_lib.parse_score(ra)[2]
        ms2 = align_lib.parse_score(rb)[2]
        common = lambda r, m: [e for _, nm, ev in D.read_takes(r, m) if nm == 'Common' for e in ev]        # noqa: E731
        self.assertEqual(common(ra, ms), common(rb, ms2))

    def test_a_full_take_and_the_tally_are_the_same_with_and_without_them(self):
        got = []
        for sc in (self.sc, self.plain):
            with tempfile.TemporaryDirectory() as d:
                f = str(Path(d) / 'my-tune 261228.mxl')
                mxl_io.write_mxl(copy.deepcopy(sc), f)
                full, _ = F.full_score('my-tune', [f])
                got.append((mxl_io.score_text(full), F.tally([f], .5, .2, 1)))
        self.assertEqual(got[0], got[1])

    def test_an_extra_bar_deleted_by_hand_is_refused_not_read_wrong(self):
        for k in (0, -1):
            sc = copy.deepcopy(self.sc)
            for p in sc.findall('part'):
                p.remove(p.findall('measure')[k])
            with self.assertRaisesRegex(SystemExit, 'extra bars'):
                align_lib.parse_score(sc)

    def test_extend_notes_leaves_the_unique_staff_alone(self):
        before = mxl_io.score_text(self.sc.findall('part')[-1])
        extend_notes.process_score(self.sc)
        self.assertEqual(mxl_io.score_text(self.sc.findall('part')[-1]), before)

    @unittest.skipUnless(musescore.MSCORE.exists(), 'needs MuseScore 4')
    def test_a_trip_through_musescore_keeps_the_extra_bars_apart(self):
        with tempfile.TemporaryDirectory() as d:
            p = [str(Path(d) / n) for n in ('a.mxl', 'a.mscz', 'b.mxl')]
            mxl_io.write_mxl(copy.deepcopy(self.sc), p[0])
            musescore.mxls_to_mscz([(p[0], p[1])], d)
            musescore.msczs_to_mxl([(p[1], p[2])], d)
            back = mxl_io.read_root(p[2])
        self.assertEqual(on_unique(back), on_unique(self.sc))
        a, b = align_lib.parse_score(back), align_lib.parse_score(copy.deepcopy(self.plain))
        self.assertEqual([(m['start'], m['len'], m['number']) for m in a[2]], [(m['start'], m['len'], m['number']) for m in b[2]])
        self.assertEqual([ev for _, _, ev in D.read_takes(a[0], a[2])], [ev for _, _, ev in D.read_takes(b[0], b[2])])


if __name__ == '__main__':
    unittest.main()
