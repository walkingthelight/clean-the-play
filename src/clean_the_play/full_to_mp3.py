#!/usr/bin/env python3
"""MP3 of each "<song> full.mscz" with the Unique staves left out, played by Muse Sounds instruments.

Usage: python3 -m clean_the_play.full_to_mp3 [SONG ...] [--piano] [--benchmark INSTRUMENT] [--quartet NAME] [--src DIR] [--out DIR] [--force]
Default: every "* full.mscz" in _full_takes (--src) -> "<song> full.mp3" in the audio folder (paths.CLEAN_THE_PLAY_FULL_AUDIO).
An MP3 is skipped when it exists and is newer than its "full.mscz" (a score rewritten with the same music keeps its date, see
mxl_io.pack), so only songs whose music changed are rendered again; --force renders them all. Changing a song's family in the
assignment file does not change its MP3's date: name the song with --force. The source .mxl files are only read.

--piano: instead, one MP3 of just the Piano part (the grand staff) as a Muse grand piano, "<song> full piano.mp3" in the audio folder's sibling
"_full plays Piano" (paths.CLEAN_THE_PLAY_FULL_AUDIO + " Piano"). The ordinary MP3s are never touched. Without --piano a version 1 file's Piano part is left out (it doubles Common and Rare); a version 2 file's Piano part is what plays.

Two modes
- Default: the Piano part (Common and Rare, version 2) or the Common and Rare staves (version 1) are the Muse Sounds Grand Piano. The
  benchmark plays on the instrument its own file has (flute, oboe, ...), whatever its range, unless that is a voice or an alto, soprano or
  tenor sax: then it plays on the first of alto, soprano and tenor sax that has every note in its range at sounding pitch, or, when none
  has, on the one with the fewest notes out of range (reported). The melody is never transposed. --benchmark INSTRUMENT (a key of
  INSTRUMENTS, e.g. alto) overrides all of this. A benchmark with no tempo at the start plays at quarter = 80.
- --quartet NAME (one of QUARTETS, e.g. satb-sax, ttbb-brass; `--quartet list` prints them). Family names pick the default quartet of a
  family: `sax` = satb-sax, or ssaa-sax-brass (euphonium for the baritone) when satb-sax leaves notes out of range; `winds` = ssaa-woodwind;
  `strings` = satb-strings; `brass` = ttbb-brass. `--quartet auto` reads each song's family from quartet_assignment.csv
  (paths.CLEAN_THE_PLAY_QUARTET_ASSIGNMENT: columns song, family, ...) and writes "<song> full.mp3"; songs with no family there are skipped.: the three lines (benchmark, Common, Rare) are
  played by three instruments of a quartet taken from the SATB / SSAA / TTBB instrument cheat sheets. A quartet is an ordered list of
  slots, highest to lowest. Each line, in that order, takes the first unused slot whose instrument can play every note of the line (the
  range table INSTRUMENTS, concert pitch). The last line (Rare) may be dropped an octave to fit; the others never are. A line that fits
  nothing takes the free slot with the fewest notes out of range (the last line also tries the octave drop), and is reported. Output: "<song> full <quartet>.mp3".

How: a copy of each full file is made with the Unique staves removed, the instruments set (MusicXML instrument sound + midi program) and
a quarter = 80 tempo added to bar 1 when it has none (the benchmark files themselves are never touched), converted to a temporary .mscz
(one MuseScore launch); every part is given its Muse Sound in the .mscz's audiosettings.json (MuseScore's command line otherwise plays
imports with its built-in soundfont); the .mscz files are exported to MP3 (one launch). Sound ids (museUID) are copied from the user's
own .mscz scores. Needs MuseScore 4 with the Muse Sounds installed.
"""
import copy
import csv
import json
import os
import re
import shutil
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from . import paths
from . import musescore as M
from . import mxl_io
from .music_core import midi_of

DEFAULT_BPM = 80                     # quarter notes per minute for a benchmark with no tempo marking at the start

