"""MuseScore 4 helpers shared by the audio export: run a job file, and write Muse Sounds into a .mscz's audiosettings.json.

MuseScore's command line plays an imported .mxl with its default soundfont, because the part sounds live in a score's
audiosettings.json, which only a .mscz carries. So the export converts each .mxl to a temporary .mscz (one launch, job file `-j`),
writes the Muse Sounds settings into it, then exports the .mscz to MP3 (a second launch). full_to_mp3.py does exactly that. Needs
MuseScore 4 with the Muse Sounds packs installed (Muse Hub); without them MuseScore falls back to its soundfont.
"""
import json
import subprocess
import zipfile
from pathlib import Path

from . import paths

MSCORE = Path(paths.musescore_path())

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
