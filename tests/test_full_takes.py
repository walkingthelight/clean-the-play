"""full_takes: onset clustering, Common / Rare / Unique tiers, the benchmark rule, file discovery and an end-to-end build."""
import os
import shutil
import re
import sys
import tempfile
import unittest
from unittest import mock
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

import mido

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from clean_the_play import full_takes as F, piano
from clean_the_play import musescore

needs_musescore = unittest.skipUnless(musescore.MSCORE.exists(), 'needs MuseScore 4')

BARS = ([0, 16], [16, 16])          # two 4/4 bars in sixteenths


def take(label, *notes):
    """notes: (onset, pitch) or (onset, pitch, dur). One take; every bar it has a note in counts as played."""
    return (label, label, [dict(on=n[0], dur=n[2] if len(n) > 2 else 4, pitch=n[1]) for n in notes])


def vote(takes, bench=None, common=0.5, rare=0.2, tol=1):
    return F.tiered_vote(takes, BARS[0], BARS[1], bench or {}, common, rare, tol)


class BackupSound(unittest.TestCase):
    """The program a score plays on a computer without Muse Sounds."""

    def made(self, melody_id):
        def part(pid, name, iid, program):
            return (f'<Part id="{pid}"><trackName>{name}</trackName><Instrument id="{iid}"><Channel><program value="{program}"/>'
                    f'</Channel></Instrument></Part>')
        mscx = '<museScore><Score>' + part('1', 'Lead', melody_id, 0) + part('2', 'Piano', 'piano', 0) + '</Score></museScore>'
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'x.mscz')
            with zipfile.ZipFile(path, 'w') as z:
                z.writestr('x.mscx', mscx)
                z.writestr('audiosettings.json', '{}')
            with mock.patch.object(F.mxl_io, 'write_mxl'), mock.patch.object(F.musescore, 'mxls_to_mscz',
                    side_effect=lambda jobs, t: [shutil.copy(path, jobs[0][1])]):
                out = F.write_scores({'x': None}, os.path.join(tmp, 'out'))['x']
            with zipfile.ZipFile(out) as z:
                return re.findall(r'<program value="(\d+)"', z.read('x.mscx').decode())

    def test_each_sax_keeps_its_own_sound_and_the_piano_is_untouched(self):
        for sax, program in (('soprano', '64'), ('alto', '65'), ('tenor', '66'), ('baritone', '67')):
            self.assertEqual(self.made(f'{sax}-saxophone'), [program, '0'])

    def test_a_melody_that_is_not_a_sax_is_left_alone(self):
        self.assertEqual(self.made('violin'), ['0', '0'])


