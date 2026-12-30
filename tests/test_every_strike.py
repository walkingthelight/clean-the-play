"""Every strike is kept: repeats inside a merged note (dedupe_takes.onset_clusters) and what is played under the melody's last
held note (transcribe.build_instances). Invented tunes only."""
import random
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

import mido

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from clean_the_play import align_lib, transcribe as T
from clean_the_play import dedupe_takes as D
from clean_the_play import full_takes as F
from clean_the_play import mxl_io

STARTS, LENS = [0, 16], [16, 16]


def take(label, *notes):
    """notes: (onset, pitch[, length]) in sixteenths"""
    return (label, label, [dict(on=n[0], pitch=n[1], dur=n[2] if len(n) > 2 else 1) for n in notes])


def folded(takes, tol=1):
    return D.fold_notes(takes, tol, [(0, 72)])


class RepeatedStrikes(unittest.TestCase):
    def test_fast_repeats_every_take_plays_all_stay(self):
        takes = [take(k, *((on, 60) for on in range(8))) for k in 'abc']
        self.assertEqual(sorted(on for on, _ in folded(takes)), list(range(8)))
        self.assertEqual(sorted(on for on, _ in F.cluster_notes(takes, 1)), list(range(8)))
        common, rare, unique, _ = F.tiered_vote(takes, STARTS, LENS, {}, .5, .2, 1, [(0, 72)])
        self.assertEqual(([c['on'] for c in common], rare, unique), (list(range(8)), [], []))

    def test_one_long_note_the_takes_start_a_sixteenth_apart_is_still_one_note(self):
        takes = [take('a', (4, 60, 8)), take('b', (5, 60, 7)), take('c', (4, 60, 8))]
        self.assertEqual({k[0]: len(v) for k, v in folded(takes).items()}, {4: 3})

    def test_a_second_strike_only_one_take_plays_is_unique_not_lost(self):
        takes = [take(k, (4, 60)) for k in 'abcdefg'] + [take('x', (4, 60), (5, 60))]
        common, rare, unique, _ = F.tiered_vote(takes, STARTS, LENS, {}, .5, .2, 1, [(0, 72)])
        self.assertEqual(([c['on'] for c in common], rare, [u['on'] for u in unique]), ([4], [], [5]))

    def test_two_strikes_an_eighth_apart_around_the_others_onset_both_stay(self):
        takes = [take('a', (4, 60), (6, 60)), take('b', (5, 60)), take('c', (5, 60))]
        self.assertEqual(sum(len(v) for v in folded(takes).values()), 4)

    def test_no_strike_is_lost_or_counted_twice_whatever_is_played(self):
        rng = random.Random(4)
        for _ in range(200):
            takes = [take(str(k), *sorted({(rng.randrange(24), rng.choice((60, 64, 72))) for _ in range(12)})) for k in range(4)]
            for tol in (0, 1, 2):
                for notes in (folded(takes, tol), F.cluster_notes(takes, tol)):
                    got = sorted((ti, e['on'], e['pitch']) for v in notes.values() for ti, e in v)
                    self.assertEqual(got, sorted((ti, e['on'], e['pitch']) for ti, (_, _, ev) in enumerate(takes) for e in ev))
                for (on, _), v in F.cluster_notes(takes, tol).items():
                    self.assertEqual(len({ti for ti, _ in v}), len(v))
                    self.assertTrue(all(abs(e['on'] - on) <= tol for _, e in v))

    def test_a_unison_in_two_voices_is_one_vote(self):
        takes = [take('a', (4, 60, 2), (4, 60, 6)), take('b', (8, 60))]        # a hand-corrected score can hold the same note twice
        for tol in (0, 1):
            self.assertEqual({k[0]: [ti for ti, _ in v] for k, v in folded(takes, tol).items()}, {4: [0], 8: [1]})


def tune(*bars):
    """A 4/4 benchmark. bars: lists of (step, quarters[, 'start' | 'stop' tie]); step None is a rest."""
    x = '<score-partwise version="4.0"><part-list><score-part id="P1"><part-name>M</part-name></score-part></part-list><part id="P1">'
    for k, bar in enumerate(bars, 1):
        x += f'<measure number="{k}">'
        if k == 1:
            x += ('<attributes><divisions>2</divisions><key><fifths>0</fifths></key><time><beats>4</beats><beat-type>4</beat-type></time>'
                  '<clef><sign>G</sign><line>2</line></clef></attributes>')
        for step, q, *tie in bar:
            head = f'<pitch><step>{step}</step><octave>5</octave></pitch>' if step else '<rest/>'
            x += f'<note>{head}<duration>{int(q * 2)}</duration>' + ''.join(f'<tie type="{t}"/>' for t in tie) + '</note>'
        x += '</measure>'
    return align_lib.parse_score(ET.fromstring(x + '</part></score-partwise>'))


