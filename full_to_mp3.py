#!/usr/bin/env python3
"""MP3 of each "<song> full.mxl" with the Unique staves left out: the benchmark (Tenor Saxophone; Alto when its melody goes above the tenor's
range; Soprano when it goes above the alto's) plus Common and Rare (Grand Piano). A benchmark with no tempo marking at the start plays at quarter = 80.

Usage: python3 full_to_mp3.py [SONG ...] [--src DIR] [--out DIR] [--force]
Default: every "* full.mxl" in _full_takes (--src) -> "<song> full.mp3" in the iCloud "_full plays" folder (paths.CLEAN_THE_PLAY_FULL_AUDIO).
Existing MP3s are skipped unless --force. The source .mxl files are only read.

How: a copy of each full file is made with the Unique staves removed, the benchmark part set to Tenor (MusicXML instrument sound + midi
program 67), Alto (66) or Soprano (65) Saxophone, and a quarter = 80 tempo added to bar 1 when it has none (the benchmark files themselves are never touched), converted to a temporary .mscz (one MuseScore launch), every part is given its Muse Sound in the
.mscz's audiosettings.json (MuseScore's command line otherwise plays imports with its built-in soundfont), and the .mscz files
are exported to MP3 (one launch). The saxophone and piano are both Muse Sounds (sound ids copied from the user's benchmark .mscz files: soprano 129, alto 130, tenor 131, grand piano 167). Melodies above the soprano's range are still played (and listed). Needs MuseScore 4 with the Muse Sounds Grand Piano installed.

Project: Clean the Play
Status: active
Needs: MuseScore 4 (/Applications/MuseScore 4.app); stdlib only
"""
import json
import os
import re
import shutil
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import paths  # noqa: E402
import mxl_to_mp3 as M  # noqa: E402

CONT = ('<?xml version="1.0" encoding="UTF-8"?>\n<container>\n  <rootfiles>\n'
        '    <rootfile full-path="{n}.musicxml" media-type="application/vnd.recordare.musicxml+xml"/>\n  </rootfiles>\n</container>\n')
STEP = {'C': 0, 'D': 2, 'E': 4, 'F': 5, 'G': 7, 'A': 9, 'B': 11}
TENOR = (44, 76)                     # concert pitch range of a tenor sax (Ab2 to E5)
ALTO = (49, 80)                      # and of an alto sax (Db3 to Ab5)
SOPRANO = (56, 88)                   # and of a soprano sax (Ab3 to E6)
DEFAULT_BPM = 80                     # quarter notes per minute for a benchmark with no tempo marking at the start


def prep(src, dst):
    """Write a copy of a full .mxl without its Unique staves, the benchmark part as a Tenor Saxophone (an Alto above the tenor's range,
    a Soprano above the alto's) and quarter = 80 in bar 1 if it has no tempo there. Returns dict(lo, hi, sax, tempo_added)."""
    z = zipfile.ZipFile(src)
    name = next(n for n in z.namelist() if n.endswith('.musicxml'))
    raw = z.read(name).decode('utf-8')
    head = raw[:raw.index('<score-partwise')]
    root = ET.fromstring(raw[raw.index('<score-partwise'):])
    pl = root.find('part-list')
    drop = {sp.get('id') for sp in pl.findall('score-part') if (sp.findtext('part-name') or '').startswith('Unique')}
    for sp in list(pl.findall('score-part')):
        if sp.get('id') in drop:
            pl.remove(sp)
    for p in list(root.findall('part')):
        if p.get('id') in drop:
            root.remove(p)
    pitches = []
    bench = root.find('part')
    for n in bench.iter('note'):
        pe = n.find('pitch')
        if pe is not None:
            pitches.append(12 * (int(pe.findtext('octave')) + 1) + STEP[pe.findtext('step')] + int(pe.findtext('alter') or 0))
    lo, hi = (min(pitches), max(pitches)) if pitches else (None, None)
    if hi is not None and hi > ALTO[1]:
        sax, sound, prog = 'Soprano', 'soprano', '65'
    elif hi is not None and hi > TENOR[1]:
        sax, sound, prog = 'Alto', 'alto', '66'
    else:
        sax, sound, prog = 'Tenor', 'tenor', '67'
    sp = pl.find('score-part')                    # P1: the benchmark
    for c in list(sp):
        if c.tag != 'part-name':
            sp.remove(c)
    sp.find('part-name').text = f'{sax} Saxophone'
    iid = f"{sp.get('id')}-I1"
    si = ET.SubElement(sp, 'score-instrument')
    si.set('id', iid)
    ET.SubElement(si, 'instrument-name').text = f'{sax} Saxophone'
    ET.SubElement(si, 'instrument-sound').text = f'wind.reed.saxophone.{sound}'
    mi = ET.SubElement(sp, 'midi-instrument')
    mi.set('id', iid)
    ET.SubElement(mi, 'midi-channel').text = '1'
    ET.SubElement(mi, 'midi-program').text = prog
    m1 = bench.find('measure')
    has_tempo = m1.find('.//metronome') is not None or any(s.get('tempo') for s in m1.iter('sound'))
    if not has_tempo:
        d = ET.Element('direction')
        d.set('placement', 'above')
        mt = ET.SubElement(ET.SubElement(d, 'direction-type'), 'metronome')
        ET.SubElement(mt, 'beat-unit').text = 'quarter'
        ET.SubElement(mt, 'per-minute').text = str(DEFAULT_BPM)
        ET.SubElement(d, 'sound').set('tempo', str(DEFAULT_BPM))
        at = m1.find('attributes')
        m1.insert(list(m1).index(at) + 1 if at is not None else 0, d)
    ET.indent(root, space='  ')
    stem = os.path.splitext(os.path.basename(dst))[0]
    with tempfile.TemporaryDirectory() as t:
        x = os.path.join(t, stem + '.musicxml')
        with open(x, 'w', encoding='utf-8') as f:
            f.write(head + ET.tostring(root, encoding='unicode') + '\n')
        with zipfile.ZipFile(dst, 'w', zipfile.ZIP_DEFLATED) as o:
            o.writestr('META-INF/container.xml', CONT.format(n=stem))
            o.write(x, stem + '.musicxml')
    return dict(lo=lo, hi=hi, sax=sax, tempo_added=not has_tempo)


