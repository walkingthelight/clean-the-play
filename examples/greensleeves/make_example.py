#!/usr/bin/env python3
"""Make the synthetic Greensleeves example: a benchmark score and three imperfect "live" MIDI takes.

Usage: python3 make_example.py [OUT_DIR]      (default: ./inputs)

Writes into OUT_DIR:
  greensleeves_benchmark.mxl   the melody, unrolled (a simplified version of the traditional tune, in 6/8)
  greensleeves_play.mid        play 1: one clean pass, small timing wobble, one wrong note
  greensleeves_play2.mid       play 2: breaks down after bar 6, plays the three-high-note "starting over" marker, restarts from the top
  greensleeves_play3.mid       play 3: a long pause after bar 4 (a new take starts), a stray extra note
Each take also plays a bass note and a chord tone under the melody, a little differently every time, the way an improvised
piano performance varies from play to play. The random choices are seeded, so the files are the same on every run.

The tune is traditional (public domain); this arrangement of it is part of the repository (MIT).
"""
import random
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import mido

from clean_the_play.dedupe_takes import write_mxl

# (bar label, [(pitch, length in eighths)], chord) in 6/8; bar 0 is the one-eighth pickup. Written in A minor.
BARS = [
    (0,  [(69, 1)], None),
    (1,  [(72, 2), (74, 1), (76, 2), (77, 1)], 'Am'),
    (2,  [(76, 2), (74, 1), (71, 2), (67, 1)], 'G'),
    (3,  [(69, 2), (71, 1), (72, 2), (69, 1)], 'Am'),
    (4,  [(69, 3), (68, 2), (69, 1)], 'Am'),
    (5,  [(71, 2), (68, 1), (64, 3)], 'E'),
    (6,  [(79, 3), (78, 2), (76, 1)], 'Em'),
    (7,  [(74, 2), (71, 1), (67, 2), (69, 1)], 'G'),
    (8,  [(71, 2), (72, 1), (69, 2), (69, 1)], 'Am'),
    (9,  [(68, 2), (66, 1), (68, 2), (64, 1)], 'E'),
    (10, [(69, 6)], 'Am'),
]
CHORDS = {'Am': (45, 52, 57), 'G': (43, 50, 55), 'E': (40, 47, 52), 'Em': (40, 47, 52)}      # root, fifth, then a tone above
THIRDS = {'Am': 60, 'G': 59, 'E': 56, 'Em': 55}
STEP = {'C': 0, 'D': 2, 'E': 4, 'F': 5, 'G': 7, 'A': 9, 'B': 11}
TYPE = {1: ('eighth', 0), 2: ('quarter', 0), 3: ('quarter', 1), 6: ('half', 1)}


