#!/usr/bin/env python3
"""Turn each benchmark into a saxophone, in the benchmark file itself.

Usage: python3 -m clean_the_play.sax_benchmarks [SONG ...] [--list] [--closest] [--dir DIR]
Default: every .mscz and .mxl in paths.CLEAN_THE_PLAY_BENCHMARKS. SONG is a benchmark's song name ('be-my-love'). --list changes nothing.

The first of alto, tenor, baritone and soprano sax (full_to_mp3.SAXES) that has every melody note in its range at sounding pitch is written into
the file: the first part's name and instrument, and in a .mscz its Muse Sound too (an .mxl cannot hold one). The notes, clefs, lyrics and
every other part stay as they are. The sax is written at concert pitch (no transposition), because the plays and the Piano part are read
against the benchmark at the pitch it sounds.

Every benchmark is also marked mf at the start of its melody (full_takes.MELODY_DYNAMIC), unless its first bar has a dynamic already.

Left on its own instrument and reported: a melody that fits none of them (--closest puts it on the one with the fewest notes out of range), and a
benchmark on two staves, where the instrument would also take over the left hand.
"""
import json
import os
import re
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from . import full_to_mp3 as F
from . import musescore as M
from . import mxl_io
from . import paths
from .full_takes import MELODY_DYNAMIC
from .ledger import song_key

VELOCITY = {'mp': 64, 'mf': 80, 'f': 96}      # as MuseScore writes them in a <Dynamic>

# key: (MuseScore instrument id, short name, lowest and highest playable, MusicXML/MuseScore sound id is INSTRUMENTS[key][2])
MSCX = {'alto': ('alto-saxophone', 'A. Sax.', 49, 92), 'tenor': ('tenor-saxophone', 'T. Sax.', 44, 87),
        'baritone': ('baritone-saxophone', 'Bar. Sax.', 36, 80), 'soprano': ('soprano-saxophone', 'S. Sax.', 56, 99)}


def melody_pitches(root):
    """Sounding pitches of the first part's top staff (a rolled benchmark is fine here: only the range matters)."""
    part = ET.fromstring(ET.tostring(root.find('part')))
    for m in part.findall('measure'):
        for n in m.findall('note'):
            if (n.findtext('staff') or '1') != '1':
                m.remove(n)
    return F.sounding_pitches(part)


def choose(root, closest=False):
    """(sax key or None, why not) for a benchmark's score element."""
    part = root.find('part')
    if part.find('.//transpose') is not None:
        return None, 'its first part is a transposing instrument'
    if int(part.findtext('.//staves') or 1) > 1:
        return None, 'it is on two staves'
    ps = melody_pitches(root)
    key = F.pick_sax(ps)
    out = F.n_outside(ps, key)
    if out and not closest:
        return None, (f"notes {min(ps)}-{max(ps)} fit no sax; " + ', '.join(f"{k} {F.n_outside(ps, k)} out" for k in F.SAXES) + f" of {len(ps)}")
    return key, ''


def _sax_instrument(old, key):
    """The <Instrument> block for a sax, keeping the old block's articulations."""
    iid, short, lo, hi = MSCX[key]
    label, (alo, ahi), sound, prog = F.INSTRUMENTS[key][:4]
    keep = ''.join('        ' + a + '\n' for a in re.findall(r'<Articulation\b.*?</Articulation>', old, re.S))
    return (f'<Instrument id="{iid}">\n        <longName>{label}</longName>\n        <shortName>{short}</shortName>\n'
            f'        <trackName>{label}</trackName>\n        <minPitchP>{lo}</minPitchP>\n        <maxPitchP>{hi}</maxPitchP>\n'
            f'        <minPitchA>{alo}</minPitchA>\n        <maxPitchA>{ahi}</maxPitchA>\n        <instrumentId>{sound}</instrumentId>\n{keep}'
            f'        <Channel>\n          <program value="{prog - 1}"/>\n          <synti>Fluid</synti>\n          </Channel>\n        </Instrument>')


def sax_mscx(text, key):
    """The score XML with its first part on the sax. Returns (text, part id)."""
    m = re.search(r'<Part id="([^"]+)">.*?</Part>', text, re.S)
    part = m.group(0)
    old = re.search(r'<Instrument id=.*?</Instrument>', part, re.S)
    head = re.sub(r'<trackName>[^<]*</trackName>', f'<trackName>{F.INSTRUMENTS[key][0]}</trackName>', part[:old.start()])
    return text[:m.start()] + head + _sax_instrument(old.group(0), key) + part[old.end():] + text[m.end():], m.group(1)


def sax_settings(text, pid, key):
    """audiosettings.json with part `pid` on the sax's Muse Sound; every other track and mixer setting is kept."""
    s = json.loads(text or '{}')
    tracks = s.setdefault('tracks', [])
    track = next((t for t in tracks if str(t.get('partId')) == pid and t.get('instrumentId') != 'metronome'), None)
    if track is None:
        track = {'partId': pid, 'out': {'auxSends': [{'active': True, 'signalAmount': 0.15}, {'active': True, 'signalAmount': 0.3}],
                                        'balance': 0, 'fxChain': {}, 'volumeDb': 0}}
        tracks.append(track)
    track.update({'in': F.muse_entry(key), 'instrumentId': MSCX[key][0]})
    s['activeSoundProfile'] = 'MuseSounds'
    s.setdefault('aux', [])
    s.setdefault('master', {'balance': 0, 'fxChain': {}, 'volumeDb': 0})
    return json.dumps(s, indent=4)


