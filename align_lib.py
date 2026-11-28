"""Melody-anchored alignment of a live MIDI performance to a melody score (MusicXML).

Stages: parse_score -> make_clusters -> align (DP over pitch sequence with restarts/skips/extras)

Project: Clean the Play (melody-anchored MIDI transcription)
Status: active
Needs: stdlib only (reads the benchmark MusicXML; sibling notes_lib needs mido)
"""
import os
import sys
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from notes_lib import read_notes, nn  # noqa: E402

BASE = {'C': 0, 'D': 2, 'E': 4, 'F': 5, 'G': 7, 'A': 9, 'B': 11}


# --------------------------------------------------------------------------- score
def felt_len(beats, beat_type):
    """Felt beat in quarter-note units (brief 6b)."""
    unit = 4.0 / beat_type
    if beat_type >= 8 and beats > 3 and beats % 3 == 0:
        return 3 * unit
    return unit


def top_staff_only(root):
    """A piano (or any multi-staff) benchmark: keep staff 1 (the treble) as the benchmark line and drop the rest, in place.
    Removes notes, directions and harmony on other staves, the <backup>/<forward> cursor moves that stepped between staves, the
    <staves> count, other clefs, and the <staff> tags, leaving an ordinary one-staff score for everything downstream (the
    melody part of the output is a copy of these bars, so the lower staff does not appear there either).
    Only the first part is looked at (parse_score reads only that). A score that is already one staff is untouched. Staff 1 must be a single voice: two voices on it are refused."""
    changed = False
    for part in root.findall('part')[:1]:      # parse_score reads the first part only
        first = part.find('measure/attributes/staves')
        if first is None or int(first.text) < 2:
            continue
        changed = True
        for m in part.findall('measure'):
            voices = set()
            for el in list(m):
                st = el.find('staff')
                on_top = st is None or st.text.strip() == '1'
                if el.tag in ('backup', 'forward'):
                    m.remove(el)
                elif el.tag in ('note', 'direction', 'harmony') and not on_top:
                    m.remove(el)
                elif el.tag == 'note':
                    voices.add(el.findtext('voice') or '1')
            if len(voices) > 1:
                raise SystemExit(f"benchmark bar {m.get('number')}: staff 1 has more than one voice ({', '.join(sorted(voices))}); "
                                 "the benchmark line must be one voice")
            for at in m.findall('attributes'):
                for tag in ('staves',):
                    for e in at.findall(tag):
                        at.remove(e)
                for c in at.findall('clef'):
                    if c.get('number') not in (None, '1'):
                        at.remove(c)
                    elif 'number' in c.attrib:
                        del c.attrib['number']
            for parent in list(m.iter()):
                for e in parent.findall('staff'):
                    parent.remove(e)
    return changed


JUMP_SOUND_ATTRS = ('dacapo', 'dalsegno', 'tocoda', 'fine', 'segno', 'coda')


def refuse_if_rolled(root):
    """The benchmark must already be unrolled: bars are matched as written, once each, in order. A repeat sign, a volta ending,
    a D.C./D.S./Fine/Coda/Segno jump is refused (the output stacks every take bar for bar under one benchmark, so the
    benchmark has to be the whole piece as it is played). Unroll it by hand in MuseScore and run again."""
    found = []
    for part in root.findall('part')[:1]:
        for m in part.findall('measure'):
            n = m.get('number')
            if m.find('barline/repeat') is not None:
                found.append(f"bar {n}: repeat sign")
            if m.find('barline/ending') is not None:
                found.append(f"bar {n}: volta ending")
            for s in m.iter('sound'):
                for a in JUMP_SOUND_ATTRS:
                    if a in s.attrib:
                        found.append(f"bar {n}: {a}")
            for tag in ('segno', 'coda'):
                if m.find(f'direction/direction-type/{tag}') is not None:
                    found.append(f"bar {n}: {tag} sign")
    if found:
        raise SystemExit("benchmark is not unrolled (" + "; ".join(list(dict.fromkeys(found))[:6])
                         + "): the output stacks every take bar for bar under one benchmark, so repeats, endings and jumps "
                         "must be written out by hand in MuseScore first; then run again")