# key: (label, (lowest, highest) concert MIDI pitch, MusicXML instrument-sound, GM program 1-based, Muse category, Muse name, museUID, playbackSetupData)
INSTRUMENTS = {
    'soprano': ('Soprano Saxophone', (56, 88), 'wind.reed.saxophone.soprano', 65, 'Muse Woodwinds', 'Soprano Sax', '129', 'winds.saxophone.soprano'),
    'alto': ('Alto Saxophone', (49, 80), 'wind.reed.saxophone.alto', 66, 'Muse Woodwinds', 'Alto Sax', '130', 'winds.saxophone.alto'),
    'tenor': ('Tenor Saxophone', (44, 76), 'wind.reed.saxophone.tenor', 67, 'Muse Woodwinds', 'Tenor Sax', '131', 'winds.saxophone.tenor'),
    'baritone': ('Baritone Saxophone', (37, 68), 'wind.reed.saxophone.baritone', 68, 'Muse Woodwinds', 'Baritone Sax', '132', 'winds.saxophone.baritone'),
    'violin': ('Violin', (55, 88), 'strings.violin', 41, 'Muse Strings', 'Violin 1 (Solo)', '103', 'strings.violin.orchestral:primary'),
    'violin2': ('Violin 2', (55, 88), 'strings.violin', 41, 'Muse Strings', 'Violin 2 (Solo)', '104', 'strings.violin.orchestral:secondary'),
    'viola': ('Viola', (48, 81), 'strings.viola', 42, 'Muse Strings', 'Viola (Solo)', '105', 'strings.viola.orchestral'),
    'violas': ('Violas', (48, 81), 'strings.viola', 42, 'Muse Strings', 'Violas', '93', 'strings.viola.orchestral:section'),
    'cello': ('Cello', (36, 76), 'strings.cello', 43, 'Muse Strings', 'Violoncello (Solo)', '106', 'strings.violoncello.orchestral'),
    'bass': ('Double Bass', (28, 55), 'strings.contrabass', 44, 'Muse Strings', 'Contrabasses', '95', 'strings.contrabass.orchestral:section'),
    'flute': ('Flute', (60, 93), 'wind.flutes.flute', 74, 'Muse Woodwinds', 'Flute 1', '118', 'winds.flute.primary'),
    'oboe': ('Oboe', (58, 91), 'wind.reed.oboe', 69, 'Muse Woodwinds', 'Oboe', '124', 'winds.oboe'),
    'english-horn': ('English Horn', (52, 81), 'wind.reed.english-horn', 70, 'Muse Woodwinds', 'English Horn', '125', 'winds.oboe.english'),
    'bassoon': ('Bassoon', (34, 75), 'wind.reed.bassoon', 71, 'Muse Woodwinds', 'Bassoon', '133', 'winds.bassoon'),
    'euphonium': ('Euphonium', (40, 70), 'brass.euphonium', 59, 'Muse Brass', 'Euphonium', '116', 'winds.euphonium'),
    'trumpet': ('Trumpet', (54, 82), 'brass.trumpet.bflat', 57, 'Muse Brass', 'Trumpet', '110', 'winds.trumpet'),   # to the range PDF's extreme Bb5
    'bass-trombone': ('Bass Trombone', (34, 65), 'brass.trombone.bass', 58, 'Muse Brass', 'Bass Trombone', '113', 'winds.trombone.bass'),
}

# Slots from highest to lowest, from the cheat sheets' "ideal quartet mixes" (flugelhorn left out; where a mix named a choice, the first one).
QUARTETS = {
    'satb-orchestral': ['violin', 'english-horn', 'euphonium', 'bassoon'],
    'satb-strings': ['violin', 'viola', 'cello', 'bass'],
    'satb-sax': ['soprano', 'alto', 'tenor', 'baritone'],
    'ssaa-woodwind': ['flute', 'oboe', 'english-horn', 'bassoon'],
    'ssaa-strings': ['violin', 'violin2', 'violas', 'cello'],
    'ssaa-sax-brass': ['soprano', 'alto', 'tenor', 'euphonium'],     # the mix was soprano sax/flugelhorn, flugelhorn/alto, alto, euphonium/tenor
    # the mix started with a flugelhorn, then Euphonium 1, Euphonium 2, bass trombone/tuba. The euphoniums come first; the trumpets (not in the
    # sheet; they stand in for the flugelhorn) only take a line the euphonium cannot reach (above its Bb4).
    'ttbb-brass': ['euphonium', 'euphonium', 'trumpet', 'trumpet', 'bass-trombone'],
    'ttbb-chamber': ['viola', 'violas', 'bassoon', 'cello'],
    'ttbb-sax': ['alto', 'tenor', 'tenor', 'baritone'],
}


