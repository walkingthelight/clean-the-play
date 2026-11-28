#!/usr/bin/env python3
"""Lengthen P2 chords that were "rounded down" to the benchmark note they sit under. run.py applies this to every new
transcription; this script does the same to finished .mxl files, writing corrected COPIES.

Inputs: every .mxl in the transcripts folder (top level and _best). A transcription whose folder also holds a
hand-corrected .mscz of the same name is left out. Outputs: copies with the same file names in DIR/_corrected, plus
extend_notes_report.md there. The originals are never touched. Dry run by default; --apply writes.
Usage: python3 extend_notes.py [--apply] [--transcripts DIR] [--out DIR]

The rule, bar by bar, for each P2 chord (P1 is the benchmark melody, copied bar for bar in the same file):
  * the chord's top note matches the P1 note that starts at the same beat (same pitch, or the same pitch class an octave away;
    a match through an inner note only is ignored);
  * the chord is shorter than that P1 note and is followed directly by a rest;
  * the rest is at least as long as the shortfall, i.e. the player simply let go early ("rounded down"). The chord is then
    given the P1 note's length (type and dots copied from P1) and the rest shrinks by the same amount (the rest is dropped
    if nothing is left).
Left alone on purpose: a chord whose rest is shorter than the shortfall (other chords are played while the melody note is held:
improvisation, not benchmark material); anything involving triplets or other tuplets (a duration that is not a multiple of a
sixteenth, or a time-modification); tied chords; bars with more than one voice, backup or forward.
Bar lengths never change.

Project: Clean the Play (melody-anchored MIDI transcription)
Status: active
Needs: stdlib only; paths
"""
import argparse
import copy
import re
import sys
import zipfile
from pathlib import Path
import xml.etree.ElementTree as ET

import paths  # noqa: E402

STEP = {'C': 0, 'D': 2, 'E': 4, 'F': 5, 'G': 7, 'A': 9, 'B': 11}
EPS = 1e-6
# greedy split for a leftover rest, largest first: (quarters, type, dots)
REST_SIZES = [(4, 'whole', 0), (3, 'half', 1), (2, 'half', 0), (1.5, 'quarter', 1), (1, 'quarter', 0),
              (0.75, 'eighth', 1), (0.5, 'eighth', 0), (0.375, '16th', 1), (0.25, '16th', 0)]
DOCTYPE = ('<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 Partwise//EN" '
           '"http://www.musicxml.org/dtds/partwise.dtd">\n')


def pitch_of(note):
    p = note.find('pitch')
    return 12 * (int(p.findtext('octave')) + 1) + STEP[p.findtext('step')] + int(float(p.findtext('alter') or 0))


def is_binary(d):
    """True when a length in quarters is a whole number of sixteenths."""
    return abs(d * 4 - round(d * 4)) < EPS and d > 0


def read_score(path):
    """(zip member name, root element) of the score inside an .mxl."""
    with zipfile.ZipFile(path) as z:
        name = ET.fromstring(z.read('META-INF/container.xml')).find('.//rootfile').get('full-path')
        return name, ET.fromstring(z.read(name))


def measure_events(m, div):
    """Events of one bar in order: dict(on, d, rest, pitches, notes, tup, tied); None if the bar is not simple
    (backup, forward, another voice)."""
    events, pos = [], 0.0
    for e in m:
        if e.tag in ('backup', 'forward'):
            return None
        if e.tag != 'note':
            continue
        if e.find('grace') is not None:
            return None
        if (e.findtext('voice') or '1') != '1':
            return None
        d = int(e.findtext('duration') or 0) / div
        if e.find('chord') is not None and events:
            events[-1]['notes'].append(e)
            events[-1]['pitches'].append(pitch_of(e))
            events[-1]['tup'] |= e.find('time-modification') is not None
            events[-1]['tied'] |= e.find('tie') is not None or e.find('notations/tied') is not None
            continue
        rest = e.find('rest') is not None
        events.append(dict(on=round(pos, 4), d=d, rest=rest, pitches=[] if rest else [pitch_of(e)], notes=[e],
                           tup=e.find('time-modification') is not None,
                           tied=e.find('tie') is not None or e.find('notations/tied') is not None))
        pos += d
    return events


def set_len(note, dur_div, type_, dots):
    note.find('duration').text = str(dur_div)
    t = note.find('type')
    t.text = type_
    for d in note.findall('dot'):
        note.remove(d)
    at = list(note).index(t) + 1
    for _ in range(dots):
        note.insert(at, ET.Element('dot'))


def make_rests(template, first, left, div):
    """New rest elements covering `left` quarters, copied from the rest `template`."""
    out = []
    while left > EPS:
        for q, type_, dots in REST_SIZES:
            if q <= left + EPS:
                r = copy.deepcopy(template)
                if 'measure' in r.find('rest').attrib:
                    del r.find('rest').attrib['measure']
                set_len(r, int(round(q * div)), type_, dots)
                out.append(r)
                left -= q
                break
    return out


