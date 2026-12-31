#!/usr/bin/env python3
"""Combine the takes of EVERY play of a song into one file with Common, Rare and Unique staves.

Usage: python3 -m clean_the_play.full_takes SONG [--out DIR] [--common 0.5] [--rare 0.2] [--tol 1] [--octaves fold|exact] [--no-rare-fill] [--no-bench-notation] [--no-clef-fit] [--no-piano] [--plays 5]
       python3 -m clean_the_play.full_takes --all  [--out DIR] ...
       python3 -m clean_the_play.full_takes --tally [--out DIR] [--rare 0.2]   one Excel row per song with its Common / Rare / Unique note counts (no .mxl files)
SONG is the song's name as in the transcripts ('the-tall-pines-by-the-river'); output: "<SONG> full.mscz" in DIR (converted through MuseScore in the standard style, beams reset; no .mxl is kept: export one from the .mscz)
(default paths.CLEAN_THE_PLAY_FULL_TAKES).

Input: the stacked transcripts of the song's MAX_PLAYS (5) most recent plays, from _transcripts/ and _transcripts/_best/
("<song> <YYMMDD>[_n].mxl"), by the date and number in the name. A play filed twice (the same notes at the same times, by its .mid in
_plays/) counts once, under its earliest date. --plays N uses another number; 0 uses every play. All must share the benchmark's bars. Every take of every file (Scrap staves too) is one take, as in dedupe_takes.py.

Output (bar for bar with the benchmark), version 2: benchmark, then a Piano part, then the Unique staves. The Piano part is where Common and Rare end up: they have no staves
of their own. It is one grand staff (the Muse Sounds Grand Piano), the notes at each onset split in half by pitch, the lower half on the bass staff an octave down (piano.py).
--no-piano gives the version 1 layout instead (git tag v1): benchmark, Common, Rare, Unique staves, no Piano part. Below, "Common" and "Rare" name the tiers,
then
  * Common: notes (onset, pitch) that at least --common (default 50%) of the takes that played the bar have. Length = median.
  * Rare:   notes with at least --rare (default 20%) but under --common. Length = median.
  * Unique: everything else, each in its own onset and length, plus agreed-or-rare notes the benchmark's melody rule rejects
            (where the benchmark has a melody note, the top Common note at that onset must have its pitch class, else it moves here).
--octaves fold (default) | exact: fold writes every note at its sounding pitch nearest the benchmark, one vote per pitch class, with a take's
own extra octaves kept as separate doubling notes (see dedupe_takes.py); exact votes on exact pitches.
--tol (default 1): notes of one pitch whose onsets are within that many sixteenths count as the same note (each take votes
once; its second strike of that pitch is a note of its own); 0 = exact onsets only. Unique notes keep their own onset.
A song can have its own rule, in paths.CLEAN_THE_PLAY_TAKE_RULES (take_rules.json in the project folder, outside Git):
{"<song>": {"min_takes": 2, "from_bar": 34}} sends a note that fewer than 2 takes have to Unique from bar 34 on, whatever share of
the takes that is (bar 1 is the first full bar, as MuseScore numbers it). Other songs are not touched. A file that cannot be followed stops the run.
A take "played" a bar when any note sounds in it. Rare and Unique use as many staves as they need (4 voices each).
Rare reads like an instrument part: Common plus the Rare notes. Each visible rest in the first Rare staff is replaced by Common's notes
and rests over the same time when that fits whole (see fill_rare: nothing in Rare is cut, moved or changed). --no-rare-fill leaves the Rare
staff as voted. Notation rule: a Common / Rare / Unique staff has every note between C2 and C6 (a staff that strays is moved by whole octaves) and is
written in plain treble and bass clefs, changing clef where that saves ledger lines, never 8vb/8va (bench_notation.fit_staff; --no-clef-fit skips it). Then Common, Rare and Unique hold their notes as long as the benchmark's and are written with the benchmark's note splits and
ties (bench_notation.py); --no-bench-notation skips that. The Common / Rare / Unique counts (and the tally) are the votes, not the filled staff.
"""
import glob
import json
import math
import os
import re
import sys
import tempfile
import xml.etree.ElementTree as ET
import copy

from . import paths
from . import dedupe_takes as dt
from . import musescore
from . import mxl_io
from . import bench_notation
from . import piano as piano_mod
from .full_to_mp3 import INSTRUMENTS, MS_INSTRUMENTS, SAXES, muse_entry
from .align_lib import parse_score
from .music_core import make_spell, tidy
from .notes_lib import read_notes

