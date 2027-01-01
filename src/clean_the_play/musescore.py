"""MuseScore 4 helpers shared by the audio export: run a job file, and write Muse Sounds into a .mscz's audiosettings.json.

MuseScore's command line plays an imported .mxl with its default soundfont, because the part sounds live in a score's
audiosettings.json, which only a .mscz carries. So the export converts each .mxl to a temporary .mscz (one launch, job file `-j`),
writes the Muse Sounds settings into it, then exports the .mscz to MP3 (a second launch). full_to_mp3.py does exactly that. Needs
MuseScore 4 with the Muse Sounds packs installed (Muse Hub); without them MuseScore falls back to its soundfont.
Inside a sandbox that cannot start programs, the work is asked of its runner instead (sandbox_musescore.py).
"""
import json
import shutil
import subprocess
import zipfile
from pathlib import Path

from . import paths, sandbox_musescore

MSCORE = Path(paths.musescore_path())

MUSE_GRAND_PIANO = {   # as MuseScore 4 saves it in a score that uses Muse Sounds "Grand Piano"
    'resourceMeta': {
        'attributes': {'museCategory': 'Muse Keys', 'museName': 'Grand Piano', 'musePack': 'Muse Keys', 'museUID': '167',
                       'museVendorName': 'Muse', 'playbackSetupData': 'keyboards.piano'},
        'hasNativeEditorSupport': False, 'id': '167', 'type': 'muse_sampler_sound_pack', 'vendor': 'MuseSounds'},
    'unitConfiguration': {},
}


