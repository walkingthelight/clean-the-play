"""Read a live MIDI file into (on_s, off_s, pitch, velocity) notes in absolute seconds.

Project: Clean the Play (melody-anchored MIDI transcription)
Status: active
Needs: pip: mido
"""
import mido
NAMES = ['C','C#','D','D#','E','F','F#','G','G#','A','A#','B']
def nn(p): return f"{NAMES[p%12]}{p//12-1}"
def read_notes(path):
    """Return list of (on_s, off_s, pitch, vel) using file tempo map; plus cc list."""
    m = mido.MidiFile(path)
    tpb = m.ticks_per_beat
    tempo = 500000
    t = 0.0
    open_ = {}
    notes = []
    ccs = []
    abs_ticks = 0
    for msg in m.tracks[0]:
        abs_ticks += msg.time
        t += mido.tick2second(msg.time, tpb, tempo)
        if msg.type == 'set_tempo':
            tempo = msg.tempo
        elif msg.type == 'note_on' and msg.velocity > 0:
            if msg.note in open_:
                # re-strike without off: close previous
                o = open_.pop(msg.note)
                notes.append((o[0], t, msg.note, o[1]))
            open_[msg.note] = (t, msg.velocity)
        elif msg.type == 'note_off' or (msg.type == 'note_on' and msg.velocity == 0):
            if msg.note in open_:
                o = open_.pop(msg.note)
                notes.append((o[0], t, msg.note, o[1]))
        elif msg.type == 'control_change':
            ccs.append((t, msg.control, msg.value))
    for p, o in open_.items():
        notes.append((o[0], t, p, o[1]))
    notes.sort()
    return notes, ccs, m