WALK = [[(s, 1) for s in bar] for bar in ('CDEF', 'GFED', 'EGFD', 'CEDG', 'FEDE', 'GECD')]       # six bars, so the stretch is long enough
PITCH = dict(C=72, D=74, E=76, F=77, G=79)
BEAT = 0.5              # seconds


def played(bench, *extra):
    """The Take 1 staff as [(beat from the start, pitches)]: the melody in time, plus extra (beat, pitch[, beats held]) notes."""
    _, _, ms, flat, fim, info = bench
    notes = [(f['beat'], min(f['dur'], 1), f['midi']) for f in flat] + [(b, *(d or [.4]), p) for b, p, *d in extra]
    ev = sorted([(round(b * 480), 1, p) for b, d, p in notes] + [(round((b + d * .9) * 480), 0, p) for b, d, p in notes])
    m = mido.MidiFile(type=0, ticks_per_beat=480)
    tr = mido.MidiTrack()
    m.tracks.append(tr)
    now = 0
    for t, on, p in ev:
        tr.append(mido.Message('note_on', note=p, velocity=70 if on else 0, time=t - now))
        now = t
    with tempfile.TemporaryDirectory() as d:
        f = str(Path(d) / 'p.mid')
        m.save(f)
        _, As, _ = T.analyse_file(f, flat, fim)
    staves, _ = T.assign_staves([(i, T.build_instances(A, flat, ms)[0]) for i, A in enumerate(As, 1)])
    sc = T.build_stack_score(ms, staves, 't', info)
    self_check = [sum(int(n.findtext('duration')) for n in me.findall('note') if n.find('chord') is None) for me in sc.findall('part')[1].findall('measure')]
    assert len(set(self_check)) == 1, self_check                    # every bar is full
    out = {}
    for e in D.read_takes(sc, ms)[0][2]:
        out.setdefault(e['on'] / 4, []).append(e['pitch'])
    return out, sc, ms