# Names that stand for a preference list: the first quartet that fits every note of every line is used; if none does, the one with the
# fewest notes out of range (ties keep the earlier one).
QUARTET_CHAINS = {'sax': ['satb-sax', 'ssaa-sax-brass'],      # the fallback swaps the baritone sax for a euphonium
                  'winds': ['ssaa-woodwind'],
                  'strings': ['satb-strings'],
                  'brass': ['ttbb-brass']}

SAXES = ('alto', 'soprano', 'tenor')         # what a sung or sax benchmark plays on, in order of preference


def pick_sax(pitches):
    """The first of SAXES with every one of these (sounding) pitches in its range, else the one with the fewest out of range (ties keep the earlier)."""
    return min(SAXES, key=lambda k: n_outside(pitches, k))


def pick_quartet(name, lines):
    """Resolve a QUARTET_CHAINS name (or a plain quartet name) to the quartet to use for these lines [(role, pitches)]."""
    if name not in QUARTET_CHAINS:
        return name
    best = None
    for q in QUARTET_CHAINS[name]:
        out = sum(r[3] for r in assign(QUARTETS[q], lines))
        if out == 0:
            return q
        if best is None or out < best[0]:
            best = (out, q)
    return best[1]


def muse_entry(key):
    """audiosettings 'in' entry for an instrument (the attributes MuseScore itself saves)."""
    _, _, _, _, cat, name, uid, setup = INSTRUMENTS[key]
    return {'resourceMeta': {'attributes': {'museCategory': cat, 'museName': name, 'musePack': cat, 'museUID': uid,
                                            'museVendorName': 'Muse', 'playbackSetupData': setup},
                             'hasNativeEditorSupport': False, 'id': uid, 'type': 'muse_sampler_sound_pack', 'vendor': 'MuseSounds'},
            'unitConfiguration': {}}


def pitches_of(part):
    return [midi_of(pe)
            for n in part.iter('note') for pe in [n.find('pitch')] if pe is not None]


def sounding_pitches(part):
    """pitches_of at concert pitch: a <transpose> is applied from its bar on (<pitch> already sounds as written under an octave clef)."""
    out, shift = [], 0
    for m in part.findall('measure'):
        t = m.find('attributes/transpose')
        if t is not None:
            shift = int(t.findtext('chromatic') or 0) + 12 * int(t.findtext('octave-change') or 0)
        out += [p + shift for p in pitches_of(m)]
    return out


def pitch_range(part):
    ps = pitches_of(part)
    return (min(ps), max(ps)) if ps else (None, None)


def n_outside(ps, key, shift=0):
    lo, hi = INSTRUMENTS[key][1]
    return sum(1 for p in ps if not lo <= p + shift <= hi)


def assign(quartet, lines):
    """Pick an instrument for each line. quartet: slot keys high to low. lines: [(role, pitches)] in priority order (benchmark, Common,
    Rare). Each line takes the first unused slot that can play all its notes; the last line may drop an octave to fit. Returns
    [(role, key, octave_shift, notes_outside)] (a line that fits nothing takes the free slot with the fewest notes outside its range)."""
    free = list(range(len(quartet)))
    out = []
    for i, (role, ps) in enumerate(lines):
        last = i == len(lines) - 1
        pick = next((s for s in free if n_outside(ps, quartet[s]) == 0), None)
        shift = 0
        if pick is None and last:
            pick = next((s for s in free if n_outside(ps, quartet[s], -12) == 0), None)
            shift = -12 if pick is not None else 0
        if pick is None:                  # nothing fits: fewest notes outside (the last line may also drop an octave); ties keep the higher slot
            pick, shift = min(((s, sh) for s in free for sh in ((0, -12) if last else (0,))),
                              key=lambda c: (n_outside(ps, quartet[c[0]], c[1]), c[1] != 0, c[0]))
        free.remove(pick)
        out.append((role, quartet[pick], shift, n_outside(ps, quartet[pick], shift)))
    return out