def parse_score(xml_path):
    """Return (root, part, measures, flat, first_in_measure, info).

    measure: dict(number, label, implicit, attacks, elem, start, len, beats, beat_type, fifths, felt)
      start / len are in quarter-note units; an implicit (pickup) bar is as long as its content.
    attack: dict(pos (quarter beats from bar start), midi, dur (beats, ties merged), hidden)
    info: dict(spell={pitch class: (step, alter)} as spelled in the score, fifths, divisions)
    Chord symbols (<harmony>) are ignored. Stacked notes (<chord/>) are refused: the benchmark is one line.
    """
    root = ET.parse(xml_path).getroot()
    refuse_if_rolled(root)
    top_staff_only(root)
    part = root.find('part')
    measures = []
    last_attack = None
    divisions = beats = beat_type = fifths = div0 = None
    spell = {}
    start = 0.0
    for m in part.findall('measure'):
        at = m.find('attributes')
        if at is not None:
            if at.find('divisions') is not None:
                divisions = int(at.find('divisions').text)
            if at.find('time/beats') is not None:
                beats = int(at.find('time/beats').text)
                beat_type = int(at.find('time/beat-type').text)
            if at.find('key/fifths') is not None:
                fifths = int(at.find('key/fifths').text)
        if div0 is None:
            div0 = divisions
        if divisions != div0 or not divisions or divisions < 1:
            raise SystemExit(f"benchmark divisions={divisions}: must be constant through the score (first bar has {div0})")
        implicit = m.get('implicit') == 'yes'
        pos = 0
        attacks = []
        for n in m.findall('note'):
            if n.find('chord') is not None:
                raise SystemExit(f"benchmark bar {m.get('number')} has stacked notes (<chord/>); the benchmark "
                                 "must be a single melodic line: remove the stacked notes and run again")
            dur = int(n.find('duration').text)
            if n.find('rest') is not None:
                pos += dur
                continue
            step = n.find('pitch/step').text
            alt = n.find('pitch/alter')
            alt = int(alt.text) if alt is not None else 0
            octv = int(n.find('pitch/octave').text)
            midi = 12 * (octv + 1) + BASE[step] + alt
            spell.setdefault(midi % 12, (step, alt))
            ties = [t.get('type') for t in n.findall('tie')]
            nh = n.find('notehead')
            hidden = nh is not None and nh.text == 'none'
            if 'stop' in ties and last_attack is not None:
                last_attack['dur'] += dur / divisions
            else:
                last_attack = dict(pos=pos / divisions, midi=midi, dur=dur / divisions, hidden=hidden)
                attacks.append(last_attack)
            pos += dur
        length = pos / divisions if implicit else beats * 4.0 / beat_type
        num = m.get('number')
        measures.append(dict(number=num, label='pickup' if implicit else num, implicit=implicit,
                             attacks=attacks, elem=m, start=start, len=length, beats=beats,
                             beat_type=beat_type, fifths=fifths, felt=felt_len(beats, beat_type)))
        start += length
    flat = []
    for mi, m in enumerate(measures):
        for a in m['attacks']:
            flat.append(dict(a, measure=m['label'], mi=mi, beat=m['start'] + a['pos']))
    first_in_measure = [False] * len(flat)
    seen = set()
    for i, a in enumerate(flat):
        if a['measure'] not in seen:
            seen.add(a['measure'])
            first_in_measure[i] = True
    info = dict(spell=spell, fifths=measures[0]['fifths'], divisions=divisions, instrument=benchmark_instrument(root))
    return root, part, measures, flat, first_in_measure, info


def benchmark_instrument(root):
    """(name, MIDI program) the benchmark's part is set to, e.g. ('Soprano', 53); a missing piece is None."""
    sp = root.find('part-list/score-part')
    if sp is None:
        return None, None
    name = sp.findtext('score-instrument/instrument-name') or sp.findtext('part-name')
    prog = sp.findtext('midi-instrument/midi-program')
    return (name.strip() if name and name.strip() else None), (int(prog) if prog and prog.strip().isdigit() else None)


# --------------------------------------------------------------------------- clusters
def make_clusters(notes, window=0.10):
    """Group note-ons whose onset lies within `window` s of the cluster's first onset."""
    clusters = []
    for n in sorted(notes):
        if clusters and n[0] - clusters[-1]['t0'] < window:
            clusters[-1]['notes'].append(n)
        else:
            clusters.append(dict(t0=n[0], notes=[n]))
    for c in clusters:
        c['top'] = max(x[2] for x in c['notes'])
        top_note = max(c['notes'], key=lambda x: x[2])
        c['top_on'] = top_note[0]
        c['top_off'] = top_note[1]
        c['vmax'] = max(x[3] for x in c['notes'])
    return clusters


# --------------------------------------------------------------------------- alignment
INF = 1e9


def trans_cost(kp, k, first_in_measure):
    d = k - kp
    if d == 1:
        return 0.0
    if d == 2:
        return 2.5
    if d == 3:
        return 4.5
    if d == 0:
        return INF
    return 6.0 + (0.0 if first_in_measure[k] else 2.0)


def emit_cost(top, q, off=0):
    """Played top note vs benchmark note: the same pitch class in any octave is a match (the take stays in the octave
    as played; off is a fixed shift, 0 in a run)."""
    return 0.0 if (top - off - q) % 12 == 0 else 4.0


EXTRA_COST = 3.0


def align(clusters, flat, first_in_measure, off):
    N, K = len(clusters), len(flat)
    # dp[j][k][e]
    dp = [[[INF, INF] for _ in range(K)] for _ in range(N)]
    par = [[[None, None] for _ in range(K)] for _ in range(N)]
    for k in range(K):
        sc = 0.0 if k == 0 else 6.0 + (0.0 if first_in_measure[k] else 2.0)
        dp[0][k][0] = sc + emit_cost(clusters[0]['top'], flat[k]['midi'], off)
        par[0][k][0] = None
    for j in range(1, N):
        top = clusters[j]['top']
        for k in range(K):
            # extra: stays on k
            for e in (0, 1):
                v = dp[j - 1][k][e] + EXTRA_COST
                if v < dp[j][k][1]:
                    dp[j][k][1] = v
                    par[j][k][1] = (k, e)
            # match at k
            ec = emit_cost(top, flat[k]['midi'], off)
            best, bp = INF, None
            for kp in range(K):
                tc = trans_cost(kp, k, first_in_measure)
                if tc >= INF:
                    continue
                for e in (0, 1):
                    v = dp[j - 1][kp][e] + tc
                    if v < best:
                        best, bp = v, (kp, e)
            dp[j][k][0] = best + ec
            par[j][k][0] = bp
    # best end
    best, bs = INF, None
    for k in range(K):
        for e in (0, 1):
            if dp[N - 1][k][e] < best:
                best, bs = dp[N - 1][k][e], (k, e)
    path = [None] * N
    k, e = bs
    for j in range(N - 1, -1, -1):
        path[j] = (k, e)
        p = par[j][k][e]
        if p is None:
            break
        k, e = p
    return best, path
