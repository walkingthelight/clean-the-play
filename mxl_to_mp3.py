#!/usr/bin/env python3
"""
NEEDS ADAPTATION (2026-11-28): Clean the Play now writes a STACK, not a linear take-after-take score: part P1 is the benchmark once, then
one single-treble-staff part per take ("Take N") and "Scrap N" parts, all bar for bar with the benchmark; no take-marker bars. It sets the Grand Piano on two parts and plays all parts together; a stack would play every take at once. Decide whether to export one take at a time (mute the others) and set the sound on every part.
Adapt this script before it is next used.
Export a folder of MusicXML (.mxl) files to MP3 with MuseScore 4, in two single-launch batches, with both parts played by
the Muse Sounds "Grand Piano".

Inputs: *.mxl directly in SRC (not subfolders). Outputs: <name>.mp3 in OUT (default SRC/mp3_muse); existing MP3s are skipped
(use --force to redo). Usage: python3 mxl_to_mp3.py SRC [--out DIR] [--force]

Why two passes: MuseScore's command line plays an imported .mxl with its default sounds, so the part sounds are set in the
score's audiosettings.json, which only a .mscz carries. Pass 1 converts every .mxl to a temporary .mscz (one MuseScore launch,
job file `-j`); this script then writes the Muse Sounds Grand Piano into each .mscz's audiosettings.json for both parts
(the benchmark melody would otherwise use the "MS Basic" soundfont); pass 2 exports the .mscz files to MP3 (one launch). The
source .mxl files are only read. Needs MuseScore 4 with the Muse Sounds Grand Piano installed (Muse Hub); without it MuseScore
falls back to its soundfont and the audio is not what this script promises.

Project: Clean the Play (melody-anchored MIDI transcription)
Status: active
Needs: MuseScore 4 (/Applications/MuseScore 4.app) with Muse Sounds; stdlib only
"""
import argparse
import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

MSCORE = Path('/Applications/MuseScore 4.app/Contents/MacOS/mscore')

MUSE_GRAND_PIANO = {   # as MuseScore 4 saves it in a score that uses Muse Sounds "Grand Piano"
    'resourceMeta': {
        'attributes': {'museCategory': 'Muse Keys', 'museName': 'Grand Piano', 'musePack': 'Muse Keys', 'museUID': '167',
                       'museVendorName': 'Muse', 'playbackSetupData': 'keyboards.piano'},
        'hasNativeEditorSupport': False, 'id': '167', 'type': 'muse_sampler_sound_pack', 'vendor': 'MuseSounds'},
    'unitConfiguration': {},
}


def audiosettings(instrument_ids):
    """audiosettings.json text with every part on the Muse Grand Piano. instrument_ids: {part id: instrument id}."""
    tracks = [{'in': MUSE_GRAND_PIANO, 'instrumentId': iid, 'partId': pid,
               'out': {'auxSends': [{'active': True, 'signalAmount': 0.15}, {'active': True, 'signalAmount': 0.3}],
                       'balance': 0, 'fxChain': {}, 'volumeDb': 0}} for pid, iid in instrument_ids.items()]
    return json.dumps({'activeSoundProfile': 'MuseSounds', 'aux': [], 'master': {'balance': 0, 'fxChain': {}, 'volumeDb': 0},
                       'tracks': tracks}, indent=1)


def part_instruments(mscx_text):
    """{part id: instrument id} read from the score XML (Part id=... then its first Instrument id=...)."""
    import re
    out = {}
    for m in re.finditer(r'<Part id="([^"]+)">.*?<Instrument id="([^"]+)"', mscx_text, re.S):
        out[m.group(1)] = m.group(2)
    return out


def set_sound(mscz):
    """Rewrite audiosettings.json inside a .mscz (in place; it is our temporary file)."""
    with zipfile.ZipFile(mscz) as z:
        items = [(i, z.read(i.filename)) for i in z.infolist()]
    mscx = next(d for i, d in items if i.filename.endswith('.mscx')).decode('utf-8')
    settings = audiosettings(part_instruments(mscx)).encode('utf-8')
    with zipfile.ZipFile(mscz, 'w', zipfile.ZIP_DEFLATED) as z:
        for i, d in items:
            z.writestr(i.filename, settings if i.filename == 'audiosettings.json' else d)


def run_jobs(jobs, job_file):
    job_file.write_text(json.dumps([{'in': str(a), 'out': str(b)} for a, b in jobs]))
    subprocess.run([str(MSCORE), '-j', str(job_file)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('src', type=Path)
    ap.add_argument('--out', type=Path, default=None, help='default: SRC/mp3_muse')
    ap.add_argument('--force', action='store_true', help='redo MP3s that already exist')
    a = ap.parse_args()
    out = a.out or a.src / 'mp3_muse'
    out.mkdir(parents=True, exist_ok=True)
    todo = [f for f in sorted(a.src.glob('*.mxl')) if a.force or not (out / (f.stem + '.mp3')).exists()]
    if not todo:
        print('Nothing to do.')
        return
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        run_jobs([(f, tmp / (f.stem + '.mscz')) for f in todo], tmp / 'pass1.json')
        made = [tmp / (f.stem + '.mscz') for f in todo if (tmp / (f.stem + '.mscz')).exists()]
        for m in made:
            set_sound(m)
        run_jobs([(m, out / (m.stem + '.mp3')) for m in made], tmp / 'pass2.json')
    failed = [f.name for f in todo if not (out / (f.stem + '.mp3')).exists()]
    print(f'{len(todo) - len(failed)} of {len(todo)} MP3s written to {out}')
    if failed:
        print('FAILED:', ', '.join(failed))
        sys.exit(1)


if __name__ == '__main__':
    main()