NAME_RE = re.compile(r'^(?P<song>.+?) (?P<date>\d{6})(?:_(?P<n>\d+))?\.mxl$')


MAX_PLAYS = 5             # a combined score uses the song's most recent plays, at most this many
MELODY_DYNAMIC, PIANO_DYNAMIC = 'mf', 'mp'     # at the start of the benchmark and of the Piano part, so the melody is heard over the piano
SAME_TIME = 0.05          # s: two plays with the same pitches in order and every onset this close are one recording


def find_transcripts(root_dir=None):
    """{song key: [paths]} from _transcripts and _transcripts/_best (dedup/other files ignored)."""
    base = str(root_dir or paths.CLEAN_THE_PLAY_TRANSCRIPTS)
    out = {}
    for f in sorted(glob.glob(os.path.join(base, '*.mxl')) + glob.glob(os.path.join(base, '_best', '*.mxl'))):
        m = NAME_RE.match(os.path.basename(f))
        if m:
            out.setdefault(m.group('song'), []).append(f)
    return out


def play_order(path):
    """Sort key of a transcript or play by date, then number (261108_10 comes after 261108_2)."""
    m = re.search(r' (\d{6})(?:_(\d+))?\.\w+$', os.path.basename(path))
    return m.group(1), int(m.group(2) or 1)


def _strikes(play):
    notes = sorted((n[0], n[2]) for n in read_notes(play)[0])
    return [(on - notes[0][0], pitch) for on, pitch in notes]


def same_play(a, b):
    """True when two lists of (onset, pitch) are one recording."""
    return (len(a) == len(b) and sorted(p for _, p in a) == sorted(p for _, p in b)
            and all(abs(x[0] - y[0]) <= SAME_TIME for x, y in zip(a, b)))


def current_plays(files, limit=MAX_PLAYS, plays_dir=None):
    """The transcripts of a song's `limit` most recent plays (0: all), oldest first. A play whose .mid repeats an earlier one is left out;
    a transcript whose .mid is not in plays_dir is taken as it is."""
    plays_dir = str(plays_dir or paths.CLEAN_THE_PLAY_PLAYS)
    kept, heard = [], []
    for f in sorted(files, key=play_order):
        mid = os.path.join(plays_dir, os.path.splitext(os.path.basename(f))[0] + '.mid')
        if os.path.exists(mid):
            s = _strikes(mid)
            if any(same_play(s, h) for h in heard):
                continue
            heard.append(s)
        kept.append(f)
    return kept[-limit:] if limit else kept


def load(path):
    raw = mxl_io.read_member(path)[1]
    if b'take marker' in raw:
        raise SystemExit(f"{os.path.basename(path)}: old linear layout; needs the stacked layout")
    root, part, measures, flat, fim, info = parse_score(ET.fromstring(raw))
    return root, part, measures, flat, info, dt.read_takes(root, measures)


def cluster_notes(takes, tol):
    """{(onset, pitch): [(take index, event)]}. Notes of one pitch whose onsets are within `tol` sixteenths are one note: the onset
    with the most takes within tol becomes the cluster's onset (ties: the earlier), and each take votes once per cluster (with the
    event nearest that onset). tol 0 = exact onsets only."""
    by_pitch = {}
    for ti, (_, _, ev) in enumerate(takes):
        for e in ev:
            by_pitch.setdefault(e['pitch'], []).append((ti, e))
    out = {}
    for pitch, items in by_pitch.items():
        for center, grab in dt.onset_clusters(items, tol):
            best = {}
            for ti, e in grab:
                if ti not in best or abs(e['on'] - center) < abs(best[ti]['on'] - center):
                    best[ti] = e
            out[(center, pitch)] = sorted(best.items(), key=lambda x: x[0])
    return out


def take_rules(path=None):
    """Every song's own voting rule, from paths.CLEAN_THE_PLAY_TAKE_RULES: a JSON file {"<song>": {"min_takes": 2, "from_bar": 34}}.
    {} when there is no file. It stops on a file it cannot follow, so that a rule is never dropped quietly."""
    path = paths.CLEAN_THE_PLAY_TAKE_RULES if path is None else path
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding='utf-8') as fh:
            rules = {song: {'min_takes': 1, 'from_bar': 1, **rule} for song, rule in json.load(fh).items()}
        for song, rule in rules.items():
            if set(rule) != {'min_takes', 'from_bar'} or not all(type(v) is int and v >= 1 for v in rule.values()):
                raise ValueError(f"the rule for {song!r} takes min_takes and from_bar, whole numbers from 1")
    except (ValueError, TypeError, AttributeError) as e:
        sys.exit(f"{path}: {e}")
    return rules