class RepeatedStrikes(unittest.TestCase):
    def vote(self, first, again, others, tol=1):
        """Five takes: the first strikes `first` then `again`; the other four strike `others`. Notes are (on, pitch, dur)."""
        def t(name, notes):
            return name, name, [dict(on=o, pitch=p, dur=d) for o, p, d in notes]
        takes = [t('a', first + again)] + [t(n, others) for n in 'bcde']
        return F.tiered_vote(takes, [0], [16], {}, 0.5, 0.2, tol)[:2]

    def piano_lengths(self, common, rare):
        treble, bass = piano.split_notes(common, rare)
        return sorted((n['on'], n['pitch'], n['dur']) for n in treble + bass)

    def test_only_the_struck_again_pitch_of_a_chord_is_shortened(self):
        chord = [(0, 60, 8), (0, 64, 8), (0, 67, 8)]
        common, rare = self.vote([(0, 60, 1), (0, 64, 8), (0, 67, 8)], [(1, 60, 7)], chord)
        self.assertEqual([(c['on'], c['dur'], c['pitches']) for c in common], [(0, 8, [60, 64, 67])])   # the Common staff keeps the chord
        self.assertEqual([(n['on'], n['dur'], n['pitch']) for n in rare], [(1, 7, 60)])
        self.assertEqual(self.piano_lengths(common, rare), [(0, 48, 1), (0, 64, 8), (0, 67, 8), (1, 48, 7), (1, 60, 7)])

    def test_a_strike_less_than_a_sixteenth_later_still_ends_the_first(self):
        common, rare = self.vote([(0, 60, 0.5)], [(0.5, 60, 4)], [(0, 60, 1)])
        self.assertEqual(self.piano_lengths(common, rare)[:2], [(0, 48, 0.5), (0, 60, 0.5)])

    def test_a_second_strike_in_another_octave_keeps_its_own_onset(self):
        takes = [take('a', (0, 72), (1, 60)), take('b', (0, 72), (1, 60))]
        notes = F.dt.fold_notes(takes, 1, [(0, 72)])
        self.assertEqual(sorted(notes), [(0, 72), (1, 72)])          # two strikes, not an octave pair on the first onset

    def test_two_octaves_struck_together_stay_together(self):
        takes = [take('a', (0, 60), (0, 72)), take('b', (0, 60), (0, 72))]
        self.assertEqual(sorted(F.dt.fold_notes(takes, 1, [(0, 72)])), [(0, 60), (0, 72)])

    def test_a_strike_farther_than_the_tolerance_changes_nothing(self):
        common, rare = self.vote([(0, 60, 1)], [(3, 60, 4)], [(0, 60, 8)], tol=2)
        self.assertNotIn('short', common[0])


class Clustering(unittest.TestCase):
    def test_near_onsets_are_one_note_and_each_take_votes_once(self):
        takes = [take('a', (0, 60)), take('b', (1, 60)), take('c', (0, 60), (1, 60))]
        notes = F.cluster_notes(takes, 1)
        self.assertEqual(sorted(notes), [(0, 60), (1, 60)])
        self.assertEqual([ti for ti, _ in notes[(0, 60)]], [0, 1, 2])     # c votes once here, with its nearest strike
        self.assertEqual([ti for ti, _ in notes[(1, 60)]], [2])           # its second strike is a note of its own
        self.assertEqual(notes[(0, 60)][2][1]['on'], 0)

    def test_tolerance_zero_keeps_exact_onsets(self):
        takes = [take('a', (0, 60)), take('b', (1, 60))]
        self.assertEqual(sorted(F.cluster_notes(takes, 0)), [(0, 60), (1, 60)])

    def test_a_chain_of_onsets_is_cut_at_the_tolerance_and_pitches_stay_apart(self):
        takes = [take('a', (0, 60)), take('b', (1, 60)), take('c', (2, 60)), take('d', (3, 60)), take('e', (1, 61))]
        notes = F.cluster_notes(takes, 1)
        self.assertEqual(sorted(k for k in notes if k[1] == 60), [(1, 60), (3, 60)])    # 0,1,2 around 1; 3 is too far from 1
        self.assertEqual(len(notes[(1, 60)]), 3)
        self.assertEqual(len(notes[(1, 61)]), 1)

    def test_densest_onset_is_the_centre_and_ties_go_to_the_earlier(self):
        takes = [take('a', (4, 60)), take('b', (5, 60)), take('c', (5, 60)), take('d', (6, 60))]
        self.assertEqual(list(F.cluster_notes(takes, 1)), [(5, 60)])
        self.assertEqual(list(F.cluster_notes([take('a', (4, 60)), take('b', (5, 60))], 1)), [(4, 60)])