def set_instrument(sp, key, channel):
    label, _, sound, prog = INSTRUMENTS[key][:4]
    for c in list(sp):
        if c.tag != 'part-name':
            sp.remove(c)
    sp.find('part-name').text = label
    iid = f"{sp.get('id')}-I1"
    si = ET.SubElement(sp, 'score-instrument')
    si.set('id', iid)
    ET.SubElement(si, 'instrument-name').text = label
    ET.SubElement(si, 'instrument-sound').text = sound
    mi = ET.SubElement(sp, 'midi-instrument')
    mi.set('id', iid)
    ET.SubElement(mi, 'midi-channel').text = str(channel)
    ET.SubElement(mi, 'midi-program').text = str(prog)


def shift_octave(part, octaves):
    for pe in part.iter('pitch'):
        o = pe.find('octave')
        o.text = str(int(o.text) + octaves)


def is_stale(mxl, mp3):
    """True when the MP3 is missing, empty, or older than the score it was made from."""
    return not mp3.exists() or mp3.stat().st_size == 0 or mp3.stat().st_mtime < mxl.stat().st_mtime


def prep(src, dst, quartet=None, bench_key=None):
    """Write a copy of a full .mxl without its Unique staves, with its instruments set, and quarter = 80 in bar 1 if it has no tempo there.
    Default mode: the benchmark is put on bench_key ('sax' = the one pick_sax chooses; None leaves it as it is), Common and Rare (version 1) or the Piano part (version 2) left as piano.
    quartet=<name>: instruments from assign(). Returns dict(lo, hi, tempo_added, lines=[(role, key, shift, outside, lo, hi)], keys=[the
    instrument key of each part in score order, or None for the default mode], bench_key=the benchmark's instrument key or None)."""
    raw = mxl_io.read_member(src)[1].decode('utf-8')
    head = raw[:raw.index('<score-partwise')]
    root = ET.fromstring(raw[raw.index('<score-partwise'):])
    pl = root.find('part-list')
    names = [sp.findtext('part-name') or '' for sp in pl.findall('score-part')]
    old_lines = any(n.startswith('Common') for n in names)      # version 1 layout: Common / Rare staves; its Piano part would double them
    if quartet and not old_lines:
        raise SystemExit(f"{os.path.basename(str(src))} has no Common and Rare staves (version 2 puts them on the Piano part); "
                         "regenerate it with ctp-full-takes --no-piano for a quartet")
    drop = {sp.get('id') for sp in pl.findall('score-part')
            if (sp.findtext('part-name') or '').startswith('Unique') or (old_lines and sp.findtext('part-name') == 'Piano')}
    for sp in list(pl.findall('score-part')):
        if sp.get('id') in drop:
            pl.remove(sp)
    for p in list(root.findall('part')):
        if p.get('id') in drop:
            root.remove(p)
    bench = root.find('part')
    lo, hi = pitch_range(bench)
    scores = pl.findall('score-part')
    line_info, keys = [], None
    if quartet:
        parts = {p.get('id'): p for p in root.findall('part')}
        roles = ['benchmark'] + [(sp.findtext('part-name') or '').split()[0] for sp in scores[1:]]
        lines = [(roles[k], pitches_of(parts[sp.get('id')])) for k, sp in enumerate(scores)]
        keys = []
        quartet = pick_quartet(quartet, lines)
        for k, (sp, (role, key, shift, outside)) in enumerate(zip(scores, assign(QUARTETS[quartet], lines))):
            set_instrument(sp, key, k + 1)
            if shift:
                shift_octave(parts[sp.get('id')], shift // 12)
            plo, phi = pitch_range(parts[sp.get('id')])
            line_info.append((role, key, shift, outside, plo, phi))
            keys.append(key)
    elif bench_key:
        ps = sounding_pitches(bench)
        if bench_key == 'sax':
            bench_key = pick_sax(ps)
        set_instrument(scores[0], bench_key, 1)                 # P1: the benchmark
        line_info.append(('benchmark', bench_key, 0, n_outside(ps, bench_key), min(ps, default=None), max(ps, default=None)))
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
    mxl_io.pack(dst, os.path.splitext(os.path.basename(dst))[0], head + ET.tostring(root, encoding='unicode') + '\n')
    return dict(lo=lo, hi=hi, tempo_added=not has_tempo, lines=line_info, keys=keys, quartet=quartet, bench_key=bench_key)


def prep_piano(src, dst):
    """Write a copy of a full .mxl with only its Piano part (the grand staff), the benchmark's opening tempo copied onto it (quarter = 80 when
    the benchmark has none), for the piano-only MP3. Same return shape as prep(); no instruments are set (the part is a piano)."""
    raw = mxl_io.read_member(src)[1].decode('utf-8')
    head = raw[:raw.index('<score-partwise')]
    root = ET.fromstring(raw[raw.index('<score-partwise'):])
    pl = root.find('part-list')
    keep = next((sp.get('id') for sp in pl.findall('score-part') if (sp.findtext('part-name') or '') == 'Piano'), None)
    if keep is None:
        raise SystemExit(f"{os.path.basename(str(src))} has no Piano part (regenerate it with ctp-full-takes)")
    bench = root.find('part')
    tempo = next((d for d in bench.find('measure').findall('direction') if d.find('.//metronome') is not None or d.find('sound') is not None), None)
    for sp in list(pl.findall('score-part')):
        if sp.get('id') != keep:
            pl.remove(sp)
    for p in list(root.findall('part')):
        if p.get('id') != keep:
            root.remove(p)
    m1 = root.find('part').find('measure')
    d = copy.deepcopy(tempo) if tempo is not None else None
    if d is None:
        d = ET.Element('direction')
        d.set('placement', 'above')
        mt = ET.SubElement(ET.SubElement(d, 'direction-type'), 'metronome')
        ET.SubElement(mt, 'beat-unit').text = 'quarter'
        ET.SubElement(mt, 'per-minute').text = str(DEFAULT_BPM)
        ET.SubElement(d, 'sound').set('tempo', str(DEFAULT_BPM))
    at = m1.find('attributes')
    m1.insert(list(m1).index(at) + 1 if at is not None else 0, d)
    ET.indent(root, space='  ')
    mxl_io.pack(dst, os.path.splitext(os.path.basename(dst))[0], head + ET.tostring(root, encoding='unicode') + '\n')
    return dict(lo=None, hi=None, tempo_added=tempo is None, lines=[], keys=None, quartet=None, bench_key=None)


# MuseScore instrument ids (as the temporary .mscz names them) -> INSTRUMENTS keys, for a benchmark that keeps its own instrument.
MS_INSTRUMENTS = {'soprano-saxophone': 'soprano', 'alto-saxophone': 'alto', 'tenor-saxophone': 'tenor', 'baritone-saxophone': 'baritone',
                  'violin': 'violin', 'viola': 'viola', 'violoncello': 'cello', 'contrabass': 'bass', 'flute': 'flute', 'oboe': 'oboe',
                  'english-horn': 'english-horn', 'bassoon': 'bassoon', 'euphonium': 'euphonium', 'trumpet': 'trumpet',
                  'bass-trombone': 'bass-trombone'}


def own_instrument(mscz):
    """INSTRUMENTS key of the benchmark's own instrument, read from the full score itself; 'sax' (see pick_sax) when it is a voice or one of
    SAXES; None when it has no Muse Sound here.
    It is read here because the copy the MP3 is made from loses it: MuseScore's MusicXML export gives every part MIDI program 1, and on
    the way back in a flute then becomes a baroque flute (traverso). A name MuseScore did not know when the score was made ('Alto Sax')
    left the part as a piano that still has the name, so a piano is looked up by its part's name."""
    with zipfile.ZipFile(mscz) as z:
        mscx = z.read(next(n for n in z.namelist() if n.endswith('.mscx'))).decode('utf-8')
    pid, iid = next(iter(M.part_instruments(mscx).items()), (None, ''))      # the benchmark is the first part
    if re.search(r'<instrumentId>([^<]*)', mscx[mscx.find('<Instrument id='):] + '<instrumentId>').group(1).startswith('voice.'):
        return 'sax'
    key = MS_INSTRUMENTS.get(iid)
    if 'piano' in iid:
        name = M.part_names(mscx).get(pid, '').strip().lower()
        key = next((k for k, v in INSTRUMENTS.items() if name in (v[0].lower(), v[5].lower())), None)    # 'Alto Saxophone' or 'Alto Sax'
    return 'sax' if key in SAXES else key


def set_sounds(mscz, keys=None, bench_key=None):
    """Give the parts of a .mscz (our temporary file) their Muse Sounds. keys: the instrument key of each part in score order (quartet
    mode); None = default mode: every piano part is the Grand Piano; the first part (the benchmark) plays bench_key, an INSTRUMENTS key, or
    without one the Muse Sound of the instrument it has. A benchmark instrument with no Muse Sound
    here is left on MuseScore's default sound. Returns (number of tracks, the benchmark's instrument id when it got no Muse Sound else None)."""
    with zipfile.ZipFile(mscz) as z:
        items = [(i, z.read(i.filename)) for i in z.infolist()]
    mscx = next(d for i, d in items if i.filename.endswith('.mscx')).decode('utf-8')
    parts = M.part_instruments(mscx)
    if keys is not None:
        chosen = {pid: (iid, muse_entry(k)) for (pid, iid), k in zip(parts.items(), keys)}
    else:
        chosen, bench_id = {}, None
        for n, (pid, iid) in enumerate(parts.items()):
            k = (bench_key or MS_INSTRUMENTS.get(iid)) if n == 0 else None      # the benchmark is the first part
            if k:
                chosen[pid] = (iid, muse_entry(k))
            elif 'piano' in iid:
                chosen[pid] = (iid, M.MUSE_GRAND_PIANO)
            elif n == 0:
                bench_id = iid
    tracks = [{'in': entry, 'instrumentId': iid, 'partId': pid,
               'out': {'auxSends': [{'active': True, 'signalAmount': 0.15}, {'active': True, 'signalAmount': 0.3}],
                       'balance': 0, 'fxChain': {}, 'volumeDb': 0}} for pid, (iid, entry) in chosen.items()]
    settings = json.dumps({'activeSoundProfile': 'MuseSounds', 'aux': [], 'master': {'balance': 0, 'fxChain': {}, 'volumeDb': 0},
                           'tracks': tracks}, indent=1).encode('utf-8')
    with zipfile.ZipFile(mscz, 'w', zipfile.ZIP_DEFLATED) as z:
        for i, d in items:
            z.writestr(i.filename, settings if i.filename == 'audiosettings.json' else d)
    return len(tracks), (bench_id if keys is None else None)


def main():
    args = sys.argv[1:]
    force = '--force' in args
    if force:
        args.remove('--force')
    piano = '--piano' in args
    if piano:
        args.remove('--piano')
    opt = {'--src': str(paths.CLEAN_THE_PLAY / '_full_takes'), '--out': str(paths.CLEAN_THE_PLAY_FULL_AUDIO), '--quartet': None, '--benchmark': None}
    for o in list(opt):
        if o in args:
            k = args.index(o)
            opt[o] = args[k + 1] if k + 1 < len(args) else sys.exit(f"{o} needs a value")
            del args[k:k + 2]
    quartet = opt['--quartet']
    bench_key = opt['--benchmark']
    if bench_key and bench_key not in INSTRUMENTS:
        sys.exit(f"unknown instrument {bench_key!r} for --benchmark; one of: {', '.join(INSTRUMENTS)}")
    if quartet == 'list':
        for q, slots in QUARTETS.items():
            print(f"{q:16} {' > '.join(INSTRUMENTS[s][0] for s in slots)}")
        for q, chain in QUARTET_CHAINS.items():
            print(f"{q:16} the first that fits: {', '.join(chain)}")
        return
    if quartet and quartet not in QUARTETS and quartet not in QUARTET_CHAINS and quartet != 'auto':
        sys.exit(f"unknown quartet {quartet!r}; one of: {', '.join(list(QUARTETS) + list(QUARTET_CHAINS))}")
    src, out = Path(opt['--src']), Path(opt['--out'])
    if piano:           # the Piano part alone, as a grand piano, in its own folder
        if '--out' not in sys.argv:
            out = out.parent / (out.name + ' Piano')
        quartet = None
    suffix = ' piano' if piano else (f" {quartet}" if quartet and quartet != 'auto' else '')
    files = sorted(src.glob('* full.mscz'))
    if args:
        files = [f for f in files if f.name[:-len(' full.mscz')] in args]
    family_of = {}
    if quartet == 'auto':
        with open(paths.CLEAN_THE_PLAY_QUARTET_ASSIGNMENT, newline='') as fh:
            family_of = {r['song']: r['family'] for r in csv.DictReader(fh) if r['family']}
        unsorted = [f.name for f in files if f.name[:-len(' full.mscz')] not in family_of]
        files = [f for f in files if f.name[:-len(' full.mscz')] in family_of]
        for u in unsorted:
            print(f"  skipped, no family in the assignment file: {u}")
    todo = [f for f in files if force or is_stale(f, out / f"{f.stem}{suffix}.mp3")]
    print(f"{len(files)} full file(s); {len(todo)} to export; skipped (MP3 is newer than its score): {len(files) - len(todo)}")
    if not todo:
        return
    out.mkdir(parents=True, exist_ok=True)
    notes, n_tempo = [], 0
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        jobs1, keys, bench_keys = [], {}, {}
        read = M.msczs_to_mxl([(f, tmp / f"src{i}.mxl") for i, f in enumerate(todo)], tmp)
        for i, f in enumerate(todo):
            if tmp / f"src{i}.mxl" not in read:
                print(f"  not read: {f.name}")
                continue
            if piano:
                try:
                    info = prep_piano(tmp / f"src{i}.mxl", tmp / f"{i}.mxl")
                except SystemExit as e:
                    print(f"  skipped {f.name}: no Piano part" if "no Piano" in str(e) else f"  skipped: {e}")
                    continue
            else:
                info = None
            bench_keys[i] = bench_key or (None if piano or quartet else own_instrument(f))      # --benchmark overrides the score's own
            try:
                info = info or prep(tmp / f"src{i}.mxl", tmp / f"{i}.mxl", family_of[f.name[:-len(' full.mscz')]] if quartet == 'auto' else quartet, bench_keys[i])
            except SystemExit as e:
                print(f"  skipped {f.name}: {e}")
                continue
            if bench_keys[i] == 'sax':
                _, key, _, _, plo, phi = info['lines'][0]
                print(f"  {f.stem}: benchmark on {INSTRUMENTS[key][0]} (notes {plo}-{phi})")
            keys[i], bench_keys[i] = info['keys'], info['bench_key']
            n_tempo += info['tempo_added']
            for role, key, shift, outside, plo, phi in info['lines']:
                if quartet:
                    print(f"  {f.stem}: {info['quartet']:8} {role:9} {INSTRUMENTS[key][0]:18} (notes {plo}-{phi}{', dropped an octave' if shift else ''})")
                if outside:
                    lo, hi = INSTRUMENTS[key][1]
                    notes.append(f"{f.stem}: {role} has {outside} note(s) outside the {INSTRUMENTS[key][0].lower()}'s range {lo}-{hi}")
            jobs1.append((tmp / f"{i}.mxl", tmp / f"{i}.mscz"))
        M.run_jobs(jobs1, tmp / 'jobs1.json')
        jobs2, made = [], []
        for i, f in enumerate(todo):
            mscz = tmp / f"{i}.mscz"
            if not mscz.exists():
                print(f"  not converted: {f.name}")
                continue
            _, no_sound = set_sounds(mscz, keys[i], bench_keys[i])
            if no_sound:
                notes.append(f"{f.stem}: the benchmark's instrument ({no_sound}) has no Muse Sound here; MuseScore's default sound plays it (name one with --benchmark)")
            jobs2.append((mscz, tmp / f"{i}.mp3"))
            made.append((i, f))
        M.run_jobs(jobs2, tmp / 'jobs2.json')
        done = 0
        for i, f in made:
            mp3 = tmp / f"{i}.mp3"
            if mp3.exists() and mp3.stat().st_size > 0:
                shutil.copyfile(mp3, out / f"{f.stem}{suffix}.mp3")
                done += 1
            else:
                print(f"  no MP3 made: {f.name}")
    print(f"{done} MP3(s) written to {out}; quarter = {DEFAULT_BPM} added to {n_tempo}")
    for x in notes:
        print("  note:", x)


if __name__ == '__main__':
    main()