def take_rule(song, path=None):
    """The song's rule, {} when it has none."""
    return take_rules(path).get(song, {})


def unknown_rules(songs, path=None):
    """Rules naming a song that has no transcripts (a misspelling would otherwise do nothing, unnoticed)."""
    return sorted(set(take_rules(path)) - set(songs))


def warn_unknown_rules(songs):
    for name in unknown_rules(songs):
        print(f"WARNING: {paths.CLEAN_THE_PLAY_TAKE_RULES} has a rule for {name!r}, which has no transcripts; it applies to nothing")


def rule_for(rule, part):
    """The rule with from_bar as a position in the part: a pickup bar (number 0) comes before bar 1."""
    first = part.find('measure')
    if rule and first is not None and first.get('number') == '0':
        return dict(rule, from_bar=rule['from_bar'] + 1)
    return rule


def tiered_vote(takes, bar_starts, bar_lens, bench_attacks, common_at, rare_at, tol=1, bench_notes=None, min_takes=1, from_bar=1):
    """min_takes: from bar number from_bar (1 = the first) on, a note fewer takes than this have goes to unique whatever its share."""
    played = [dt.played_bars(ev, bar_starts, bar_lens) for _, _, ev in takes]
    n_played = [sum(1 for p in played if i in p) for i in range(len(bar_starts))]
    by_note = dt.fold_notes(takes, tol, bench_notes) if bench_notes else cluster_notes(takes, tol)
    tiers = {'common': {}, 'rare': {}}
    rest = []                                   # (on, pitch, voters, notscore)
    for (on, pitch), voters in by_note.items():
        bar = dt.bar_of(bar_starts, bar_lens, on)
        share = len(voters) / max(1, n_played[bar])
        if share >= common_at - 1e-9:
            tiers['common'].setdefault(on, {})[pitch] = voters
        elif share >= rare_at - 1e-9:
            tiers['rare'].setdefault(on, {})[pitch] = voters
        else:
            rest.append((on, pitch, voters, False))
    stats = dict(moved_not_score=0)
    for on in sorted(tiers['common']):
        if on in bench_attacks and tiers['common'][on]:
            top = max(tiers['common'][on])
            if top % 12 != bench_attacks[on]:
                rest.append((on, top, tiers['common'][on].pop(top), True))
                stats['moved_not_score'] += 1
    # the minimum comes after the melody check, so that dropping a lone note never changes which note that check sees
    for tier in tiers.values():
        for on in tier:
            if dt.bar_of(bar_starts, bar_lens, on) + 1 >= from_bar:
                for pitch in [p for p, voters in tier[on].items() if len({ti for ti, _ in voters}) < min_takes]:
                    rest.append((on, pitch, tier[on].pop(pitch), False))

    struck = {}                                 # pitch -> its onsets in Common and Rare
    for tier in tiers.values():
        for on, notes in tier.items():
            for pitch in notes:
                struck.setdefault(pitch, []).append(on)

    def until_restruck(on, pitch, d):
        """d, ending early when the same pitch is struck again within tol: the two strikes never sound over each other."""
        return min([d] + [o - on for o in struck.get(pitch, ()) if 0 < o - on < d and o - on <= tol])

    def chords(tier):
        ons = sorted(o for o in tier if tier[o])
        out = []
        for i, on in enumerate(ons):
            durs = [e['dur'] for voters in tier[on].values() for _, e in voters]
            d = dt.median_length(durs)
            if i + 1 < len(ons):
                d = tidy(min(d, ons[i + 1] - on))
            chord = dict(on=on, dur=d, pitches=sorted(tier[on]))
            short = {p: until_restruck(on, p, d) for p in chord['pitches']}        # only the Piano part needs these: one staff holds both
            if any(v < d for v in short.values()):
                chord['short'] = {p: v for p, v in short.items() if v < d}
            out.append(chord)
        return out

    def rare_notes(tier):                       # one note per (onset, pitch), median length, for lane laying
        out = []
        for on in sorted(tier):
            for pitch, voters in sorted(tier[on].items()):
                d = until_restruck(on, pitch, dt.median_length([e['dur'] for _, e in voters]))
                out.append(dict(on=on, dur=d, pitch=pitch, takes={takes[ti][0] for ti, _ in voters}, notscore=False, opt=False))
        return out

    unique = {}
    for on, pitch, voters, notscore in rest:
        for ti, e in voters:
            on = e['on']                        # a unique note keeps its own onset, whatever its cluster's
            u = unique.setdefault((on, e['dur'], pitch), dict(on=on, dur=e['dur'], pitch=pitch, takes=set(), notscore=False, opt=False))
            u['takes'].add(takes[ti][0])
            u['notscore'] = u['notscore'] or notscore
    key = lambda u: (u['on'], u['dur'], u['pitch'])
    rare = rare_notes(tiers['rare'])
    return chords(tiers['common']), sorted(rare, key=key), sorted(unique.values(), key=key), stats