class Tiers(unittest.TestCase):
    def ten_takes(self, with_note):
        """Ten takes that all play a filler note in bar 1 (so each played it); `with_note` of them also play C4 at 0 for 8."""
        return [take(f"t{i}", (8, 72), *(((0, 60, 8),) if i < with_note else ())) for i in range(10)]

    def tiers(self, with_note, **kw):
        common, rare, unique, _ = vote(self.ten_takes(with_note), **kw)
        has = lambda notes, p: any(p in (n['pitches'] if 'pitches' in n else [n['pitch']]) for n in notes)
        return has(common, 60), has(rare, 60), has(unique, 60)

    def test_boundaries(self):
        self.assertEqual(self.tiers(5), (True, False, False))     # 50% is Common
        self.assertEqual(self.tiers(4), (False, True, False))     # 40% is Rare
        self.assertEqual(self.tiers(2), (False, True, False))     # 20% is Rare
        self.assertEqual(self.tiers(1), (False, False, True))     # 10% is Unique

    def test_thresholds_are_options(self):
        self.assertEqual(self.tiers(2, rare=0.3), (False, False, True))
        self.assertEqual(self.tiers(4, common=0.4), (True, False, False))

    def test_share_is_of_takes_that_played_the_bar(self):
        # 10 takes in all, only 4 play bar 2; 2 of those 4 have the note -> 50% -> Common, not 20% of ten
        takes = [take(f"t{i}", (8, 72), *(((16, 60),) if i < 2 else ()), *(((20, 62),) if 2 <= i < 4 else ())) for i in range(10)]
        common, rare, unique, _ = vote(takes)
        self.assertTrue(any(60 in c['pitches'] for c in common))

    def test_common_length_is_the_median_and_stops_at_the_next_onset(self):
        takes = [take('a', (0, 60, 4)), take('b', (0, 60, 8)), take('c', (0, 60, 12)), take('d', (6, 62, 4)), take('e', (6, 62, 4)),
                 take('f', (6, 62, 4))]
        common, _, _, _ = vote(takes)
        self.assertEqual([(c['on'], c['dur']) for c in common], [(0, 6), (6, 4)])     # median 8, clipped to the next onset

    def test_rare_note_has_one_median_length_unique_notes_keep_their_own(self):
        # of 20 takes: C4 is on 4 (20%, Rare); F4 is on 2 at the same onset, 10%, with two lengths (Unique, written once per length)
        extra = {0: [(0, 60, 4)], 1: [(0, 60, 8)], 2: [(0, 60, 6)], 3: [(0, 60, 6)], 4: [(9, 65, 2)], 5: [(9, 65, 6)]}
        takes = [take(f"t{k}", (8, 72), *extra.get(k, [])) for k in range(20)]
        _, rare, unique, _ = vote(takes)
        self.assertEqual([(n['pitch'], n['dur']) for n in rare], [(60, 6)])
        self.assertEqual(sorted((n['pitch'], n['dur']) for n in unique), [(65, 2), (65, 6)])

    def test_unique_note_keeps_its_own_onset(self):
        takes = [take(f"t{i}", (0, 72)) for i in range(8)] + [take('x', (1, 64))]
        _, _, unique, _ = vote(takes)
        self.assertEqual([(n['on'], n['pitch']) for n in unique], [(1, 64)])


class BenchmarkRule(unittest.TestCase):
    def test_wrong_pitch_class_at_a_melody_note_moves_to_unique(self):
        takes = [take(f"t{i}", (0, 62)) for i in range(4)]            # everyone plays D, the benchmark has C
        common, rare, unique, stats = vote(takes, bench={0: 0})
        self.assertEqual((common, stats['moved_not_score']), ([], 1))
        self.assertTrue(unique[0]['notscore'])

    def test_matching_pitch_class_stays_common(self):
        common, _, _, stats = vote([take(f"t{i}", (0, 72)) for i in range(4)], bench={0: 0})
        self.assertEqual((len(common), stats['moved_not_score']), (1, 0))


