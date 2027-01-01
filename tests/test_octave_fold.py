"""Octave folding in the dedupe vote: one vote per pitch class, written nearest the benchmark; a take's own extra octaves stay separate."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from clean_the_play import dedupe_takes as D

STARTS, LENS = [0], [16]
BENCH = [(0, 60), (8, 64)]          # C4 at 0, E4 at 8


def take(label, *notes):
    """notes: (onset, midi) or (onset, midi, dur)."""
    return (label, label, [dict(on=n[0], dur=n[2] if len(n) > 2 else 4, pitch=n[1]) for n in notes])


class Placement(unittest.TestCase):
    def test_home_is_at_or_just_below_the_reference(self):
        self.assertEqual(D.home_pitch(4, 64), 64)        # the benchmark's own pitch class lands on it
        self.assertEqual(D.home_pitch(0, 64), 60)
        self.assertEqual(D.home_pitch(11, 60), 59)
        self.assertEqual(D.home_pitch(5, 60), 53)        # F4 is nearer (5 away) but above the melody: F3 (7 below) is used
        self.assertEqual(D.home_pitch(7, 60), 55)

    def test_benchmark_pitch_is_the_note_at_or_before_the_onset(self):
        self.assertEqual([D.bench_pitch_at(BENCH, t) for t in (0, 7, 8, 15)], [60, 60, 64, 64])
        self.assertEqual(D.bench_pitch_at([(4, 67)], 0), 67)         # before the first note: the first note


class Folding(unittest.TestCase):
    def test_octaves_are_one_note_written_at_the_benchmark_octave(self):
        takes = [take('a', (0, 48)), take('b', (0, 60)), take('c', (0, 72))]
        notes = D.fold_notes(takes, 0, BENCH)
        self.assertEqual(list(notes), [(0, 60)])
        self.assertEqual([ti for ti, _ in notes[(0, 60)]], [0, 1, 2])

    def test_a_take_playing_two_octaves_makes_a_separate_doubling_note(self):
        takes = [take('a', (0, 60), (0, 48)), take('b', (0, 60))]
        notes = D.fold_notes(takes, 0, BENCH)
        self.assertEqual(sorted(notes), [(0, 48), (0, 60)])
        self.assertEqual([ti for ti, _ in notes[(0, 60)]], [0, 1])       # both take part in the main note
        self.assertEqual([ti for ti, _ in notes[(0, 48)]], [0])          # only a plays the doubling

    def test_doubling_sits_the_same_octaves_from_the_main_note_whatever_the_register(self):
        # a plays C4 + C3; b plays the same shape an octave lower (C3 + C2): b's main note is C3, doubled one octave below it
        takes = [take('a', (0, 60), (0, 48)), take('b', (0, 48), (0, 36))]
        notes = D.fold_notes(takes, 0, BENCH)
        self.assertEqual(sorted(notes), [(0, 48), (0, 60)])
        self.assertEqual([ti for ti, _ in notes[(0, 48)]], [0, 1])

    def test_doubling_above_and_three_octaves(self):
        notes = D.fold_notes([take('a', (0, 48), (0, 60), (0, 72))], 0, BENCH)
        self.assertEqual(sorted(notes), [(0, 48), (0, 60), (0, 72)])

    def test_different_pitch_classes_never_merge(self):
        notes = D.fold_notes([take('a', (0, 60), (0, 64))], 0, BENCH)
        self.assertEqual(sorted(notes), [(0, 52), (0, 60)])        # E sits below the C4 melody

    def test_onset_tolerance_merges_and_a_take_votes_once(self):
        takes = [take('a', (0, 60)), take('b', (1, 60)), take('c', (0, 60), (1, 48))]
        notes = D.fold_notes(takes, 1, BENCH)
        self.assertEqual([ti for ti, _ in notes[(0, 60)]], [0, 1, 2])
        self.assertEqual(sorted(k for k in notes if k != (0, 60)), [(1, 60)])     # c struck it again later: a second note


class Voting(unittest.TestCase):
    def vote(self, takes):
        return D.vote(takes, STARTS, LENS, {}, BENCH)

    def test_takes_an_octave_apart_agree(self):
        # three takes an octave low, one an octave up: one Common C, no Rare/Unique copy of it
        common, unique, _ = self.vote([take('a', (0, 48)), take('b', (0, 48)), take('c', (0, 48)), take('d', (0, 60))])
        self.assertEqual([(c['on'], c['pitches']) for c in common], [(0, [60])])
        self.assertEqual(unique, [])

    def test_exact_pitches_without_the_benchmark_are_unchanged(self):
        common, unique, _ = D.vote([take('a', (0, 48)), take('b', (0, 48)), take('c', (0, 60))], STARTS, LENS, {})
        self.assertEqual([c['pitches'] for c in common], [[48]])
        self.assertEqual([u['pitch'] for u in unique], [60])

    def test_a_doubling_one_take_plays_is_its_own_note_not_a_vote_for_the_main(self):
        takes = [take('a', (0, 60), (0, 48)), take('b', (0, 60)), take('c', (0, 60))]
        common, unique, _ = self.vote(takes)
        self.assertEqual([c['pitches'] for c in common], [[60]])
        self.assertEqual([(u['pitch'], u['takes'], u['opt']) for u in unique], [(48, {'a'}, True)])     # 1 of 3, one vote short

    def test_a_doubling_most_takes_play_is_common(self):
        takes = [take('a', (0, 60), (0, 48)), take('b', (0, 48), (0, 36)), take('c', (0, 60))]
        common, unique, _ = self.vote(takes)
        self.assertEqual([c['pitches'] for c in common], [[48, 60]])
        self.assertEqual(unique, [])


if __name__ == '__main__':
    unittest.main()