def bench_notes_of(flat):
    return sorted((f['slot'], f['midi']) for f in flat)


def voice_staves(notes):
    lanes = dt.unique_lanes(notes)
    return lanes, max(1, math.ceil(len(lanes) / dt.VOICES_PER_STAFF))


def _bar_events(measure):
    """Events of one measure: [dict(start, dur, voice, rest, hidden, els)] with chord notes grouped under their first note (els = the
    note elements), positions in sixteenths from the bar line. Handles <backup> and <forward>."""
    pos, ev, last = 0, [], None
    for c in measure:
        if c.tag == 'backup':
            pos -= int(c.findtext('duration'))
        elif c.tag == 'forward':
            pos += int(c.findtext('duration'))
        elif c.tag == 'note':
            if c.find('chord') is not None and last is not None:
                last['els'].append(c)
                continue
            d = int(c.findtext('duration'))
            last = dict(start=pos, dur=d, voice=c.findtext('voice') or '1', rest=c.find('rest') is not None,
                        hidden=c.get('print-object') == 'no', els=[c])
            ev.append(last)
            pos += d
    return ev


def _pitch_key(note):
    p = note.find('pitch')
    return (p.findtext('step'), p.findtext('alter') or '0', p.findtext('octave'))


def _strip_tie(note, kind):
    for t in note.findall('tie'):
        if t.get('type') == kind:
            note.remove(t)
    nt = note.find('notations')
    if nt is not None:
        for t in nt.findall('tied'):
            if t.get('type') == kind:
                nt.remove(t)
        if len(nt) == 0:
            note.remove(nt)


def fill_rare(common_part, rare_part):
    """Fill the Rare staff's rests from Common so Rare reads as Common plus its own deviations. A visible rest in Rare's first voice is
    replaced by the Common events (notes and rests) over the same time when (a) no Rare note, in any voice, sounds under that rest, (b)
    no Common event starts before or ends after the rest, so every Common event is copied whole, and (c) at least one of them is a
    note. Notes already in Rare are never changed, shortened or moved; a rest Common cannot fill whole stays a rest. Ties whose
    partner was not copied are dropped. Edits rare_part in place. Returns dict(rests, filled, notes) counts."""
    cm, rm = common_part.findall('measure'), rare_part.findall('measure')
    com = [_bar_events(m) for m in cm]
    seq = [(b, e) for b in range(len(com)) for e in com[b]]            # Common's events in time order (single voice)
    copied = set()
    plan = []                                                           # (rare measure, rest element, [Common events])
    stats = dict(rests=0, filled=0, notes=0)
    for b, m in enumerate(rm):
        rev = _bar_events(m)
        busy = {k for e in rev if not e['rest'] for k in range(e['start'], e['start'] + e['dur'])}
        for e in rev:
            if not e['rest'] or e['hidden'] or e['voice'] != '1':
                continue
            stats['rests'] += 1
            s0, s1 = e['start'], e['start'] + e['dur']
            if any(k in busy for k in range(s0, s1)):
                continue
            over = [c for c in com[b] if c['start'] < s1 and c['start'] + c['dur'] > s0]
            if not over or any(c['start'] < s0 or c['start'] + c['dur'] > s1 for c in over) or all(c['rest'] for c in over):
                continue
            plan.append((m, e['els'][0], over))
            copied.update(id(c) for c in over)
            stats['filled'] += 1
            stats['notes'] += sum(1 for c in over if not c['rest'])
    clones = {}                                                         # id(Common note) -> its copy in Rare
    for m, rest_el_, over in plan:
        at = list(m).index(rest_el_)
        m.remove(rest_el_)
        for c in over:
            for el in c['els']:
                new = copy.deepcopy(el)
                new.find('voice').text = '1'
                clones[id(el)] = new
                m.insert(at, new)
                at += 1
    for k, (b, e) in enumerate(seq):                                    # drop (on the copies only) ties whose partner was not copied
        if id(e) not in copied or e['rest']:
            continue
        for el in e['els']:
            for kind, nb in (('start', k + 1), ('stop', k - 1)):
                if not any(t.get('type') == kind for t in el.findall('tie')):
                    continue
                partner = seq[nb][1] if 0 <= nb < len(seq) else None
                ok = partner is not None and id(partner) in copied and any(
                    x.find('rest') is None and _pitch_key(x) == _pitch_key(el) for x in partner['els'])
                if not ok:
                    _strip_tie(clones[id(el)], kind)
    return stats