def convert_mscz(path, key):
    with zipfile.ZipFile(path) as z:
        items = {i.filename: z.read(i.filename) for i in z.infolist()}
    name = next(n for n in items if n.endswith('.mscx') and '/' not in n)
    text, pid = sax_mscx(items[name].decode('utf-8'), key)
    items[name] = text.encode('utf-8')
    items['audiosettings.json'] = sax_settings(items.get('audiosettings.json', b'').decode('utf-8'), pid, key).encode('utf-8')
    tmp = f"{path}.tmp"
    with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED) as z:
        for n, d in items.items():
            z.writestr(n, d)
    os.replace(tmp, path)


def convert_mxl(path, key):
    member, raw = mxl_io.read_member(path)
    raw = raw.decode('utf-8')
    head = raw[:raw.index('<score-partwise')]
    root = ET.fromstring(raw[raw.index('<score-partwise'):])
    sp = root.find('part-list/score-part')
    F.set_instrument(sp, key, 1)
    ab = ET.Element('part-abbreviation')
    ab.text = MSCX[key][1]
    sp.insert(1, ab)
    tmp = f"{path}.tmp"
    mxl_io.rewrite_member(path, tmp, member, (head + ET.tostring(root, encoding='unicode') + '\n').encode('utf-8'))
    os.replace(tmp, path)


def mark_mscx(text, mark=MELODY_DYNAMIC):
    """The score XML with a dynamic at the start of its first staff; None when that staff's first bar already has one."""
    bar = re.search(r'<Staff id="1">\s*(?:<(?:VBox|HBox|TBox|FBox)\b.*?</(?:VBox|HBox|TBox|FBox)>\s*)*<Measure\b.*?</Measure>', text[text.rindex('</Part>'):], re.S)
    if bar is None or '<Dynamic>' in bar.group(0):
        return None
    note = re.search(r'\n[ \t]*<(?:Chord|Rest|Beam|Tuplet|Tempo|Harmony|location)\b', bar.group(0))
    if note is None:
        return None
    at = text.rindex('</Part>') + bar.start() + note.start()
    return (text[:at] + f'\n          <Dynamic>\n            <subtype>{mark}</subtype>\n            <velocity>{VELOCITY[mark]}</velocity>\n            </Dynamic>'
            + text[at:])


def mark_melody(path):
    """Mark a benchmark file's melody mf at the start, in place. Returns False (and writes nothing) when it has a dynamic there already."""
    tmp = f"{path}.tmp"
    if path.suffix.lower() == '.mxl':
        member, raw = mxl_io.read_member(path)
        raw = raw.decode('utf-8')
        k = raw.index('<score-partwise')
        root = ET.fromstring(raw[k:])
        if not mxl_io.mark_dynamic(root.find('part'), MELODY_DYNAMIC):
            return False
        mxl_io.rewrite_member(path, tmp, member, (raw[:k] + ET.tostring(root, encoding='unicode') + '\n').encode('utf-8'))
    else:
        with zipfile.ZipFile(path) as z:
            items = {i.filename: z.read(i.filename) for i in z.infolist()}
        name = next(n for n in items if n.endswith('.mscx') and '/' not in n)
        text = mark_mscx(items[name].decode('utf-8'))
        if text is None:
            return False
        items[name] = text.encode('utf-8')
        with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED) as z:
            for n, d in items.items():
                z.writestr(n, d)
    os.replace(tmp, path)
    return True


def main():
    args = sys.argv[1:]
    folder = Path(paths.CLEAN_THE_PLAY_BENCHMARKS)
    if '--dir' in args:
        k = args.index('--dir')
        folder = Path(args[k + 1]) if k + 1 < len(args) else sys.exit('--dir needs a folder')
        del args[k:k + 2]
    list_only, closest = '--list' in args, '--closest' in args
    songs = {song_key(a) for a in args if a not in ('--list', '--closest')}
    files = sorted(f for f in folder.iterdir() if f.suffix.lower() in ('.mscz', '.mxl') and not f.name.startswith('.'))
    missing = songs - {song_key(f.name) for f in files}
    if missing:
        sys.exit(f"no benchmark for: {', '.join(sorted(missing))}")
    files = [f for f in files if not songs or song_key(f.name) in songs]
    counts, left, marked = {}, [], 0
    with tempfile.TemporaryDirectory() as tmp:
        jobs = [(f, Path(tmp) / f"{i}.mxl") for i, f in enumerate(files) if f.suffix.lower() == '.mscz']
        made = M.msczs_to_mxl(jobs, tmp) if jobs else set()
        readable = {f: m for f, m in jobs if m in made}
        for f in files:
            if not list_only:
                marked += mark_melody(f)
            src = readable.get(f) if f.suffix.lower() == '.mscz' else f
            key, why = choose(mxl_io.read_root(src), closest) if src else (None, 'MuseScore could not read it')
            if key is None:
                left.append(f"{f.name}: {why}")
                continue
            if not list_only:
                (convert_mscz if f.suffix.lower() == '.mscz' else convert_mxl)(f, key)
            counts[key] = counts.get(key, 0) + 1
            print(f"{f.name}: {F.INSTRUMENTS[key][0]}")
    print(f"{'would change' if list_only else 'written'}: " + ', '.join(f"{n} {k}" for k, n in counts.items()))
    if not list_only:
        print(f"marked {MELODY_DYNAMIC} at the start: {marked} of {len(files)} (the others have a dynamic there already)")
    if left:
        print(f"left alone ({len(left)}):\n  " + '\n  '.join(left))


if __name__ == '__main__':
    main()