def benchmark(path):
    sc = ET.Element('score-partwise', version='4.0')
    ET.SubElement(ET.SubElement(sc, 'work'), 'work-title').text = 'Greensleeves (simplified melody)'
    sp = ET.SubElement(ET.SubElement(sc, 'part-list'), 'score-part', id='P1')
    ET.SubElement(sp, 'part-name').text = 'Voice'
    part = ET.SubElement(sc, 'part', id='P1')
    names = 'C C# D D# E F F# G G# A A# B'.split()
    for bar, notes, _ in BARS:
        m = ET.SubElement(part, 'measure', number=str(bar if bar else 1))
        if bar == 0:
            m.set('implicit', 'yes')
            at = ET.SubElement(m, 'attributes')
            ET.SubElement(at, 'divisions').text = '2'
            ET.SubElement(ET.SubElement(at, 'key'), 'fifths').text = '0'
            t = ET.SubElement(at, 'time')
            ET.SubElement(t, 'beats').text = '6'
            ET.SubElement(t, 'beat-type').text = '8'
            c = ET.SubElement(at, 'clef')
            ET.SubElement(c, 'sign').text = 'G'
            ET.SubElement(c, 'line').text = '2'
        else:
            m.set('number', str(bar))
        for p, d in notes:
            n = ET.SubElement(m, 'note')
            pe = ET.SubElement(n, 'pitch')
            nm = names[p % 12]
            ET.SubElement(pe, 'step').text = nm[0]
            if len(nm) > 1:
                ET.SubElement(pe, 'alter').text = '1'
            ET.SubElement(pe, 'octave').text = str(p // 12 - 1)
            ET.SubElement(n, 'duration').text = str(d)
            ty, dots = TYPE[d]
            ET.SubElement(n, 'type').text = ty
            if dots:
                ET.SubElement(n, 'dot')
    # MusicXML wants part-level numbering starting at 1: renumber the bars (the pickup is 0 in MuseScore too)
    for i, m in enumerate(part.findall('measure')):
        m.set('number', str(i))
    write_mxl(sc, str(path))


class Take:
    """A MIDI take being played: absolute times in seconds, written out at the end."""

    def __init__(self, rng, bpm):
        self.rng, self.t, self.events, self.eighth = rng, 0.0, [], 30.0 / bpm      # bpm = quarter notes per minute; the eighth is half a quarter

    def note(self, pitch, start, length, vel=None):
        vel = vel or self.rng.randint(58, 88)
        self.events.append((start, length, pitch, vel))

    def play(self, bars, octave=0, wrong=None, wobble=0.012, drift=0.0, extras=(), chords=('root', 'third'), restart_after=None):
        """Play the given bars (list of indexes into BARS) once. wrong = {(bar, note index): pitch}; drift = fractional tempo change
        over the pass; extras = [(bar, eighth, pitch, length in eighths)] stray notes."""
        rng, e0, t = self.rng, self.eighth, self.t
        total = sum(sum(d for _, d in BARS[b][1]) for b in bars)
        done = 0
        for b in bars:
            _, notes, chord = BARS[b]
            e = e0 * (1 + drift * done / max(total, 1))
            bar_start, pos = t, 0
            for k, (p, d) in enumerate(notes):
                p = wrong.get((b, k), p) if wrong else p
                self.note(p + octave, t + rng.uniform(-wobble, wobble), d * e * 0.93)
                t += d * e
                pos += d
            for eb, off, p, ln in extras:
                if eb == b:
                    self.note(p + octave, bar_start + off * e, ln * e * 0.9)
            if chord:
                root, fifth, up = CHORDS[chord]
                span = pos * e
                if 'root' in chords:
                    self.note(root + octave, bar_start + rng.uniform(0, wobble), span * 0.95)
                if 'fifth' in chords:
                    self.note(fifth + octave, bar_start + rng.uniform(0, wobble), span * 0.95)
                if 'third' in chords:
                    self.note(THIRDS[chord] + octave, bar_start + rng.uniform(0, wobble), span * 0.95)
                if 'again' in chords and pos > 3:
                    self.note(root + octave, bar_start + 3 * e + rng.uniform(0, wobble), 3 * e * 0.9)
            done += pos
        self.t = t

    def marker(self):
        """Three very high notes in a row: "starting over" (never notated)."""
        for k in range(3):
            self.note(108 + k, self.t + 0.1 * k, 0.1, 100)
        self.t += 1.2

    def write(self, path, bpm):
        mid = mido.MidiFile(ticks_per_beat=480)
        tr = mido.MidiTrack()
        mid.tracks.append(tr)
        tr.append(mido.MetaMessage('set_tempo', tempo=mido.bpm2tempo(bpm), time=0))
        ev = []
        for s, ln, p, v in self.events:
            ev += [(s, 1, p, v), (s + ln, 0, p, 0)]
        last = 0
        for s, on, p, v in sorted(ev, key=lambda x: (x[0], x[1])):
            tick = round(max(s, 0) / 60.0 * bpm * 480)
            tr.append(mido.Message('note_on' if on else 'note_off', note=p, velocity=v, time=tick - last))
            last = tick
        mid.save(str(path))


def main():
    out = Path(sys.argv[1] if len(sys.argv) > 1 else 'inputs')
    out.mkdir(parents=True, exist_ok=True)
    benchmark(out / 'greensleeves_benchmark.mxl')
    all_bars = list(range(len(BARS)))
    bpm = 96

    t1 = Take(random.Random(1), bpm)                                  # play 1: one clean pass, a wrong note in bar 2
    t1.play(all_bars, wrong={(2, 3): 69}, drift=-0.04, chords=('root', 'third'), extras=[(1, 3, 79, 1), (5, 3, 76, 2)])
    t1.write(out / 'greensleeves_play.mid', bpm)

    t2 = Take(random.Random(2), bpm)                                  # play 2: breaks down after bar 6, marker, starts over
    t2.play(all_bars[:7], chords=('root', 'fifth'))
    t2.marker()
    t2.play(all_bars, drift=0.05, chords=('root', 'fifth', 'again'), extras=[(8, 3, 81, 1)])
    t2.write(out / 'greensleeves_play2.mid', bpm)

    t3 = Take(random.Random(3), bpm)                                  # play 3: a pause, a stray note
    t3.play(all_bars[:5], extras=[(3, 0, 62, 1)], chords=('root', 'third', 'fifth'))
    t3.t += 6.0                                                       # a long pause: what follows is a new take
    t3.play(all_bars[5:], chords=('root', 'third'))
    t3.write(out / 'greensleeves_play3.mid', bpm)
    print(f"wrote 1 benchmark and 3 takes to {out}")


if __name__ == '__main__':
    main()