class MinimumTakes(unittest.TestCase):
    """A song can ask that a note have two takes to get into Common or Rare from a given bar on."""

    def takes(self):
        # bars 1 and 2: every take plays middle C; one take alone also plays a C sharp with it
        return [take('t0', (0, 60), (16, 60), (0, 61), (16, 61))] + [take(f"t{i}", (0, 60), (16, 60)) for i in (1, 2, 3)]

    def pitches(self, chords):
        return {c['on']: c['pitches'] for c in chords}

    def vote(self, takes, **rule):
        common, rare, unique, _ = F.tiered_vote(takes, BARS[0], BARS[1], {}, 0.5, 0.2, 1, **rule)
        return self.pitches(common), [(r['on'], r['pitch']) for r in rare], [(u['on'], u['pitch']) for u in unique]

    def test_a_lone_note_moves_to_unique_from_the_bar_on_and_nothing_is_lost(self):
        self.assertEqual(self.vote(self.takes())[1:], ([(0, 61), (16, 61)], []))        # without a rule: one take in four is enough
        common, rare, unique = self.vote(self.takes(), min_takes=2, from_bar=2)
        self.assertEqual(common, {0: [60], 16: [60]})
        self.assertEqual((rare, unique), ([(0, 61)], [(16, 61)]))

    def test_a_lone_note_does_not_reach_common_either(self):
        takes = [take('t0', (0, 60), (0, 61)), take('t1', (0, 60))]                      # one of two takes is 50%
        common, rare, unique = self.vote(takes, min_takes=2)
        self.assertEqual((common, rare, unique), ({0: [60]}, [], [(0, 61)]))

    def test_the_rule_never_costs_a_note_that_has_enough_takes(self):
        takes = [take('t0', (0, 60), (0, 52)), take('t1', (0, 52))]                      # the lone C is the melody's note, on top
        common, _, unique, stats = F.tiered_vote(takes, BARS[0], BARS[1], {0: 0}, 0.5, 0.2, 1, min_takes=2)
        self.assertEqual((self.pitches(common), [u['pitch'] for u in unique], stats['moved_not_score']), ({0: [52]}, [60], 0))

    def test_a_pickup_is_not_counted_as_bar_one(self):
        part = ET.fromstring('<part><measure number="0" implicit="yes"/><measure number="1"/></part>')
        self.assertEqual(F.rule_for(dict(min_takes=2, from_bar=34), part), dict(min_takes=2, from_bar=35))
        plain = ET.fromstring('<part><measure number="1"/><measure number="2"/></part>')
        self.assertEqual(F.rule_for(dict(min_takes=2, from_bar=34), plain), dict(min_takes=2, from_bar=34))
        self.assertEqual(F.rule_for({}, part), {})

    def test_a_bad_rules_file_stops_an_all_run_and_an_unknown_song_is_named(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / 'take_rules.json'
            f.write_text('not json')
            with mock.patch.object(F.paths, 'CLEAN_THE_PLAY_TAKE_RULES', f), \
                    mock.patch.object(F, 'find_transcripts', return_value={'tall-pines': []}), \
                    mock.patch.object(sys, 'argv', ['x', '--all', '--out', d]):
                with self.assertRaises(SystemExit) as stop:
                    F.main()
                self.assertIn('take_rules.json', str(stop.exception.code))
            f.write_text('{"Tall Pines": {"min_takes": 2}}')
            self.assertEqual(F.unknown_rules({'tall-pines': []}, f), ['Tall Pines'])

    def test_the_rule_is_read_per_song_and_other_songs_keep_the_old_one(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / 'take_rules.json'
            f.write_text('{"tall-pines": {"min_takes": 2, "from_bar": 9}}')
            self.assertEqual(F.take_rule('tall-pines', f), dict(min_takes=2, from_bar=9))
            self.assertEqual(F.take_rule('other-song', f), {})
            self.assertEqual(F.take_rule('tall-pines', Path(d) / 'absent.json'), {})
            for bad in ('{"tall-pines": {"min_take": 2}}', '{"tall-pines": {"min_takes": 0}}', '{"tall-pines": 2}', 'not json'):
                f.write_text(bad)
                with self.assertRaises(SystemExit, msg=bad):
                    F.take_rule('tall-pines', f)


class Files(unittest.TestCase):
    def test_find_transcripts_groups_by_song_and_skips_other_files(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, '_best'))
            for rel in ('my-song 261028.mxl', 'my-song 261028_2.mxl', '_best/my-song 261029.mxl', 'my-song 261028 dedup.mxl',
                        'other 261101.mxl', 'notes.txt'):
                open(os.path.join(d, rel), 'w').close()
            found = F.find_transcripts(d)
            self.assertEqual(sorted(found), ['my-song', 'other'])
            self.assertEqual(sorted(os.path.basename(p) for p in found['my-song']),
                             ['my-song 261028.mxl', 'my-song 261028_2.mxl', 'my-song 261029.mxl'])


class CurrentPlays(unittest.TestCase):
    """Which plays a combined score uses."""
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = tmp.name

    def play(self, tag, pitches, gap=480):
        m = mido.MidiFile()
        t = mido.MidiTrack()
        m.tracks.append(t)
        for p in pitches:
            t += [mido.Message('note_on', note=p, velocity=60, time=gap), mido.Message('note_off', note=p, time=100)]
        m.save(os.path.join(self.d, f'song {tag}.mid'))
        return f'/t/song {tag}.mxl'

    def tags(self, files, **kw):
        return [os.path.basename(f)[5:-4] for f in F.current_plays(files, plays_dir=self.d, **kw)]

    def test_the_five_most_recent_by_date_then_number(self):
        tags = ['261108', '261108_10', '261108_2', '261108_9', '260601', '261215', '261031']
        files = [self.play(t, [60 + i, 64]) for i, t in enumerate(tags)]
        self.assertEqual(self.tags(files), ['261108', '261108_2', '261108_9', '261108_10', '261215'])
        self.assertEqual(self.tags(files, limit=2), ['261108_10', '261215'])
        self.assertEqual(len(self.tags(files, limit=0)), 7)

    def test_a_play_filed_twice_counts_once_under_its_first_date(self):
        files = [self.play(t, [60 + i, 64]) for i, t in enumerate(['261101', '261102', '261103', '261104', '261105'])]
        files.append(self.play('261215', [62, 64]))                    # 261103 again
        files.append(self.play('261216', [62, 64], gap=960))           # the same notes played slower: a play of its own
        self.assertEqual(self.tags(files), ['261102', '261103', '261104', '261105', '261216'])

    def test_a_transcript_without_its_midi_file_is_used(self):
        self.assertEqual(self.tags(['/t/song 261101.mxl', '/t/song 261102.mxl']), ['261101', '261102'])


def musicxml(parts, bars=2):
    """parts: [[(bar, step, octave) ...]] one list per part; the first is the benchmark. Whole-bar quarter-note rows in 4/4."""
    out = ['<?xml version="1.0" encoding="UTF-8"?><score-partwise version="4.0"><part-list>']
    for i in range(len(parts)):
        out.append(f'<score-part id="P{i + 1}"><part-name>{"Benchmark" if i == 0 else f"Take {i}"}</part-name></score-part>')
    out.append('</part-list>')
    for i, notes in enumerate(parts):
        out.append(f'<part id="P{i + 1}">')
        for b in range(1, bars + 1):
            out.append(f'<measure number="{b}">')
            if b == 1:
                out.append('<attributes><divisions>4</divisions><key><fifths>0</fifths></key><time><beats>4</beats><beat-type>4</beat-type>'
                           '</time><clef><sign>G</sign><line>2</line></clef></attributes>')
            have = [(s, o) for bb, s, o in notes if bb == b]
            for s, o in have:
                out.append(f'<note><pitch><step>{s}</step><octave>{o}</octave></pitch><duration>4</duration><voice>1</voice><type>quarter</type></note>')
            out.append(f'<note><rest/><duration>{16 - 4 * len(have)}</duration><voice>1</voice></note></measure>' if len(have) < 4
                       else '</measure>')
        out.append('</part>')
    out.append('</score-partwise>')
    return ''.join(out)


def write_mxl(path, xml):
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('META-INF/container.xml', '<container><rootfiles><rootfile full-path="s.musicxml"/></rootfiles></container>')
        z.writestr('s.musicxml', xml)


class EndToEnd(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name
        bench = [(1, 'C', 4), (2, 'D', 4)]
        # play 1: two takes agree with the benchmark; play 2: one take agrees, one plays E in bar 1
        for name, takes in (('song 261001.mxl', [[(1, 'C', 4), (2, 'D', 4)], [(1, 'C', 4), (2, 'D', 4)]]),
                            ('song 261002.mxl', [[(1, 'C', 4), (2, 'D', 4)], [(1, 'E', 4), (2, 'D', 4)]])):
            write_mxl(os.path.join(self.d, name), musicxml([bench] + takes))
        self.files = sorted(F.find_transcripts(self.d)['song'])

    def tearDown(self):
        self.tmp.cleanup()

    @needs_musescore
    def test_combines_every_play_into_one_file(self):
        out, st = F.full_takes('song', self.files, os.path.join(self.d, 'out'), clef_fit=False)
        self.assertEqual((os.path.basename(out), st['files'], st['takes']), ('song full.mscz', 2, 4))       # delivered as .mscz; needs MuseScore 4
        z = zipfile.ZipFile(out)
        mscx = z.read(next(n for n in z.namelist() if n.endswith('.mscx'))).decode('utf-8')
        import re
        self.assertEqual([n for n in re.findall(r'<trackName>([^<]*)</trackName>', mscx) if n], ['Benchmark', 'Piano', 'Unique'])     # version 2: Common and Rare are on the Piano part
        self.assertEqual(re.findall(r'<Part id=', mscx).__len__(), 3)
        audio = z.read('audiosettings.json').decode('utf-8')
        self.assertEqual((audio.count('"museName": "Grand Piano"'), audio.count('"partId"')), (1, 1))     # only the Piano part is set
        self.assertNotIn('<BeamMode>', mscx)                          # beams reset
        self.assertNotIn('8vb', mscx)                                 # --no-clef-fit: plain treble everywhere
        # bar 1: C by 3 of 4 takes is Common, E by 1 of 4 (25%) is Rare; bar 2: D by all
        self.assertEqual((st['common_chords'], st['rare_notes'], st['unique_notes']), (2, 1, 0))

    @needs_musescore
    def test_no_piano_gives_the_version_1_layout(self):
        out, st = F.full_takes('song', self.files, os.path.join(self.d, 'out'), clef_fit=False, piano=False)
        z = zipfile.ZipFile(out)
        mscx = z.read(next(n for n in z.namelist() if n.endswith('.mscx'))).decode('utf-8')
        import re
        self.assertEqual([n for n in re.findall(r'<trackName>([^<]*)</trackName>', mscx) if n], ['Benchmark', 'Common', 'Rare', 'Unique'])

    def test_score_is_built_without_musescore(self):
        sc, st = F.full_score('song', self.files, clef_fit=False)
        self.assertEqual([p.findtext('part-name') for p in sc.findall('part-list/score-part')][1:], ['Piano', 'Unique'])
        self.assertEqual((st['files'], st['takes'], st['common_chords'], st['rare_notes'], st['unique_notes']), (2, 4, 2, 1, 0))
        marks = [[(d[0].tag) for d in p.iter('dynamics')] for p in sc.findall('part')]
        self.assertEqual(marks, [['mf'], ['mp'], []])            # melody over piano; Unique is not marked

    def test_tally_matches_the_file(self):
        t = F.tally(self.files, 0.5, 0.2, 1)
        self.assertEqual((t['plays'], t['takes'], t['bars'], t['common'], t['rare'], t['unique']), (2, 4, 2, 2, 1, 0))

    def test_plays_with_different_bars_are_refused(self):
        write_mxl(os.path.join(self.d, 'song 261003.mxl'), musicxml([[(1, 'C', 4)], [(1, 'C', 4)]], bars=1))
        files = sorted(F.find_transcripts(self.d)['song'])
        with self.assertRaises(SystemExit):
            F.full_takes('song', files, os.path.join(self.d, 'out'))
        self.assertIn('error', F.tally(files, 0.5, 0.2, 1))


class TestRanks(unittest.TestCase):
    def test_ranks_share_ties_and_skip_few_takes_and_errors(self):
        from openpyxl import Workbook
        ws = Workbook().active
        # song rows 2..6: (Takes, Common, Rare, Unique); row 6 cannot be combined
        for r, (takes, c, ra, u) in enumerate([(3, 9, 0, 1), (10, 6, 2, 2), (12, 6, 2, 2), (9, 1, 1, 8)], start=2):
            ws[f"C{r}"], ws[f"E{r}"], ws[f"F{r}"], ws[f"G{r}"] = takes, c, ra, u
        ws["C6"] = 4
        F.ranks(ws, 2, 6)
        self.assertEqual([ws[f"M{r}"].value for r in range(2, 7)], [1, 2, 2, 4, None])
        self.assertEqual([ws[f"N{r}"].value for r in range(2, 7)], [None, 1, 1, 3, None])


class TestRareFill(unittest.TestCase):
    """fill_rare: a Rare rest takes Common's notes and rests only when they fit it whole; nothing already in Rare changes."""

    @staticmethod
    def part(*bars):
        p = ET.Element('part')
        for i, items in enumerate(bars, 1):
            m = ET.SubElement(p, 'measure')
            m.set('number', str(i))
            for it in items:
                if it == 'backup16':
                    ET.SubElement(ET.SubElement(m, 'backup'), 'duration').text = '16'
                    continue
                kind, dur = it[0], it[1]
                n = ET.SubElement(m, 'note')
                if kind == 'r' or kind == 'h':
                    ET.SubElement(n, 'rest')
                    if kind == 'h':
                        n.set('print-object', 'no')
                else:
                    pitches = it[2] if isinstance(it[2], list) else [it[2]]
                    for j, pc in enumerate(pitches):
                        if j:
                            n = ET.SubElement(m, 'note')
                            ET.SubElement(n, 'chord')
                        pe = ET.SubElement(n, 'pitch')
                        ET.SubElement(pe, 'step').text = pc[0]
                        ET.SubElement(pe, 'octave').text = pc[1:]
                        ET.SubElement(n, 'duration').text = str(dur)
                        if len(it) > 3:
                            for ty in it[3]:
                                ET.SubElement(n, 'tie').set('type', ty)
                        ET.SubElement(n, 'voice').text = str(it[4] if len(it) > 4 else 1)
                        n = None
                    continue
                ET.SubElement(n, 'duration').text = str(dur)
                ET.SubElement(n, 'voice').text = '1' if kind == 'r' else '2'
        return p

    @staticmethod
    def events(part):
        return [[(e['start'], e['dur'], e['rest']) for e in F._bar_events(m)] for m in part.findall('measure')]

    def test_rests_filled_with_common_notes_and_rests_that_fit_exactly(self):
        # Rare: rest 0-4, E4 4-6, rest 6-8, rest 8-16.   Common: 16th note + dotted-eighth rest, then notes that fill the rest
        common = self.part([('n', 1, ['E4', 'A4']), ('r', 3), ('n', 2, 'A4'), ('n', 2, 'C5'), ('n', 8, 'B4')])
        rare = self.part([('r', 4), ('n', 2, 'E4'), ('r', 2), ('r', 8)])
        st = F.fill_rare(common, rare)
        self.assertEqual(self.events(rare)[0], [(0, 1, False), (1, 3, True), (4, 2, False), (6, 2, False), (8, 8, False)])
        self.assertEqual(st['filled'], 3)
        pit = [n.findtext('pitch/step') + n.findtext('pitch/octave') for n in rare.iter('note') if n.find('pitch') is not None]
        self.assertEqual(pit, ['E4', 'A4', 'E4', 'C5', 'B4'])          # the chord copied at 0, Rare's own E4 stays, then 6-8 and 8-16

    def test_common_event_crossing_the_rest_edge_leaves_the_rest(self):
        common = self.part([('n', 6, 'G4'), ('n', 10, 'A4')])
        rare = self.part([('n', 4, 'C4'), ('r', 4), ('n', 8, 'E4')])       # the rest 4-8 is crossed by Common's 0-6 and 6-16 notes
        st = F.fill_rare(common, rare)
        self.assertEqual(st['filled'], 0)
        self.assertEqual(self.events(rare)[0], [(0, 4, False), (4, 4, True), (8, 8, False)])

    def test_rest_with_nothing_but_common_rests_stays_and_busy_or_hidden_rests_are_skipped(self):
        common = self.part([('r', 8), ('n', 8, 'G4')])
        rare = self.part([('r', 8), ('r', 8)])
        self.assertEqual(F.fill_rare(common, rare)['filled'], 1)           # only the second rest has a note over it
        # a voice-2 note under a voice-1 rest makes the rest busy; a hidden voice-2 rest is never a candidate
        common = self.part([('n', 16, 'G4')])
        rare = self.part([('r', 16), 'backup16', ('n', 16, 'B3', [], 2)])
        self.assertEqual(F.fill_rare(common, rare)['filled'], 0)
        rare = self.part([('n', 16, 'B3'), 'backup16', ('h', 16)])
        self.assertEqual(F.fill_rare(common, rare)['filled'], 0)

    def test_rare_notes_and_the_common_part_are_untouched_and_orphan_ties_dropped(self):
        common = self.part([('n', 4, 'G4', ['start']), ('n', 4, 'G4', ['stop']), ('n', 8, 'A4')])
        before = ET.tostring(common)
        rare = self.part([('r', 4), ('n', 4, 'C4'), ('r', 8)])
        F.fill_rare(common, rare)
        self.assertEqual(ET.tostring(common), before)
        notes = [n for n in rare.iter('note') if n.find('rest') is None]
        self.assertEqual([n.findtext('pitch/step') for n in notes], ['G', 'C', 'A'])
        self.assertEqual(notes[0].findall('tie'), [])                      # its partner (Common's second G) was not copied


if __name__ == '__main__':
    unittest.main()


class TestPianoSplit(unittest.TestCase):
    def test_split_in_half_with_the_extra_note_in_treble_and_bass_an_octave_down(self):
        from clean_the_play import piano
        common = [dict(on=0, dur=4, pitches=[48, 55, 64, 72]), dict(on=4, dur=4, pitches=[60, 67, 71]), dict(on=8, dur=4, pitches=[65])]
        rare = [dict(on=4, dur=4, pitch=50), dict(on=8, dur=2, pitch=57)]
        t, b = piano.split_notes(common, rare)
        by = lambda xs, on: sorted(n['pitch'] for n in xs if n['on'] == on)
        self.assertEqual((by(t, 0), by(b, 0)), ([64, 72], [36, 43]))          # 4 notes: 2 + 2, bass down an octave
        self.assertEqual((by(t, 4), by(b, 4)), ([67, 71], [38, 48]))          # 4 notes (3 Common + 1 Rare)
        self.assertEqual((by(t, 8), by(b, 8)), ([65], [45]))                  # 2 notes: 1 + 1
        t, b = piano.split_notes([dict(on=0, dur=4, pitches=[60, 64, 67])], [])
        self.assertEqual((by(t, 0), by(b, 0)), ([64, 67], [48]))              # 3 notes: 2 + 1
        t, b = piano.split_notes([dict(on=0, dur=4, pitches=[60])], [])
        self.assertEqual((by(t, 0), by(b, 0)), ([60], [48]))                  # 1 note is doubled: itself, and an octave down
