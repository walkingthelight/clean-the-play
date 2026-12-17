#!/usr/bin/env python3
"""Combine the takes of EVERY play of a song into one file with Common, Rare and Unique staves.

Usage: python3 full_takes.py SONG [--out DIR] [--common 0.5] [--rare 0.2] [--tol 1] [--octaves fold|exact]
       python3 full_takes.py --all  [--out DIR] ...
       python3 full_takes.py --tally [--out DIR] [--rare 0.2]   one Excel row per song with its Common / Rare / Unique note counts (no .mxl files)
SONG is the song's name as in the transcripts ('there-are-worse-things-i-could-do'); output: "<SONG> full.mxl" in DIR
(default paths.CLEAN_THE_PLAY_FULL_TAKES).

Input: every stacked transcript of the song in _transcripts/ and _transcripts/_best/ ("<song> <YYMMDD>[_n].mxl"). All must share
the benchmark's bars. Every take of every file (Scrap staves too) is one take, as in dedupe_takes.py.

Output (bar for bar with the benchmark): benchmark, then
  * Common: notes (onset, pitch) that at least --common (default 50%) of the takes that played the bar have. Length = median.
  * Rare:   notes with at least --rare (default 20%) but under --common. Length = median.
  * Unique: everything else, each in its own onset and length, plus agreed-or-rare notes the benchmark's melody rule rejects
            (where the benchmark has a melody note, the top Common note at that onset must have its pitch class, else it moves here).
--octaves fold (default) | exact: fold writes every note at its sounding pitch nearest the benchmark, one vote per pitch class, with a take's
own extra octaves kept as separate doubling notes (see dedupe_takes.py); exact votes on exact pitches.
--tol (default 1): notes of one pitch whose onsets are within that many sixteenths count as the same note (each take votes
once); 0 = exact onsets only. Unique notes keep their own onset.
A take "played" a bar when any note sounds in it. Rare and Unique use as many staves as they need (4 voices each).

Project: Clean the Play
Status: active
Needs: stdlib only
"""
import glob
import math
import os
import re
import statistics
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
import copy

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import paths  # noqa: E402
import dedupe_takes as dt  # noqa: E402
from align_lib import parse_score  # noqa: E402
from transcribe import make_spell  # noqa: E402

NAME_RE = re.compile(r'^(?P<song>.+?) (?P<date>\d{6})(?:_(?P<n>\d+))?\.mxl$')


def find_transcripts(root_dir=None):
    """{song key: [paths]} from _transcripts and _transcripts/_best (dedup/other files ignored)."""
    base = str(root_dir or paths.CLEAN_THE_PLAY_TRANSCRIPTS)
    out = {}
    for f in sorted(glob.glob(os.path.join(base, '*.mxl')) + glob.glob(os.path.join(base, '_best', '*.mxl'))):
        m = NAME_RE.match(os.path.basename(f))
        if m:
            out.setdefault(m.group('song'), []).append(f)
    return out


def load(path):
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(path) as z:
        rf = ET.fromstring(z.read('META-INF/container.xml')).find('.//rootfile').get('full-path')
        xp = os.path.join(tmp, 's.xml')
        with open(xp, 'wb') as f:
            f.write(z.read(rf))
        with open(xp, 'rb') as fh:
            old = b'take marker' in fh.read()
        if old:
            raise SystemExit(f"{os.path.basename(path)}: old linear layout; needs the stacked layout")
        root, part, measures, flat, fim, info = parse_score(xp)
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
        left = list(items)
        while left:
            cands = sorted({e['on'] for _, e in left})
            center = max(cands, key=lambda c: (len({ti for ti, e in left if abs(e['on'] - c) <= tol}), -c))
            grab = [(ti, e) for ti, e in left if abs(e['on'] - center) <= tol]
            left = [x for x in left if abs(x[1]['on'] - center) > tol]
            best = {}
            for ti, e in grab:
                if ti not in best or abs(e['on'] - center) < abs(best[ti]['on'] - center):
                    best[ti] = e
            out[(center, pitch)] = sorted(best.items(), key=lambda x: x[0])
    return out


