"""Notes on a later MIDI track are read. Invented notes only."""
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


if __name__ == '__main__':
    unittest.main()
