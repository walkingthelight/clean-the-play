"""full_to_mp3: the quartet slot assignment (highest capable free instrument, last line may drop an octave) and the instrument table."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from clean_the_play import full_to_mp3 as F

SAX = ['soprano', 'alto', 'tenor', 'baritone']


def line(lo, hi):
    return list(range(lo, hi + 1))


class TestAssign(unittest.TestCase):
    def test_everything_fits_gets_highest_slots(self):
        r = F.assign(SAX, [('benchmark', line(60, 80)), ('Common', line(60, 75)), ('Rare', line(60, 70))])
        self.assertEqual([x[1] for x in r], ['soprano', 'alto', 'tenor'])

    def test_benchmark_too_low_for_soprano_takes_alto_then_common_tenor_rare_baritone(self):
        r = F.assign(SAX, [('benchmark', line(53, 70)), ('Common', line(46, 70)), ('Rare', line(51, 68))])
        self.assertEqual([x[1] for x in r], ['alto', 'tenor', 'baritone'])
        self.assertEqual([x[2] for x in r], [0, 0, 0])

    def test_rare_takes_tenor_when_free(self):
        r = F.assign(SAX, [('benchmark', line(60, 80)), ('Common', line(50, 70)), ('Rare', line(48, 70))])
        self.assertEqual([x[1] for x in r], ['soprano', 'alto', 'tenor'])

    def test_last_line_drops_an_octave_to_fit_but_others_never_do(self):
        r = F.assign(SAX, [('benchmark', line(60, 80)), ('Common', line(60, 75)), ('Rare', line(60, 75)), ('x', line(60, 75))][:3])
        self.assertEqual(r[2][1:3], ('tenor', 0))           # fits tenor as is
        # a last line too high for the only free slot (baritone tops at 68) drops 12 and fits
        r = F.assign(['alto', 'baritone'], [('benchmark', line(55, 75)), ('Rare', line(52, 74))])
        self.assertEqual(r[1][1:], ('baritone', -12, 0))
        r = F.assign(['alto', 'baritone', 'tenor'], [('benchmark', line(55, 75)), ('Common', line(52, 74)), ('Rare', line(52, 74))])
        self.assertEqual(r[1][2], 0)                          # not the last line: no drop, takes what fits (tenor? 76 ok)

    def test_nothing_fits_takes_fewest_notes_outside_and_reports_them(self):
        r = F.assign(['flute', 'oboe'], [('benchmark', line(40, 45)), ('Rare', line(40, 45))])
        self.assertTrue(all(x[3] > 0 for x in r))

    def test_duplicate_slots_are_two_slots(self):
        r = F.assign(['euphonium', 'euphonium', 'bass-trombone'], [('benchmark', line(50, 65)), ('Common', line(50, 65)), ('Rare', line(50, 65))])
        self.assertEqual([x[1] for x in r], ['euphonium', 'euphonium', 'bass-trombone'])


class TestChain(unittest.TestCase):
    def test_sax_uses_satb_when_it_fits_and_the_euphonium_version_when_only_that_fits(self):
        fits = [('benchmark', line(60, 80)), ('Common', line(50, 70)), ('Rare', line(40, 66))]
        self.assertEqual(F.pick_quartet('sax', fits), 'satb-sax')
        # a Rare line that tops out at 70: too high for the baritone sax, fine for the euphonium of the fallback quartet
        high_rare = [('benchmark', line(60, 80)), ('Common', line(52, 72)), ('Rare', line(40, 70))]
        self.assertEqual(F.pick_quartet('sax', high_rare), 'ssaa-sax-brass')
        self.assertEqual(F.pick_quartet('satb-sax', high_rare), 'satb-sax')   # a plain name is left alone
        self.assertEqual(F.pick_quartet('strings', high_rare), 'satb-strings')
        self.assertEqual(F.pick_quartet('winds', high_rare), 'ssaa-woodwind')
        self.assertEqual(F.pick_quartet('brass', high_rare), 'ttbb-brass')

    def test_nothing_fits_takes_the_quartet_with_fewest_notes_out(self):
        lines = [('benchmark', line(90, 100)), ('Common', line(90, 100)), ('Rare', line(90, 100))]
        out = {q: sum(r[3] for r in F.assign(F.QUARTETS[q], lines)) for q in ('satb-sax', 'ssaa-sax-brass')}
        self.assertEqual(F.pick_quartet('sax', lines), min(out, key=lambda q: (out[q], q != 'satb-sax')))


class TestBrass(unittest.TestCase):
    def test_trumpet_only_takes_lines_the_euphonium_cannot_reach(self):
        low = [('benchmark', line(56, 65)), ('Common', line(56, 65)), ('Rare', line(56, 65))]
        self.assertEqual([x[1] for x in F.assign(F.QUARTETS['ttbb-brass'], low)], ['euphonium', 'euphonium', 'trumpet'])
        high = [('benchmark', line(60, 80)), ('Common', line(54, 80)), ('Rare', line(30, 40))]
        r = F.assign(F.QUARTETS['ttbb-brass'], high)
        self.assertEqual([x[1] for x in r[:2]], ['trumpet', 'trumpet'])
        self.assertEqual([x[3] for x in r[:2]], [0, 0])


class TestTables(unittest.TestCase):
    def test_every_quartet_slot_is_a_known_instrument_with_a_muse_id(self):
        for q, slots in F.QUARTETS.items():
            for s in slots:
                self.assertIn(s, F.INSTRUMENTS, q)
                e = F.muse_entry(s)['resourceMeta']
                self.assertEqual(e['type'], 'muse_sampler_sound_pack')
                self.assertTrue(e['id'].isdigit())

    def test_ranges_are_low_to_high_and_sax_ids_match_the_users_scores(self):
        for k, v in F.INSTRUMENTS.items():
            self.assertLess(v[1][0], v[1][1], k)
        self.assertEqual([F.INSTRUMENTS[k][6] for k in SAX], ['129', '130', '131', '132'])


if __name__ == '__main__':
    unittest.main()