class UnderTheLastNote(unittest.TestCase):
    def test_notes_under_the_held_last_note_are_kept_in_place(self):
        out, _, _ = played(tune(*WALK, [('C', 4)]), (25, 55), (26, 52), (27, 48))
        self.assertEqual({b: p for b, p in out.items() if b >= 24}, {24: [72], 25: [55], 26: [52], 27: [48]})

    def test_notes_that_happen_to_repeat_the_melody_are_still_accompaniment(self):
        # G E C is also how bar 6 starts, so the aligner jumps back there; three notes are too few to be a restart
        out, _, _ = played(tune(*WALK, [('C', 4)]), (25, 67), (26, 64), (27, 60))
        self.assertEqual({b: p for b, p in out.items() if b >= 24}, {24: [72], 25: [67], 26: [64], 27: [60]})

    def test_the_root_under_a_final_tonic_is_not_taken_for_the_melody(self):
        out, _, _ = played(tune(*WALK, [('C', 4)]), (26, 48), (27, 60))
        self.assertEqual({b: p for b, p in out.items() if b >= 23}, {23: [74], 24: [72], 26: [48], 27: [60]})
        # and the other way round: the same name struck too early for the last note
        out, _, _ = played(tune(*WALK[:-1], [('G', 1), ('E', 1), ('D', 2)], [('C', 4)]), (23, 48))
        self.assertEqual({b: p for b, p in out.items() if b >= 22}, {22: [74], 23: [48], 24: [72]})

    def test_a_real_restart_is_not_put_under_the_last_note(self):
        bench = tune(*WALK, [('C', 4)])
        _, _, ms, flat, fim, _ = bench
        notes = [(f['beat'], f['midi']) for f in flat] + [(26 + f['beat'], f['midi']) for f in flat]
        cl = align_lib.make_clusters(sorted((b * BEAT, b * BEAT + .4, p, 70) for b, p in notes))
        cost, path = align_lib.align(cl, flat, fim, 0)
        inst, _ = T.build_instances(T.analyse_take(cl, flat, 0, cost, path, 0), flat, ms)
        self.assertEqual([[(e['start'], e['pitches']) for e in x['events']] for x in inst if x['mi'] == 6], [[(0, [72])]] * 2)

    def test_a_last_note_tied_into_more_bars_is_followed_to_its_end(self):
        out, _, _ = played(tune(*WALK, [('C', 4, 'start')], [('C', 4, 'stop')]), (26, 55), (29, 52), (31, 48))
        self.assertEqual({b: p for b, p in out.items() if b >= 24}, {24: [72], 26: [55], 29: [52], 31: [48]})

    def test_notes_after_the_last_note_ends_are_left_out(self):
        out, sc, ms = played(tune(*WALK, [('C', 2), (None, 2)], [(None, 4)]), (25, 55), (26, 52), (27.5, 50), (29, 48), (33, 47))
        self.assertEqual({b: p for b, p in out.items() if b >= 24}, {24: [72], 25: [55]})
        self.assertEqual({len(p.findall('measure')) for p in sc.findall('part')}, {len(ms)})

    def test_a_note_that_would_round_onto_the_end_is_left_out(self):
        out, _, _ = played(tune(*WALK, [('C', 4)]), (27.9, 48))
        self.assertEqual(max(out), 24)

    def test_a_take_that_stops_before_the_last_note_gains_nothing(self):
        bench = tune(*WALK, *WALK, [('C', 4)])
        _, _, ms, flat, fim, _ = bench
        notes = [(f['beat'], f['midi']) for f in flat[:24]] + [(24.6, 49), (26.3, 51)]
        cl = align_lib.make_clusters(sorted((b * BEAT, b * BEAT + .4, p, 70) for b, p in notes))
        cost, path = align_lib.align(cl, flat, fim, 0)
        inst, _ = T.build_instances(T.analyse_take(cl, flat, 0, cost, path, 0), flat, ms)
        self.assertEqual({p for x in inst for e in x['events'] for p in e['pitches']} & {49, 51}, set())
        self.assertEqual(max(x['mi'] for x in inst), 5)

    def test_bars_added_after_the_last_note_do_not_make_a_short_stretch_long_enough(self):
        bench = tune(*WALK[:4], [('C', 4, 'start')], [('C', 4, 'stop')])
        _, _, ms, flat, fim, _ = bench
        cl = align_lib.make_clusters(sorted([(f['beat'] * BEAT, f['beat'] * BEAT + .4, f['midi'], 70) for f in flat] + [(21 * BEAT, 21 * BEAT + .2, 48, 70)]))
        cost, path = align_lib.align(cl, flat, fim, 0)
        inst, _ = T.build_instances(T.analyse_take(cl, flat, 0, cost, path, 0), flat, ms)
        self.assertEqual(len(inst), 6)
        self.assertEqual(T.assign_staves([(1, inst)])[0], [])

    def test_a_pause_before_the_last_note_does_not_stretch_what_is_under_it(self):
        bench = tune(*WALK, [('C', 4)])
        _, _, ms, flat, fim, _ = bench
        at = lambda b: b * BEAT + (3 if b >= 24 else 0)                 # three seconds of silence before the last note
        cl = align_lib.make_clusters(sorted((at(b), at(b) + .4, p, 70) for b, p in [(f['beat'], f['midi']) for f in flat] + [(26, 52)]))
        cost, path = align_lib.align(cl, flat, fim, 0)
        inst, _ = T.build_instances(T.analyse_take(cl, flat, 0, cost, path, 0), flat, ms)
        self.assertEqual([(e['start'], e['pitches']) for e in inst[-1]['events']], [(0, [72]), (2, [52])])


    def test_a_pause_does_not_shorten_what_is_under_the_last_note_either(self):
        bench = tune(*WALK, [('C', 4)])
        _, _, ms, flat, fim, _ = bench
        at = lambda b: b * BEAT + (3 if b >= 24 else 0)                 # noqa: E731
        cl = align_lib.make_clusters(sorted([(at(f['beat']), at(f['beat']) + .4, f['midi'], 70) for f in flat] + [(at(25), at(27), 52, 70)]))
        A = T.analyse_take(cl, flat, 0, *align_lib.align(cl, flat, fim, 0), 0)
        self.assertEqual([(e['start'], e['pitches'], e['dur']) for e in T.build_instances(A, flat, ms)[0][-1]['events']][-1], (1, [52], 2))

    def test_the_bass_of_a_rolled_chord_that_happens_to_match_the_melody_stays(self):
        out, _, _ = played(tune(*WALK, [('C', 4)]), (25, 67), (26, 64), (27, 60), (24.7, 43), (25.7, 40), (26.7, 36))
        self.assertEqual({p for b, ps in out.items() if b >= 24 for p in ps}, {72, 67, 64, 60, 43, 40, 36})

    def test_a_last_bar_longer_than_its_meter(self):
        out, _, _ = played(tune(*WALK, [('C', 6)]), (27.8, 48))
        self.assertIn([48], [out[b] for b in out if b >= 24])

    def test_nothing_is_pushed_past_the_end_of_the_melody_to_find_it_a_place(self):
        extra = [(b, p) for b, p in ((24.5, 49), (25, 56), (25.5, 51), (25.72, 58))]
        out, _, _ = played(tune(*WALK, [('C', 2), (None, 2)]), *extra)
        self.assertLess(max(out), 26)
        self.assertEqual(sorted(p for b, ps in out.items() if b >= 24 for p in ps), [49, 51, 56, 58, 72])


