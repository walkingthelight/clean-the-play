"""Notes on a later MIDI track are read. Invented notes only."""
import contextlib
import io
import os
import tempfile
import unittest

import mido

from clean_the_play import notes_lib


class LaterTracks(unittest.TestCase):
    def test_notes_on_the_second_track_are_read_at_the_first_tracks_tempo(self):
        m = mido.MidiFile(type=1, ticks_per_beat=480)
        head, hand, other = mido.MidiTrack(), mido.MidiTrack(), mido.MidiTrack()
        m.tracks.extend([head, hand, other])
        head.append(mido.MetaMessage('set_tempo', tempo=1000000, time=0))       # one second a beat
        hand += [mido.Message('note_on', note=60, velocity=80, time=480), mido.Message('note_off', note=60, time=480)]
        other += [mido.Message('control_change', control=64, value=127, time=0),
                  mido.Message('note_on', note=48, velocity=70, time=0), mido.Message('note_off', note=48, time=480)]
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'x.mid')
            m.save(path)
            notes, ccs, _ = notes_lib.read_notes(path)
        self.assertEqual(notes, [(0.0, 1.0, 48, 70), (1.0, 2.0, 60, 80)])
        self.assertEqual(ccs, [(0.0, 64, 127)])


class DrumsAndOverlaps(unittest.TestCase):
    def read(self, *tracks):
        m = mido.MidiFile(type=1, ticks_per_beat=480)          # 120 bpm: 480 ticks are half a second
        for msgs in tracks:
            m.tracks.append(mido.MidiTrack(msgs))
        log, out = [], io.StringIO()
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(out):
            path = os.path.join(d, 'x.mid')
            m.save(path)
            notes, ccs, _ = notes_lib.read_notes(path, log)
        return notes, ccs, log, out.getvalue()

    def note(self, p, on, length, channel=0):
        return [mido.Message('note_on', note=p, velocity=80, time=on, channel=channel),
                mido.Message('note_off', note=p, time=length, channel=channel)]

    def test_the_drum_channel_is_skipped_and_said(self):
        drums = [mido.Message('control_change', control=64, value=127, time=0, channel=9)] + self.note(36, 0, 480, 9) + self.note(60, 0, 480, 9)
        notes, ccs, log, out = self.read(self.note(60, 0, 960), drums)
        self.assertEqual(notes, [(0.0, 1.0, 60, 80)])
        self.assertEqual(ccs, [])
        self.assertEqual(log, ['drum channel (channel 10) skipped: 2 note(s)'])
        self.assertIn('drum channel (channel 10) skipped', out)

    def test_one_pitch_on_two_tracks_keeps_both_notes_and_lists_it(self):
        notes, _, log, out = self.read(self.note(60, 0, 1920), self.note(60, 480, 480, 1))
        self.assertEqual(notes, [(0.0, 2.0, 60, 80), (0.5, 1.0, 60, 80)])
        self.assertEqual(len(log), 1)
        self.assertIn('0.50s: C4 sounds on two tracks at once', out)

    def test_one_after_the_other_is_not_an_overlap(self):
        notes, _, log, out = self.read(self.note(60, 0, 480), self.note(60, 480, 480))
        self.assertEqual((len(notes), log, out), (2, [], ''))

    def test_note_ends_kept_on_their_own_track_still_end_the_note(self):
        notes, _, log, _ = self.read([mido.Message('note_on', note=60, velocity=80, time=0)],
                                     [mido.Message('note_off', note=60, time=480), mido.Message('note_on', note=62, velocity=0, time=480)])
        self.assertEqual(notes, [(0.0, 0.5, 60, 80)])


if __name__ == '__main__':
    unittest.main()