def tiered_vote(takes, bar_starts, bar_lens, bench_attacks, common_at, rare_at, tol=1, bench_notes=None):
    played = [dt.played_bars(ev, bar_starts, bar_lens) for _, _, ev in takes]
    n_played = [sum(1 for p in played if i in p) for i in range(len(bar_starts))]
    by_note = dt.fold_notes(takes, tol, bench_notes) if bench_notes else cluster_notes(takes, tol)
    tiers = {'common': {}, 'rare': {}}
    rest = []                                   # (on, pitch, voters, notscore)
    for (on, pitch), voters in by_note.items():
        n = n_played[dt.bar_of(bar_starts, bar_lens, on)]
        share = len(voters) / max(1, n)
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

    def chords(tier):
        ons = sorted(o for o in tier if tier[o])
        out = []
        for i, on in enumerate(ons):
            durs = [e['dur'] for voters in tier[on].values() for _, e in voters]
            d = max(1, round(statistics.median(durs)))
            if i + 1 < len(ons):
                d = min(d, ons[i + 1] - on)
            out.append(dict(on=on, dur=d, pitches=sorted(tier[on])))
        return out

    def rare_notes(tier):                       # one note per (onset, pitch), median length, for lane laying
        out = []
        for on in sorted(tier):
            for pitch, voters in sorted(tier[on].items()):
                d = max(1, round(statistics.median(e['dur'] for _, e in voters)))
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
    return sorted((round(f['beat'] * 4), f['midi']) for f in flat)


def voice_staves(notes):
    lanes = dt.unique_lanes(notes)
    return lanes, max(1, math.ceil(len(lanes) / dt.VOICES_PER_STAFF))


def build(root, bench_part, measures, flat, info, takes, title, common_at, rare_at, tol=1, fold=True):
    bar_starts = [round(m['start'] * 4) for m in measures]
    bar_lens = [round(m['len'] * 4) for m in measures]
    bench_attacks = {round(f['beat'] * 4): f['midi'] % 12 for f in flat}
    common, rare, unique, stats = tiered_vote(takes, bar_starts, bar_lens, bench_attacks, common_at, rare_at, tol,
                                              bench_notes_of(flat) if fold else None)
    r_lanes, r_n = voice_staves(rare)
    u_lanes, u_n = voice_staves(unique)
    spell = make_spell(info)
    sc = ET.Element('score-partwise')
    sc.set('version', '4.0')
    ET.SubElement(ET.SubElement(sc, 'work'), 'work-title').text = title
    enc = ET.SubElement(ET.SubElement(sc, 'identification'), 'encoding')
    ET.SubElement(enc, 'software').text = 'Claude (full takes)'
    pl = ET.SubElement(sc, 'part-list')
    first_sp = root.find('part-list/score-part')
    if first_sp is not None:
        sp = copy.deepcopy(first_sp)
        sp.set('id', 'P1')
        pl.append(sp)
    names = (['Common'] + ['Rare' if r_n == 1 else f"Rare {k + 1}" for k in range(r_n)]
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
    sc.append(bp)
    sc.append(dt.staff_part('P2', [common], measures, bar_starts, bar_lens, spell))
    pid = 3
    for lanes, n in ((r_lanes, r_n), (u_lanes, u_n)):
        for k in range(n):
            vs = [list(l) for l in lanes[k * dt.VOICES_PER_STAFF:(k + 1) * dt.VOICES_PER_STAFF]] or [[]]
            sc.append(dt.staff_part(f"P{pid}", vs, measures, bar_starts, bar_lens, spell))
            pid += 1
    stats.update(takes=len(takes), common_chords=len(common), rare_notes=len(rare), unique_notes=len(unique),
                 rare_staves=r_n, unique_staves=u_n)
    return sc, stats


def full_takes(song, files, out_dir, common_at=0.5, rare_at=0.2, tol=1, fold=True):
    first = None
    takes = []
    for f in files:
        root, part, measures, flat, info, tk = load(f)
        sig = [(m['start'], m['len']) for m in measures]
        if first is None:
            first = (root, part, measures, flat, info, sig)
        elif sig != first[5]:
            raise SystemExit(f"{os.path.basename(f)} does not have the same bars as {os.path.basename(files[0])}; not combined")
        tag = NAME_RE.match(os.path.basename(f))
        tag = tag.group('date') + (f"_{tag.group('n')}" if tag.group('n') else '')
        takes += [(f"{tag} {lab}", f"{tag} {nm}", ev) for lab, nm, ev in tk]
    root, part, measures, flat, info, _ = first
    title = f"{root.findtext('work/work-title') or song} (full takes)"
    sc, stats = build(root, part, measures, flat, info, takes, title, common_at, rare_at, tol, fold)
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, f"{song} full.mxl")
    dt.write_mxl(sc, out)
    stats['files'] = len(files)
    return out, stats