def muse_sax(name, uid, setup):
    """audiosettings 'in' entry for a Muse Sounds saxophone (ids read from the user's own benchmark .mscz files)."""
    return {'resourceMeta': {'attributes': {'museCategory': 'Muse Woodwinds', 'museName': name, 'musePack': 'Muse Woodwinds',
                                            'museUID': uid, 'museVendorName': 'Muse', 'playbackSetupData': setup},
                             'hasNativeEditorSupport': False, 'id': uid, 'type': 'muse_sampler_sound_pack', 'vendor': 'MuseSounds'},
            'unitConfiguration': {}}


MUSE_SOUND = {'grand-piano': M.MUSE_GRAND_PIANO,
              'soprano-saxophone': muse_sax('Soprano Sax', '129', 'winds.saxophone.soprano'),
              'alto-saxophone': muse_sax('Alto Sax', '130', 'winds.saxophone.alto'),
              'tenor-saxophone': muse_sax('Tenor Sax', '131', 'winds.saxophone.tenor')}


def set_sounds(mscz):
    """Give the parts of a .mscz (our temporary file) their Muse Sounds: Grand Piano, and the benchmark's Tenor/Alto/Soprano Sax."""
    with zipfile.ZipFile(mscz) as z:
        items = [(i, z.read(i.filename)) for i in z.infolist()]
    mscx = next(d for i, d in items if i.filename.endswith('.mscx')).decode('utf-8')
    parts = M.part_instruments(mscx)
    tracks = [{'in': MUSE_SOUND[iid], 'instrumentId': iid, 'partId': pid,
               'out': {'auxSends': [{'active': True, 'signalAmount': 0.15}, {'active': True, 'signalAmount': 0.3}],
                       'balance': 0, 'fxChain': {}, 'volumeDb': 0}} for pid, iid in parts.items() if iid in MUSE_SOUND]
    settings = json.dumps({'activeSoundProfile': 'MuseSounds', 'aux': [], 'master': {'balance': 0, 'fxChain': {}, 'volumeDb': 0},
                           'tracks': tracks}, indent=1).encode('utf-8')
    with zipfile.ZipFile(mscz, 'w', zipfile.ZIP_DEFLATED) as z:
        for i, d in items:
            z.writestr(i.filename, settings if i.filename == 'audiosettings.json' else d)
    return len(tracks)


def main():
    args = sys.argv[1:]
    force = '--force' in args
    if force:
        args.remove('--force')
    opt = {'--src': str(paths.CLEAN_THE_PLAY / '_full_takes'), '--out': str(paths.CLEAN_THE_PLAY_FULL_AUDIO)}
    for o in list(opt):
        if o in args:
            k = args.index(o)
            opt[o] = args[k + 1] if k + 1 < len(args) else sys.exit(f"{o} needs a value")
            del args[k:k + 2]
    src, out = Path(opt['--src']), Path(opt['--out'])
    files = sorted(src.glob('* full.mxl'))
    if args:
        files = [f for f in files if f.name[:-len(' full.mxl')] in args]
    todo = [f for f in files if force or not (out / (f.stem + '.mp3')).exists()]
    print(f"{len(files)} full file(s); {len(todo)} to export; skipped (MP3 exists): {len(files) - len(todo)}")
    if not todo:
        return
    out.mkdir(parents=True, exist_ok=True)
    flagged, n_sax, n_tempo = [], {}, 0
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        jobs1 = []
        for i, f in enumerate(todo):
            info = prep(f, tmp / f"{i}.mxl")
            n_sax[info['sax']] = n_sax.get(info['sax'], 0) + 1
            n_tempo += info['tempo_added']
            rng = {'Alto': ALTO, 'Soprano': SOPRANO}.get(info['sax'], TENOR)
            if info['lo'] is not None and (info['lo'] < rng[0] or info['hi'] > rng[1]):
                flagged.append(f"{f.stem}: benchmark runs {info['lo']}-{info['hi']}, outside the {info['sax'].lower()} sax's concert range {rng[0]}-{rng[1]}")
            jobs1.append((tmp / f"{i}.mxl", tmp / f"{i}.mscz"))
        M.run_jobs(jobs1, tmp / 'jobs1.json')
        jobs2, made = [], []
        for i, f in enumerate(todo):
            mscz = tmp / f"{i}.mscz"
            if not mscz.exists():
                print(f"  not converted: {f.name}")
                continue
            set_sounds(mscz)
            jobs2.append((mscz, tmp / f"{i}.mp3"))
            made.append((i, f))
        M.run_jobs(jobs2, tmp / 'jobs2.json')
        done = 0
        for i, f in made:
            mp3 = tmp / f"{i}.mp3"
            if mp3.exists() and mp3.stat().st_size > 0:
                shutil.copyfile(mp3, out / (f.stem + '.mp3'))
                done += 1
            else:
                print(f"  no MP3 made: {f.name}")
    print(f"{done} MP3(s) written to {out}; {', '.join(f'{v} {k.lower()}' for k, v in sorted(n_sax.items()))}; quarter = {DEFAULT_BPM} added to {n_tempo}")
    for x in flagged:
        print("  note:", x)


if __name__ == '__main__':
    main()