def build(root, bench_part, measures, flat, info, takes, title, common_at, rare_at, tol=1, fold=True, rare_fill=True, bench_match=True, clef_fit=True, piano=True, rule=None):
    bar_starts = [round(m['start'] * 4) for m in measures]
    bar_lens = [round(m['len'] * 4) for m in measures]
    bench_attacks = {f['slot']: f['midi'] % 12 for f in flat}
    common, rare, unique, stats = tiered_vote(takes, bar_starts, bar_lens, bench_attacks, common_at, rare_at, tol,
                                              bench_notes_of(flat) if fold else None, **rule_for(rule or {}, bench_part))
    r_lanes, r_n = voice_staves(rare)
    u_lanes, u_n = voice_staves(unique)
    spell = make_spell(info)
    div = dt.chord_div(common + rare + unique)
    sc = ET.Element('score-partwise')
    sc.set('version', '4.0')
    ET.SubElement(ET.SubElement(sc, 'work'), 'work-title').text = title
    enc = ET.SubElement(ET.SubElement(sc, 'identification'), 'encoding')
    ET.SubElement(enc, 'software').text = 'Clean the Play (full takes)'
    pl = ET.SubElement(sc, 'part-list')
    first_sp = root.find('part-list/score-part')
    if first_sp is not None:
        sp = copy.deepcopy(first_sp)
        sp.set('id', 'P1')
        pl.append(sp)
    names = ((['Piano'] if piano else ['Common'] + ['Rare' if r_n == 1 else f"Rare {k + 1}" for k in range(r_n)])
             + ['Unique' if u_n == 1 else f"Unique {k + 1}" for k in range(u_n)])
    for k, nm in enumerate(names, 2):
        sp = ET.SubElement(pl, 'score-part')
        sp.set('id', f"P{k}")
        ET.SubElement(sp, 'part-name').text = nm
        mi = ET.SubElement(sp, 'midi-instrument')
        mi.set('id', f"P{k}-I1")
        ET.SubElement(mi, 'midi-channel').text = '2'
        ET.SubElement(mi, 'midi-program').text = '1'
    bp = copy.deepcopy(bench_part)
    bp.set('id', 'P1')
    mxl_io.mark_dynamic(bp, MELODY_DYNAMIC)
    sc.append(bp)
    common_part = None
    if not piano:
        common_part = dt.staff_part('P2', [common], measures, bar_starts, bar_lens, spell, div)
        sc.append(common_part)
    held = dict(held=0, hold_stopped=0, resplit=0, skipped=0)

    clefs = {}
    chains = bench_notation.bench_chains(bp, bar_starts) if bench_match else None

    def match(p):
        if bench_match:
            for k_, v_ in bench_notation.match(bp, p, bar_starts, bar_lens, chains).items():
                held[k_] += v_
        if clef_fit:                    # after the matching, which compares pitches: octaves and clefs are the last word
            clefs[p.get('id')] = bench_notation.fit_staff(p)
    pid = 2 if piano else 3                       # version 2: benchmark, Piano (P2), Unique...; version 1 layout: benchmark, Common, Rare..., Unique...
    fill = None
    if piano:                       # Common + Rare on one grand staff, right after the benchmark; they have no staves of their own
        t_notes, b_notes = piano_mod.split_notes(common, rare)
        halves, over = [], 0
        for notes in (t_notes, b_notes):
            vs, o = piano_mod.staff_voices(notes)
            over += o
            half = dt.staff_part('PX', vs, measures, bar_starts, bar_lens, spell, div)
            if bench_match:
                bench_notation.match(bp, half, bar_starts, bar_lens, chains)
            halves.append(half)
        sc.append(piano_mod.join('P2', halves[0], halves[1], bar_lens, div))
        mxl_io.mark_dynamic(sc[-1], PIANO_DYNAMIC)
        stats.update(piano_treble=len(t_notes), piano_bass=len(b_notes), piano_lanes_over=over)
        pid = 3
    for lanes, n in (((), 0) if piano else (r_lanes, r_n), (u_lanes, u_n)):
        for k in range(n):
            vs = [list(l) for l in lanes[k * dt.VOICES_PER_STAFF:(k + 1) * dt.VOICES_PER_STAFF]] or [[]]
            part = dt.staff_part(f"P{pid}", vs, measures, bar_starts, bar_lens, spell, div)
            if rare_fill and not piano and pid == 3:                        # only the first Rare staff is filled from Common
                fill = fill_rare(common_part, part)
            match(part)
            sc.append(part)
            pid += 1
    stats.update(takes=len(takes), common_chords=len(common), rare_notes=len(rare), unique_notes=len(unique),
                 rare_staves=0 if piano else r_n, unique_staves=u_n)
    if common_part is not None:
        match(common_part)
    stats['clefs'] = clefs
    stats.update(bench_held=held['held'], bench_hold_stopped=held['hold_stopped'], bench_resplit=held['resplit'], bench_skipped=held['skipped'])
    if fill:
        stats.update(rare_rests=fill['rests'], rare_rests_filled=fill['filled'], rare_filled_notes=fill['notes'])
    return sc, stats