def audiosettings(instrument_ids, sounds=None):
    """audiosettings.json text. instrument_ids: {part id: instrument id}; sounds: {part id: its Muse Sound}, the Grand Piano when not given."""
    tracks = [{'in': (sounds or {}).get(pid, MUSE_GRAND_PIANO), 'instrumentId': iid, 'partId': pid,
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


def part_names(mscx_text):
    """{part id: part name} read from the score XML (the part's <trackName>)."""
    import re
    return {m.group(1): m.group(2) for m in re.finditer(r'<Part id="([^"]+)">.*?<trackName>([^<]*)</trackName>', mscx_text, re.S)}


def set_first_program(mscx_text, program):
    """The score XML with the first instrument's backup sound (the program MuseScore plays when its Muse Sound is not there) set to
    `program` (0-based General MIDI). Everything else is left as it is."""
    import re
    first = re.search(r'<Instrument\b[^>]*>.*?</Instrument>', mscx_text, re.S)
    block = re.sub(r'<program value="\d+"', f'<program value="{program}"', first.group(0))
    return mscx_text[:first.start()] + block + mscx_text[first.end():]


def set_score_sounds(mscz, melody_sounds, name='Piano', backup_programs=None):
    """Put a full score on Muse Sounds in its audiosettings.json (in place): the part called `name` on the Grand Piano, the first part (the
    benchmark) on melody_sounds[its instrument id]; every other part keeps MuseScore's default sound. backup_programs {instrument id: program}
    also sets the first part's backup sound, for the computer without Muse Sounds. Returns the part ids that were set."""
    with zipfile.ZipFile(mscz) as z:
        items = [(i, z.read(i.filename)) for i in z.infolist()]
    mscx = next(d for i, d in items if i.filename.endswith('.mscx')).decode('utf-8')
    names, instruments = part_names(mscx), part_instruments(mscx)
    sounds = {pid: MUSE_GRAND_PIANO for pid in instruments if names.get(pid) == name}
    first = next(iter(instruments), None)
    if instruments.get(first) in melody_sounds and first not in sounds:
        sounds[first] = melody_sounds[instruments[first]]
    if not sounds:
        return []
    settings = audiosettings({pid: instruments[pid] for pid in sounds}, sounds).encode('utf-8')
    with zipfile.ZipFile(mscz, 'w', zipfile.ZIP_DEFLATED) as z:
        for i, d in items:
            if i.filename.endswith('.mscx') and instruments.get(first) in (backup_programs or {}):
                d = set_first_program(mscx, backup_programs[instruments[first]]).encode('utf-8')
            z.writestr(i.filename, settings if i.filename == 'audiosettings.json' else d)
    return list(sounds)


def run_jobs(jobs, job_file):
    if sandbox_musescore.box():
        sandbox_musescore.convert(jobs)
        return
    job_file.write_text(json.dumps([{'in': str(a), 'out': str(b)} for a, b in jobs]))
    subprocess.run([str(MSCORE), '-j', str(job_file)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)


STYLE = """<?xml version="1.0" encoding="UTF-8"?>
<museScore version="4.20"><Style>
<lyricsMinDistance>1.6</lyricsMinDistance><lyricsDashMinLength>0.4</lyricsDashMinLength>
<lyricsPosBelow>3</lyricsPosBelow><minNoteDistance>1.4</minNoteDistance></Style></museScore>
"""   # the standard style: lyric spacing and note distance


def reset_beams(mscz):
    """MuseScore's Format > Reset Beams, done on the file (the command line cannot run it): every chord's beam mode goes back to auto
    and the stored beam elements are dropped, so MuseScore beams the score by its time-signature rules when it opens."""
    import re
    with zipfile.ZipFile(mscz) as z:
        items = [(i, z.read(i.filename)) for i in z.infolist()]
    with zipfile.ZipFile(mscz, 'w', zipfile.ZIP_DEFLATED) as z:
        for i, d in items:
            if i.filename.endswith('.mscx'):
                t = d.decode('utf-8')
                t = re.sub(r'[ \t]*<BeamMode>[^<]*</BeamMode>\n?', '', t)
                t = re.sub(r'[ \t]*<Beam>.*?</Beam>\n?', '', t, flags=re.S)
                d = t.encode('utf-8')
            z.writestr(i, d)


def set_style(mscz):
    """Write the standard style's values into a .mscz. MuseScore's command line takes them with -S; a sandbox's request has
    no place for a style file."""
    import re
    wanted = re.findall(r'<(\w+)>([^<]*)</\1>', STYLE)
    with zipfile.ZipFile(mscz) as z:
        items = [(i, z.read(i.filename)) for i in z.infolist()]
    with zipfile.ZipFile(mscz, 'w', zipfile.ZIP_DEFLATED) as z:
        for i, d in items:
            if i.filename.endswith('score_style.mss'):
                t = d.decode('utf-8')
                for tag, value in wanted:
                    new = f'<{tag}>{value}</{tag}>'
                    t, found = re.subn(f'<{tag}>[^<]*</{tag}>', new, t)
                    if not found:
                        t = t.replace('</Style>', new + '\n</Style>')
                d = t.encode('utf-8')
            z.writestr(i, d)
        if not any(i.filename.endswith('score_style.mss') for i, _ in items):
            z.writestr('score_style.mss', STYLE)


def _convert(jobs, tmp, style=False):
    """Convert [(source, target)] with MuseScore. Starting MuseScore takes far longer than a conversion, so they all go in one launch; a file that
    launch did not make (one bad score can stop the rest) gets a launch of its own. Each result is made in a folder of its own in
    tmp, under the target's name (MuseScore names the score inside a .mscz after the file), and moved into place, so a target that
    could not be made keeps its old file. Returns the set of targets made."""
    tmp = Path(tmp)
    extra = []
    if style:
        (tmp / 'standard.mss').write_text(STYLE, encoding='utf-8')
        extra = ['-S', str(tmp / 'standard.mss')]
    todo = [(Path(a), Path(b), tmp / f"converted{i}" / Path(b).name) for i, (a, b) in enumerate(jobs)]
    for _, _, made in todo:
        made.parent.mkdir(exist_ok=True)
        made.unlink(missing_ok=True)
    if sandbox_musescore.box():
        for made in sandbox_musescore.convert([(a, made) for a, _, made in todo]):
            if style:
                set_style(made)
    else:
        if len(todo) > 1:
            job_file = tmp / 'convert.json'
            job_file.write_text(json.dumps([{'in': str(a), 'out': str(made)} for a, _, made in todo]))
            subprocess.run([str(MSCORE), '-f', *extra, '-j', str(job_file)], capture_output=True)
        for a, _, made in todo:
            if not made.exists():
                subprocess.run([str(MSCORE), '-f', *extra, '-o', str(made), str(a)], capture_output=True)
    done = set()
    for _, b, made in todo:
        if made.exists():
            if b.suffix == '.mscz':
                reset_beams(made)
            shutil.move(made, b)
            done.add(b)
    return done


def mxls_to_mscz(jobs, tmp):
    """Convert [(.mxl, .mscz)] in the standard style with beams reset. tmp: a scratch folder. Returns the set of .mscz paths made."""
    return _convert(jobs, tmp, style=True)


def msczs_to_mxl(jobs, tmp):
    """Export [(.mscz, .mxl)] (scratch copies for the stages that read MusicXML). Returns the set of .mxl paths made."""
    return _convert(jobs, tmp)