def tally(files, common_at, rare_at, tol, fold=True):
    """Notes per tier for one song, counted exactly as full_takes() would write them (no file written).
    Returns dict(plays, takes, bars, common, rare, unique) or dict(error=...) when the plays' bars differ."""
    first, takes = None, []
    for f in files:
        root, part, measures, flat, info, tk = load(f)
        sig = [(m['start'], m['len']) for m in measures]
        if first is None:
            first = (measures, flat, sig)
        elif sig != first[2]:
            return dict(error=f"{os.path.basename(f)} has different bars")
        takes += tk
    measures, flat, _ = first
    bar_starts = [round(m['start'] * 4) for m in measures]
    bar_lens = [round(m['len'] * 4) for m in measures]
    attacks = {round(f['beat'] * 4): f['midi'] % 12 for f in flat}
    common, rare, unique, _ = tiered_vote(takes, bar_starts, bar_lens, attacks, common_at, rare_at, tol,
                                          bench_notes_of(flat) if fold else None)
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


def write_tally(path, common_at, rare_at, tol, fold=True):
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    ws = wb.active
    ws.title = 'Notes by tier'
    ws.append(['Song', 'Plays', 'Takes', 'Bars', 'Common', 'Rare', 'Unique', 'Total', '% Common', '% Rare', '% Unique', 'Note', 'Rank by % Common',
               f'Rank by % Common ({RANK_MIN_TAKES}+ takes)'])
    for c in ws[1]:
        c.font = Font(bold=True)
    for song, files in sorted(find_transcripts().items()):
        t = tally(files, common_at, rare_at, tol, fold)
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


def main():
    args = sys.argv[1:]
    opts = {'--out': str(paths.CLEAN_THE_PLAY_FULL_TAKES), '--common': '0.5', '--rare': '0.2', '--tol': '1', '--octaves': 'fold'}
    for o in list(opts):
        if o in args:
            k = args.index(o)
            opts[o] = args[k + 1] if k + 1 < len(args) else sys.exit(f"{o} needs a value")
            del args[k:k + 2]
    if '--tally' in args:
        args.remove('--tally')
        out = os.path.join(opts['--out'], 'full_takes_tally.xlsx')
        os.makedirs(opts['--out'], exist_ok=True)
        write_tally(out, float(opts['--common']), float(opts['--rare']), int(opts['--tol']), opts['--octaves'] == 'fold')
        print(out)
        return
    allflag = '--all' in args
    if allflag:
        args.remove('--all')
    if allflag == bool(args) or len(args) > 1:
        sys.exit(__doc__.split('\n\n')[0])
    found = find_transcripts()
    songs = sorted(found) if allflag else [args[0]]
    skipped = []
    for s in songs:
        if s not in found:
            sys.exit(f"no transcripts for {s!r}; songs: {', '.join(sorted(found))}")
        try:
            out, st = full_takes(s, found[s], opts['--out'], float(opts['--common']), float(opts['--rare']), int(opts['--tol']), opts['--octaves'] == 'fold')
        except SystemExit as e:                 # one song that cannot be combined never stops an --all run
            if not allflag:
                raise
            print(f"SKIPPED {s}: {e}")
            skipped.append(s)
            continue
        print(f"{out}\n  {st['files']} plays, {st['takes']} takes; {st['common_chords']} common chords; {st['rare_notes']} rare notes "
              f"on {st['rare_staves']} staff/staves; {st['unique_notes']} unique notes on {st['unique_staves']} staff/staves; "
              f"{st['moved_not_score']} common note(s) rejected by the benchmark rule moved to unique")

    if skipped:
        print(f"\n{len(skipped)} song(s) skipped: {', '.join(skipped)}")


if __name__ == '__main__':
    main()
