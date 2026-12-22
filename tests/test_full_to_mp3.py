"""full_to_mp3: the quartet slot assignment (highest capable free instrument, last line may drop an octave) and the instrument table."""
import contextlib
import io
import json
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from clean_the_play import full_to_mp3 as F
from clean_the_play import mxl_io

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


def mscz(path, parts):
    """A bare .mscz: parts = [(instrument id, part name)]."""
    body = ''.join(f'<Part id="{n}"><trackName>{name}</trackName><Instrument id="{iid}"><instrumentId>{TestBenchmarkInstrument.SOUND.get(iid, iid)}</instrumentId><longName>{name}</longName></Instrument></Part>'
                   for n, (iid, name) in enumerate(parts, 1))
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr('score.mscx', f'<museScore><Score>{body}</Score></museScore>')
        z.writestr('audiosettings.json', '{}')


class TestBenchmarkInstrument(unittest.TestCase):
    """The whole export with a stand-in for MuseScore that loses the instrument the way MuseScore 4.7 does."""
    SOUND = {'flute': 'wind.flutes.flute', 'oboe': 'wind.reed.oboe', 'alto-saxophone': 'wind.reed.saxophone.alto', 'voice': 'voice.vocals',
             'mezzo-soprano': 'voice.mezzo-soprano', 'soprano-saxophone': 'wind.reed.saxophone.soprano', 'tenor-saxophone': 'wind.reed.saxophone.tenor',
             'baritone-saxophone': 'wind.reed.saxophone.baritone', 'guitar': 'pluck.guitar',
             'grand-piano': 'keyboard.piano.grand'}

    def export(self, iid, name, *args, notes=(72,), attributes=''):
        """{instrument id of each part in the score the MP3 is made from: its Muse Sound, or None for MuseScore's default}.
        notes: the benchmark's MIDI pitches as written; attributes: more of its <attributes>. self.printed, self.pitches: what main() printed,
        and the pitches in the copy the MP3 is made from."""
        played, printed = {}, io.StringIO()
        xml_notes = ''.join(f'<note><pitch><step>{"CCDDEFFGGAAB"[p % 12]}</step><alter>{int(p % 12 in (1, 3, 6, 8, 10))}</alter>'
                            f'<octave>{p // 12 - 1}</octave></pitch><duration>1</duration></note>' for p in notes)

        def to_mxl(jobs, _tmp):
            for _, dst in jobs:                                              # every part comes out with MIDI program 1
                sps = ''.join(f'<score-part id="P{n}"><part-name>{nm}</part-name><score-instrument id="P{n}-I1"><instrument-name/><instrument-sound>'
                              f'{self.SOUND[i]}</instrument-sound></score-instrument><midi-instrument id="P{n}-I1"><midi-program>1</midi-program>'
                              '</midi-instrument></score-part>' for n, (i, nm) in enumerate([(iid, name), ('grand-piano', 'Piano')], 1))
                part = '<part id="P{}"><measure number="1"><attributes><divisions>1</divisions>{}</attributes>{}</measure></part>'
                mxl_io.write_mxl(ET.fromstring(f'<score-partwise><part-list>{sps}</part-list>{part.format(1, attributes, xml_notes)}'
                                               f'{part.format(2, "", xml_notes)}</score-partwise>'), str(dst))
            return {dst for _, dst in jobs}

        def run(jobs, _job_file):
            for src, dst in jobs:
                if dst.suffix == '.mp3':
                    with zipfile.ZipFile(src) as z:
                        ids = F.M.part_instruments(z.read('score.mscx').decode())
                        tracks = {t['partId']: t['in']['resourceMeta']['attributes']['museName'] for t in json.loads(z.read('audiosettings.json'))['tracks']}
                    played.update({i: tracks.get(pid) for pid, i in ids.items()})
                    dst.write_bytes(b'mp3')
                    continue
                parts, root = [], mxl_io.read_root(src)
                self.pitches = F.pitches_of(root.find('part'))
                for sp in root.iter('score-part'):
                    sound, prog = sp.findtext('score-instrument/instrument-sound'), sp.findtext('midi-instrument/midi-program')
                    i = next(k for k, v in self.SOUND.items() if v == sound)
                    parts.append(({'flute': 'traverso', 'oboe': 'baroque-oboe'}.get(i, i) if prog == '1' else i, sp.findtext('part-name')))
                mscz(dst, parts)
        with tempfile.TemporaryDirectory() as d, mock.patch.object(F.M, 'msczs_to_mxl', to_mxl), mock.patch.object(F.M, 'run_jobs', run), \
                mock.patch.object(sys, 'argv', ['full_to_mp3', '--src', d, '--out', d + '/out', *args]), contextlib.redirect_stdout(printed):
            mscz(Path(d) / 'song full.mscz', [(iid, name), ('grand-piano', 'Piano')])
            F.main()
        self.printed = printed.getvalue()
        return played

    def test_flute_and_oboe_do_not_turn_into_their_baroque_versions(self):
        self.assertEqual(self.export('flute', 'Flute'), {'flute': 'Flute 1', 'grand-piano': 'Grand Piano'})
        self.assertEqual(self.export('oboe', 'Oboe'), {'oboe': 'Oboe', 'grand-piano': 'Grand Piano'})

    def test_a_sax_musescore_left_as_a_piano_is_known_by_its_name(self):
        for name in ('Alto Sax', 'Alto Saxophone'):
            self.assertEqual(self.export('grand-piano', name), {'alto-saxophone': 'Alto Sax', 'grand-piano': 'Grand Piano'})

    ALTO, SOPRANO, TENOR = ({k: v, 'grand-piano': 'Grand Piano'} for k, v in
                            (('alto-saxophone', 'Alto Sax'), ('soprano-saxophone', 'Soprano Sax'), ('tenor-saxophone', 'Tenor Sax')))

    def test_a_voice_plays_on_the_first_sax_that_has_every_note(self):
        for iid, name in (('voice', 'Voice'), ('mezzo-soprano', 'Mezzo-soprano')):
            self.assertEqual(self.export(iid, name, notes=(49, 80)), self.ALTO)             # both ends of the alto's range
            self.assertEqual(self.export(iid, name, notes=(60, 81)), self.SOPRANO)
            self.assertEqual(self.export(iid, name, notes=(48, 67)), self.TENOR)
            self.assertNotIn('outside', self.printed)
            self.assertEqual(self.pitches, [48, 67])                                        # not transposed

    def test_a_melody_no_sax_can_play_takes_the_fewest_notes_out_and_is_reported(self):
        self.assertEqual(self.export('voice', 'Voice', notes=(53, 60, 60, 87)), self.ALTO)   # 1 out on each: the earlier one
        self.assertIn('song full: benchmark has 1 note(s) outside the alto saxophone', self.printed)
        self.assertEqual(self.export('voice', 'Voice', notes=(50, 82, 83, 84)), self.SOPRANO)
        self.assertEqual(self.export('voice', 'Voice', notes=(45, 46, 47, 78)), self.TENOR)
        self.assertEqual(self.pitches, [45, 46, 47, 78])

    def test_the_range_is_compared_at_sounding_pitch(self):
        down = '<transpose><chromatic>-2</chromatic><octave-change>-1</octave-change></transpose>'      # sounds a major ninth lower
        self.assertEqual(self.export('voice', 'Voice', notes=(62, 81), attributes=down), self.TENOR)     # sounds 48-67; written, a soprano's
        self.assertEqual(self.pitches, [62, 81])
        clef = '<clef><sign>G</sign><line>2</line><clef-octave-change>-1</clef-octave-change></clef>'    # <pitch> is already the sounding one
        self.assertEqual(self.export('voice', 'Voice', notes=(49, 67), attributes=clef), self.ALTO)

    def test_a_sax_follows_the_same_rule_and_other_instruments_keep_their_own(self):
        self.assertEqual(self.export('grand-piano', 'Alto Sax', notes=(47, 60)), self.TENOR)
        self.assertEqual(self.export('alto-saxophone', 'Alto Saxophone', notes=(60, 81)), self.SOPRANO)
        self.assertEqual(self.export('tenor-saxophone', 'Tenor Saxophone'), self.ALTO)
        self.assertEqual(self.export('baritone-saxophone', 'Baritone Saxophone'), {'baritone-saxophone': 'Baritone Sax', 'grand-piano': 'Grand Piano'})
        self.assertEqual(self.export('flute', 'Flute', notes=(50, 60)), {'flute': 'Flute 1', 'grand-piano': 'Grand Piano'})
        self.assertIn("1 note(s) outside the flute's range", self.printed)

    def test_a_piano_stays_a_piano_and_an_unknown_instrument_keeps_the_default_sound(self):
        self.assertEqual(self.export('grand-piano', 'Piano'), {'grand-piano': 'Grand Piano'})
        self.assertEqual(self.export('guitar', 'Guitar'), {'guitar': None, 'grand-piano': 'Grand Piano'})

    def test_benchmark_option_overrides_and_piano_only_has_just_the_piano(self):
        self.assertEqual(self.export('flute', 'Flute', '--benchmark', 'alto'), {'alto-saxophone': 'Alto Sax', 'grand-piano': 'Grand Piano'})
        self.assertEqual(self.export('voice', 'Voice', '--benchmark', 'oboe'), {'oboe': 'Oboe', 'grand-piano': 'Grand Piano'})
        self.assertEqual(self.export('voice', 'Voice', '--piano'), {'grand-piano': 'Grand Piano'})
        self.assertEqual(self.export('flute', 'Flute', '--piano'), {'grand-piano': 'Grand Piano'})


if __name__ == '__main__':
    unittest.main()