class BarsDiffer(Exception):
    """The plays of a song do not all have the same bars; .args[0] is the file that differs."""


def gather(files):
    """Load every play of a song. Returns ((root, part, measures, flat, info), takes) where takes are
    (label, name, events) with the play's date tag in front of each take's own label. The first play's score is the template.
    Raises BarsDiffer when a play's bars differ from the first one's."""
    first, takes = None, []
    for f in files:
        root, part, measures, flat, info, tk = load(f)
        sig = [(m['start'], m['len']) for m in measures]
        if first is None:
            first = ((root, part, measures, flat, info), sig)
        elif sig != first[1]:
            raise BarsDiffer(os.path.basename(f))
        tag = NAME_RE.match(os.path.basename(f))
        tag = tag.group('date') + (f"_{tag.group('n')}" if tag.group('n') else '')
        takes += [(f"{tag} {lab}", f"{tag} {nm}", ev) for lab, nm, ev in tk]
    return first[0], takes


def full_score(song, files, common_at=0.5, rare_at=0.2, tol=1, fold=True, rare_fill=True, bench_match=True, clef_fit=True, piano=True):
    """The combined score of a song's plays: (score element, stats). Nothing is written."""
    try:
        (root, part, measures, flat, info), takes = gather(files)
    except BarsDiffer as e:
        raise SystemExit(f"{e.args[0]} does not have the same bars as {os.path.basename(files[0])}; not combined")
    title = f"{root.findtext('work/work-title') or song} (full takes)"
    rule = take_rule(song)
    sc, stats = build(root, part, measures, flat, info, takes, title, common_at, rare_at, tol, fold, rare_fill, bench_match, clef_fit, piano, rule)
    stats['files'] = len(files)
    stats['take_rule'] = rule
    return sc, stats


def write_scores(scores, out_dir):
    """Write {song: score element} as "<song> full.mscz" in out_dir, all in one MuseScore launch. The .mxl files are only a stage: a score is
    delivered as .mscz (standard style, beams reset). Returns {song: path} for the ones that were made."""
    os.makedirs(out_dir, exist_ok=True)
    out = {song: os.path.join(out_dir, f"{song} full.mscz") for song in scores}
    with tempfile.TemporaryDirectory() as tmp:
        jobs = []
        for i, (song, sc) in enumerate(scores.items()):
            mxl = os.path.join(tmp, f"{i}.mxl")                 # plain names: no odd characters for MuseScore
            mxl_io.write_mxl(sc, mxl, f"{song} full")
            jobs.append((mxl, out[song]))
        made = {str(p) for p in musescore.mxls_to_mscz(jobs, tmp)}
    out = {song: p for song, p in out.items() if p in made}
    for p in out.values():
        # the melody and the Piano part on Muse Sounds; a sax melody stays that sax where Muse Sounds are not installed
        musescore.set_score_sounds(p, {k: muse_entry(v) for k, v in MS_INSTRUMENTS.items()},
                                   backup_programs={k: INSTRUMENTS[v][3] - 1 for k, v in MS_INSTRUMENTS.items() if v in SAXES})
    return out