def process_score(root):
    """Apply the rule in place. Returns (changes, skipped counts)."""
    parts = root.findall('part')
    changes, skipped = [], {'held_improv': 0, 'tuplet': 0, 'inner_match': 0, 'tied': 0, 'odd_bar': 0}
    if len(parts) < 2:
        return changes, skipped      # P1 is the benchmark; every other part (one per take) is checked against it, bar for bar
    p1 = parts[0]
    for p2 in parts[1:]:
        div1 = div2 = None
        for idx, (m1, m2) in enumerate(zip(p1.findall('measure'), p2.findall('measure'))):
            for m, which in ((m1, 1), (m2, 2)):
                a = m.find('attributes')
                if a is not None and a.find('divisions') is not None:
                    if which == 1:
                        div1 = int(a.findtext('divisions'))
                    else:
                        div2 = int(a.findtext('divisions'))
            ev1, ev2 = measure_events(m1, div1), measure_events(m2, div2)
            if ev1 is None or ev2 is None:
                skipped['odd_bar'] += 1
                continue
            melody = {e['on']: e for e in ev1 if not e['rest']}
            i = 0
            while i < len(ev2):
                e = ev2[i]
                i += 1
                if e['rest'] or e['on'] not in melody:
                    continue
                mel = melody[e['on']]
                if e['d'] >= mel['d'] - EPS:
                    continue
                nxt = ev2[i] if i < len(ev2) else None
                if nxt is None or not nxt['rest']:
                    continue
                run = []
                j = i
                while j < len(ev2) and ev2[j]['rest']:
                    run.append(ev2[j])
                    j += 1
                rest_len = sum(r['d'] for r in run)
                if (e['tup'] or mel['tup'] or any(r['tup'] for r in run)
                        or not all(is_binary(x) for x in (e['d'], mel['d'], rest_len))):
                    skipped['tuplet'] += 1
                    continue
                top, mtop = max(e['pitches']), mel['pitches'][0]
                if top != mtop and top % 12 != mtop % 12:
                    if mtop in e['pitches']:
                        skipped['inner_match'] += 1
                    continue
                shortfall = mel['d'] - e['d']
                if rest_len < shortfall - EPS:
                    skipped['held_improv'] += 1
                    continue
                if e['tied']:
                    skipped['tied'] += 1
                    continue
                src = mel['notes'][0]
                type_, dots = src.findtext('type'), len(src.findall('dot'))
                if type_ is None:
                    continue
                for n in e['notes']:
                    set_len(n, int(round(mel['d'] * div2)), type_, dots)
                first = list(m2).index(run[0]['notes'][0])
                template = run[0]['notes'][0]
                for r in run:
                    m2.remove(r['notes'][0])
                for k, r in enumerate(make_rests(template, first, rest_len - shortfall, div2)):
                    m2.insert(first + k, r)
                changes.append(dict(part=p2.get('id'), bar=idx + 1, on=e['on'], was=e['d'], now=mel['d'], rest_was=rest_len,
                                    rest_now=rest_len - shortfall))
    return changes, skipped


def write_copy(src, root, member, dst):
    xml = ET.tostring(root, encoding='unicode')
    data = ('<?xml version="1.0" encoding="UTF-8"?>\n' + DOCTYPE + xml + '\n').encode('utf-8')
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, 'w', zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            zout.writestr(item, data if item.filename == member else zin.read(item.filename))


def candidates(folder):
    """every .mxl in folder and folder/_best, minus those with a hand-corrected .mscz beside them."""
    found, left_out = [], []
    for d in (folder, folder / '_best'):
        for f in sorted(d.glob('*.mxl')):
            (left_out if f.with_suffix('.mscz').exists() else found).append(f)
    return found, left_out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--apply', action='store_true', help='write the copies (default: dry run)')
    ap.add_argument('--transcripts', type=Path, default=paths.CLEAN_THE_PLAY_TRANSCRIPTS)
    ap.add_argument('--out', type=Path, default=None, help='default: <transcripts>/_corrected')
    a = ap.parse_args()
    out = a.out or a.transcripts / '_corrected'
    files, left_out = candidates(a.transcripts)
    lines = ['# extend_notes report', '',
             f'{len(files)} transcriptions scanned; {len(left_out)} left out because a hand-corrected .mscz sits beside them: '
             + ', '.join(f.name for f in left_out), '',
             '| file | extended | skipped: held/improvised | skipped: tuplet | skipped: inner match | skipped: tied |',
             '|---|---|---|---|---|---|']
    total = 0
    for f in files:
        member, root = read_score(f)
        changes, sk = process_score(root)
        total += len(changes)
        lines.append(f"| {f.name} | {len(changes)} | {sk['held_improv']} | {sk['tuplet']} | {sk['inner_match']} | {sk['tied']} |")
        if a.apply and changes:
            out.mkdir(parents=True, exist_ok=True)
            write_copy(f, root, member, out / f.name)
    lines += ['', f'Total chords extended: {total}.']
    print('\n'.join(lines))
    if a.apply:
        out.mkdir(parents=True, exist_ok=True)
        (out / 'extend_notes_report.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
        print(f'\nWrote copies to {out} (files with nothing to change are not copied).')
    else:
        print('\nDry run: nothing written. Add --apply to write the copies.')


if __name__ == '__main__':
    main()