class TheFirstNote(unittest.TestCase):
    def test_a_long_first_note_struck_again_with_each_chord_keeps_its_first_strike(self):
        _, _, ms, flat, fim, _ = tune([('E', 4)], *WALK, [('C', 4)])
        for late in (0, .3, .4):                                        # the bar is up to 0.8 beat longer than the others
            at = lambda b: b * BEAT * (1 + late / 2) if b <= 4 else b * BEAT + late        # noqa: E731
            notes = [(at(f['beat']), f['midi']) for f in flat] + [(at(k), 48 + k) for k in range(4)] + [(at(k), 76) for k in (1, 2, 3)]
            cl = align_lib.make_clusters(sorted((t + 9, t + 9.3, p, 70) for t, p in notes))
            A = T.analyse_take(cl, flat, 0, *align_lib.align(cl, flat, fim, 0), 0)
            self.assertEqual([(e['start'], e['pitches']) for e in T.build_instances(A, flat, ms)[0][0]['events']], [(k, [48 + k, 76]) for k in range(4)], late)

    def take(self, extra, skip=0):
        _, _, ms, flat, fim, _ = tune(*WALK, *WALK)
        cl = align_lib.make_clusters(sorted((b * BEAT + 9, b * BEAT + 9.4, p, 70) for b, p in [(f['beat'], f['midi']) for f in flat[skip:]] + extra))
        cost, path = align_lib.align(cl, flat, fim, 0)
        A = T.analyse_take(cl, flat, 0, cost, path, 0)
        return A, T.build_instances(A, flat, ms)[0]

    def test_notes_played_before_the_melody_are_not_taken_for_its_first_note(self):
        for extra in ([(-6, 50), (-1, 54)], [(-3, 49)], [(-4, 60), (-2, 55)]):             # the last starts on the melody's own note name
            _, inst = self.take(extra)
            self.assertEqual([(e['start'], e['pitches']) for e in inst[0]['events']], [(0, [72]), (1, [74]), (2, [76]), (3, [77])], extra)

    def test_a_wrong_first_note_in_time_is_still_the_first_note(self):
        A, inst = self.take([(0, 73)], skip=1)
        self.assertEqual(inst[0]['events'][0]['pitches'], [73])

    def test_a_first_note_that_was_not_played_is_left_missing(self):
        A, inst = self.take([(-5, 49)], skip=1)
        self.assertEqual([(e['start'], e['pitches']) for e in inst[0]['events']], [(1, [74]), (2, [76]), (3, [77])])


class FullTakesEndWithTheMelody(unittest.TestCase):
    def gather(self, bench_bars, *extra):
        _, sc, _ = played(tune(*bench_bars), *extra)
        with tempfile.TemporaryDirectory() as d:
            f = str(Path(d) / 'my-tune 261228.mxl')
            mxl_io.write_mxl(sc, f)
            (_, _, _, flat, _), takes = F.gather([f])
        return {e['on'] / 4: e['dur'] / 4 for _, _, ev in takes for e in ev if e['on'] >= 96}, flat

    def test_a_note_held_past_the_end_is_cut_there(self):
        bars = (*WALK, [('C', 2), (None, 2)])
        out, sc, _ = played(tune(*bars), (25, 55, 4))
        self.assertEqual(max(e['on'] + e['dur'] for e in D.read_takes(sc, align_lib.parse_score(sc)[2])[0][2]), 112)       # the transcript keeps its length
        self.assertEqual(self.gather(bars, (25, 55, 4))[0], {24: 1, 25: 1})

    def test_a_note_that_starts_after_the_end_is_not_in_the_full_take(self):
        self.assertEqual(self.gather((*WALK, [('C', 2), (None, 2)]), (25, 55), (26, 52), (27, 50))[0].keys(), {24, 25})

    def test_notes_outside_the_melody_never_reach_a_full_take_whatever_the_transcript_holds(self):
        flat = tune([(None, 1), ('C', 3)], [('D', 2), (None, 2)])[3]
        ev = [dict(on=on, dur=d, pitch=60) for on, d in ((0, 2), (4, 4), (20, 9), (24, 4), (30, 1))]
        self.assertEqual([(e['on'], e['dur']) for e in F.within_melody(ev, flat)], [(4, 4), (20, 4)])

    def test_a_last_note_in_a_triplet_of_sixteenths_is_in_the_full_take(self):
        flat = [dict(slot=0, beat=0, dur=1), dict(slot=109, beat=27 + 1 / 6, dur=1 / 6)]
        self.assertEqual([e['on'] for e in F.within_melody([dict(on=109, dur=1, pitch=60), dict(on=110, dur=1, pitch=60)], flat)], [109])


if __name__ == '__main__':
    unittest.main()