def full_takes(song, files, out_dir, **options):
    """Combine one song and write it. Returns (path, stats); options as full_score."""
    sc, stats = full_score(song, files, **options)
    out = write_scores({song: sc}, out_dir)
    if song not in out:
        raise SystemExit(f"MuseScore made no .mscz for {song}")
    return out[song], stats


def tally(files, common_at, rare_at, tol, fold=True, song=None):
    """Notes per tier for one song, counted exactly as full_takes() would write them (no file written).
    Returns dict(plays, takes, bars, common, rare, unique) or dict(error=...) when the plays' bars differ."""
    try:
        (_, part, measures, flat, _), takes = gather(files)
    except BarsDiffer as e:
        return dict(error=f"{e.args[0]} has different bars")
    bar_starts = [round(m['start'] * 4) for m in measures]
    bar_lens = [round(m['len'] * 4) for m in measures]
    attacks = {f['slot']: f['midi'] % 12 for f in flat}
    common, rare, unique, _ = tiered_vote(takes, bar_starts, bar_lens, attacks, common_at, rare_at, tol,
                                          bench_notes_of(flat) if fold else None, **rule_for(take_rule(song) if song else {}, part))
    return dict(plays=len(files), takes=len(takes), bars=len(measures), common=sum(len(c['pitches']) for c in common),
                rare=len(rare), unique=len(unique))


RANK_MIN_TAKES = 8        # the second rank column only ranks songs with at least this many takes (few takes make % Common trivially high)


def ranks(ws, first, last):
    """Fill columns M and N (the two rank columns) for song rows first..last. Values, not formulas. Share = Common / Total;
    ties share a rank (1, 2, 2, 4); songs that cannot be combined, or with no notes, get none; N ranks only songs with RANK_MIN_TAKES+ takes."""
    share = {}
    for r in range(first, last + 1):
        com, rare, uniq = (ws[f"{c}{r}"].value for c in 'EFG')
        if isinstance(com, int) and com + rare + uniq:
            share[r] = com / (com + rare + uniq)
    for r, v in share.items():
        ws[f"M{r}"] = 1 + sum(1 for x in share.values() if x > v)
        if ws[f"C{r}"].value >= RANK_MIN_TAKES:
            ws[f"N{r}"] = 1 + sum(1 for q, x in share.items() if x > v and ws[f"C{q}"].value >= RANK_MIN_TAKES)


def write_tally(path, common_at, rare_at, tol, fold=True, limit=MAX_PLAYS):
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    ws = wb.active
    ws.title = 'Notes by tier'
    ws.append(['Song', 'Plays', 'Takes', 'Bars', 'Common', 'Rare', 'Unique', 'Total', '% Common', '% Rare', '% Unique', 'Note', 'Rank by % Common',
               f'Rank by % Common ({RANK_MIN_TAKES}+ takes)'])
    for c in ws[1]:
        c.font = Font(bold=True)
    found = find_transcripts()
    warn_unknown_rules(found)                   # this also stops on a bad rules file, before any song
    for song, files in sorted(found.items()):
        files = current_plays(files, limit)
        t = tally(files, common_at, rare_at, tol, fold, song)
        r = ws.max_row + 1
        if 'error' in t:
            ws.append([song, len(files)] + [None] * 9 + [t['error']])
            continue
        ws.append([song, t['plays'], t['takes'], t['bars'], t['common'], t['rare'], t['unique'], f"=SUM(E{r}:G{r})",
                   f"=IF(H{r}=0,\"\",E{r}/H{r})", f"=IF(H{r}=0,\"\",F{r}/H{r})", f"=IF(H{r}=0,\"\",G{r}/H{r})", None, None, None])
        for col in 'IJK':
            ws[f"{col}{r}"].number_format = '0%'
    last = ws.max_row
    ranks(ws, 2, last)
    ws.append(['All songs'] + [f"=SUM({c}2:{c}{last})" for c in 'BCDEFGH'] + [f"=E{last + 1}/H{last + 1}", f"=F{last + 1}/H{last + 1}",
              f"=G{last + 1}/H{last + 1}", f"Common >= {common_at:.0%} of takes that played the bar; Rare >= {rare_at:.0%}; Unique below; tolerance {tol} sixteenth(s)"])
    for c in ws[last + 1]:
        c.font = Font(bold=True)
    for col in 'IJK':
        ws[f"{col}{last + 1}"].number_format = '0%'
    ws.column_dimensions['A'].width = 44
    ws.column_dimensions['M'].width = 18
    ws.column_dimensions['N'].width = 26
    ws.freeze_panes = 'B2'
    wb.save(path)


