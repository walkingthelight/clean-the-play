"""Read a live MIDI file into (on_s, off_s, pitch, velocity) notes in absolute seconds.

"""
import os

import mido

DRUM_CHANNEL = 9          # mido counts from 0: General MIDI channel 10


def _name(p):
    return f"{('C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B')[p % 12]}{p // 12 - 1}"


NAMES = ['C','C#','D','D#','E','F','F#','G','G#','A','A#','B']
def nn(p): return f"{NAMES[p%12]}{p//12-1}"
def read_notes(path, log=None):
    """Return list of (on_s, off_s, pitch, vel) using file tempo map; plus cc list.
    Every track is read. The General MIDI drum channel (channel 10) is skipped, and a pitch sounding on two tracks at once keeps
    both notes; each is said on screen, and added to `log` when one is given."""
    m = mido.MidiFile(path)
    tpb = m.ticks_per_beat
    tempo = 500000
    t = 0.0
    open_ = {}          # (track, pitch) -> (on_s, velocity)
    notes = []
    ccs = []
    said = []
    drums = 0
    events = []
    for i, track in enumerate(m.tracks):
        tick = 0
        for msg in track:
            tick += msg.time
            events.append((tick, i, msg))
    events.sort(key=lambda e: e[0])          # by time; at one time, in track order
    strikes = {i for _, i, msg in events if msg.type == 'note_on' and msg.velocity > 0}
    last = 0
    for tick, i, msg in events:
        t += mido.tick2second(tick - last, tpb, tempo)
        last = tick
        if msg.type == 'set_tempo':
            tempo = msg.tempo
        elif getattr(msg, 'channel', None) == DRUM_CHANNEL:
            drums += msg.type == 'note_on' and msg.velocity > 0
        elif msg.type == 'note_on' and msg.velocity > 0:
            if (i, msg.note) in open_:
                # re-strike without off: close previous
                o = open_.pop((i, msg.note))
                notes.append((o[0], t, msg.note, o[1]))
            if any(p == msg.note for _, p in open_):
                said.append(f"{t:.2f}s: {_name(msg.note)} sounds on two tracks at once; both notes are kept here, the transcript may show one")
            open_[(i, msg.note)] = (t, msg.velocity)
        elif msg.type == 'note_off' or (msg.type == 'note_on' and msg.velocity == 0):
            key = (i, msg.note)
            if key not in open_ and i not in strikes:          # a file that keeps its note ends on a track of their own
                key = next((k for k in open_ if k[1] == msg.note), key)
            if key in open_:
                o = open_.pop(key)
                notes.append((o[0], t, msg.note, o[1]))
        elif msg.type == 'control_change':
            ccs.append((t, msg.control, msg.value))
    for (_, p), o in open_.items():
        notes.append((o[0], t, p, o[1]))
    if drums:
        said.insert(0, f"drum channel (channel 10) skipped: {drums} note(s)")
    for line in said:
        print(f"  {os.path.basename(str(path))}: {line}")
    if log is not None:
        log.extend(said)
    notes.sort()
    return notes, ccs, m