def clef_note(clefs):
    """'; notation: P2 +1 octave, P3 2 clef changes' for the staves that were moved or changed clef, else ''."""
    ch = []
    for k, v in clefs.items():
        bits = ([f"{v['octaves']:+d} octave"] if v['octaves'] else []) + ([f"{v['clef_changes']} clef changes"] if v['clef_changes'] else [])
        if bits:
            ch.append(f"{k} {', '.join(bits)}")
    return f"; notation: {'; '.join(ch)}" if ch else ''


def main():
    args = sys.argv[1:]
    opts = {'--out': str(paths.CLEAN_THE_PLAY_FULL_TAKES), '--common': '0.5', '--rare': '0.2', '--tol': '1', '--octaves': 'fold', '--plays': str(MAX_PLAYS)}
    for o in list(opts):
        if o in args:
            k = args.index(o)
            opts[o] = args[k + 1] if k + 1 < len(args) else sys.exit(f"{o} needs a value")
            del args[k:k + 2]
    if '--tally' in args:
        args.remove('--tally')
        out = os.path.join(opts['--out'], 'full_takes_tally.xlsx')
        os.makedirs(opts['--out'], exist_ok=True)
        write_tally(out, float(opts['--common']), float(opts['--rare']), int(opts['--tol']), opts['--octaves'] == 'fold', int(opts['--plays']))
        print(out)
        return
    rare_fill = '--no-rare-fill' not in args
    if not rare_fill:
        args.remove('--no-rare-fill')
    bench_match = '--no-bench-notation' not in args
    if not bench_match:
        args.remove('--no-bench-notation')
    piano = '--no-piano' not in args
    if not piano:
        args.remove('--no-piano')
    clef_fit = '--no-clef-fit' not in args
    if not clef_fit:
        args.remove('--no-clef-fit')
    allflag = '--all' in args
    if allflag:
        args.remove('--all')
    if allflag == bool(args) or len(args) > 1:
        sys.exit(__doc__.split('\n\n')[0])
    found = find_transcripts()
    songs = sorted(found) if allflag else [args[0]]
    warn_unknown_rules(found)                   # this also stops on a bad rules file: an --all run would skip every song over it
    skipped, scores, all_stats = [], {}, {}
    for s in songs:
        if s not in found:
            sys.exit(f"no transcripts for {s!r}; songs: {', '.join(sorted(found))}")
        try:
            scores[s], all_stats[s] = full_score(s, current_plays(found[s], int(opts['--plays'])), float(opts['--common']), float(opts['--rare']), int(opts['--tol']),
                                                 opts['--octaves'] == 'fold', rare_fill, bench_match, clef_fit, piano)
        except SystemExit as e:                 # one song that cannot be combined never stops an --all run
            if not allflag:
                raise
            print(f"SKIPPED {s}: {e}")
            skipped.append(s)
    written = write_scores(scores, opts['--out']) if scores else {}
    for s, st in all_stats.items():
        if s not in written:
            if not allflag:
                sys.exit(f"MuseScore made no .mscz for {s}")
            print(f"SKIPPED {s}: MuseScore made no .mscz")
            skipped.append(s)
            continue
        print(f"{written[s]}\n  {st['files']} plays, {st['takes']} takes; {st['common_chords']} common chords; {st['rare_notes']} rare notes "
              f"on {st['rare_staves']} staff/staves; {st['unique_notes']} unique notes on {st['unique_staves']} staff/staves; "
              f"{st['moved_not_score']} common note(s) rejected by the benchmark rule moved to unique"
              + (f"; Rare staff: {st['rare_rests_filled']} of {st['rare_rests']} rests filled from Common ({st['rare_filled_notes']} notes)"
                 if 'rare_rests' in st else '')
              + f"; benchmark match: {st['bench_held']} held to the melody's length ({st['bench_hold_stopped']} stopped at the next note), "
                f"{st['bench_resplit']} written with the melody's splits"
                + clef_note(st['clefs'])
              + (f"; WARNING: {st['piano_lanes_over']} line(s) of the Piano part did not fit in four voices and were left out" if st.get('piano_lanes_over') else '')
              + (f"; this song's rule: {st['take_rule']['min_takes']} takes needed from bar {st['take_rule']['from_bar']}" if st['take_rule'] else ''))

    if skipped:
        print(f"\n{len(skipped)} song(s) skipped: {', '.join(skipped)}")


if __name__ == '__main__':
    main()
