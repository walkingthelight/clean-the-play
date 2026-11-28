#!/usr/bin/env python3
"""Unroll a MusicXML benchmark: write the bars in the order they are played, with no repeat signs, endings or jumps.

Usage: python3 unroll_benchmark.py FILE.mxl [FILE.mxl ...] [--out DIR]       (default: beside each file, "<stem> v2.mxl")

Clean the Play refuses a benchmark with repeats, volta endings or D.C./D.S./Fine/Coda/Segno marks (align_lib.refuse_if_rolled), so
a rolled benchmark has to be written out first. This does it for .mxl files and writes a NEW file for checking by eye; the original
is only read. Rename the new file over the benchmark once it checks out.

Playback order, as MuseScore plays it:
  * a backward repeat goes back to the nearest forward repeat (or the first bar) once ("times" is honoured when written);
  * a volta ending plays only on its pass numbers ("1", "2", "2, 3"); after a D.C./D.S. jump a bar that is only ending 1 is skipped;
  * D.C. goes to the first bar, D.S. to the matching segno; after a jump repeats are not taken again; "To Coda" jumps to the matching
    coda, "Fine" ends the piece.
The output has the bars renumbered 1..n, the repeat, ending, segno, coda, D.C./D.S./Fine marks removed, ties cut where the order breaks
a tie, and the key/time signature restated where a jump lands on a bar written under a different one. A report lists the play order and
warns about anything that needs a look (bar numbers in the report are positions in the file, a pickup counting as bar 1): bars that are never played (an ending no pass reaches), or a D.S./D.C. with no To Coda/Fine.

Project: Clean the Play (melody-anchored MIDI transcription)
Status: active
Needs: stdlib only
"""
import copy
import os
import re
import sys
import zipfile
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from dedupe_takes import write_mxl  # noqa: E402

JUMP_ATTRS = ('dacapo', 'dalsegno', 'tocoda', 'fine', 'segno', 'coda')
JUMP_WORDS = re.compile(r'^\s*(d\.?\s?[cs]\.?(\s+al\s+\w+)?|fine|to\s+coda|coda|segno|\w+\s+al\s+(coda|fine|segno)|al\s+(coda|fine))\s*\.?\s*$', re.I)


# ----------------------------------------------------------------------------- what each bar says
def bar_info(m):
    """dict(fwd, back (times or None), ending (set of pass numbers or None), dacapo, dalsegno, tocoda, fine, segno, coda)."""
    info = dict(fwd=False, back=None, ending=None, ending_event=None, dacapo=False, dalsegno=None, tocoda=None, fine=False,
                segno=None, coda=None)
    for b in m.findall('barline'):
        loc = b.get('location', 'right')
        r = b.find('repeat')
        if r is not None:
            if r.get('direction') == 'forward':
                info['fwd'] = True
            else:
                info['back'] = int(r.get('times') or 2)
        e = b.find('ending')
        if e is not None:
            nums = {int(x) for x in re.findall(r'\d+', e.get('number', ''))}
            info.setdefault('events', []).append((loc, e.get('type'), nums))
    for s in m.iter('sound'):
        if 'dacapo' in s.attrib and s.get('dacapo') == 'yes':
            info['dacapo'] = True
        if 'fine' in s.attrib:
            info['fine'] = True
        for k in ('dalsegno', 'tocoda', 'segno', 'coda'):
            if k in s.attrib:
                info[k] = s.get(k)
    return info


def read_structure(part):
    """[bar info] for the measures of one part, with each volta's pass numbers spread over the bars it covers."""
    infos = [bar_info(m) for m in part.findall('measure')]
    current = None
    for inf in infos:
        for loc, typ, nums in inf.get('events', []):
            if loc == 'left' and typ == 'start':
                current = nums
        inf['ending'] = set(current) if current is not None else None
        for loc, typ, nums in inf.get('events', []):
            if loc == 'right' and typ in ('stop', 'discontinue'):
                current = None
            if loc == 'left' and typ in ('stop', 'discontinue'):
                current = None
    return infos


# ----------------------------------------------------------------------------- playback order
def play_order(infos):
    """Indexes of the bars in the order they are played, and a list of warnings."""
    n = len(infos)
    segnos = {inf['segno']: i for i, inf in enumerate(infos) if inf['segno']}
    codas = {inf['coda']: i for i, inf in enumerate(infos) if inf['coda']}
    order, warns = [], []
    i, start, pass_, jumped, from_repeat = 0, 0, 1, False, False
    taken = {}
    steps = 0
    while i < n:
        steps += 1
        if steps > 20 * n:
            warns.append("playback did not finish (stopped after %d steps); check the repeats" % steps)
            break
        inf = infos[i]
        if inf['ending'] is not None:
            if (not jumped and pass_ not in inf['ending']) or (jumped and inf['ending'] == {1}):
                i += 1
                continue
        if inf['fwd'] and not from_repeat:
            start, pass_ = i, 1
        from_repeat = False
        order.append(i)
        if jumped and inf['fine']:
            break
        if jumped and inf['tocoda']:
            if inf['tocoda'] in codas:
                i = codas[inf['tocoda']]
                continue
            warns.append(f"bar {i + 1}: To Coda '{inf['tocoda']}' has no matching coda")
        if inf['back'] and not jumped:
            if taken.get(i, 0) < inf['back'] - 1:
                taken[i] = taken.get(i, 0) + 1
                pass_ += 1
                i, from_repeat = start, True
                continue
            pass_, start = 1, i + 1
        if inf['dacapo'] and not jumped:
            jumped, i, start = True, 0, 0
            continue
        if inf['dalsegno'] and not jumped:
            if inf['dalsegno'] in segnos:
                jumped, i = True, segnos[inf['dalsegno']]
                continue
            warns.append(f"bar {i + 1}: D.S. '{inf['dalsegno']}' has no matching segno")
        i += 1
    played = set(order)
    gone = [k + 1 for k in range(n) if k not in played]
    if gone:
        warns.append("never played (no pass reaches them): bar(s) " + ranges(gone))
    for k, f in enumerate(infos):
        if f['back'] and (f['dalsegno'] or f['dacapo']):
            warns.append(f"bar {k + 1}: a repeat sign and a D.S./D.C. on the same bar; played repeat first, then the jump (check it is what you mean)")
    jumps = [k + 1 for k, f in enumerate(infos) if f['dalsegno'] or f['dacapo']]
    if jumps and not any(f['tocoda'] or f['fine'] for f in infos):
        warns.append(f"D.S./D.C. at bar {jumps[0]} but no To Coda or Fine: after the jump the piece plays on to the end of the written bars")
    return order, warns


def ranges(bars):
    """[1,2,3,7,8] -> '1-3, 7-8' (bars are 1-based numbers)."""
    out, s, prev = [], None, None
    for b in bars:
        if s is None:
            s = prev = b
        elif b == prev + 1:
            prev = b
        else:
            out.append((s, prev))
            s = prev = b
    if s is not None:
        out.append((s, prev))
    return ", ".join(f"{a}" if a == b else f"{a}-{b}" for a, b in out)


# ----------------------------------------------------------------------------- writing the unrolled part
def effective_signatures(part):
    """(fifths, beats, beat-type) in force at each bar of the part."""
    cur = [None, None, None]
    out = []
    for m in part.findall('measure'):
        for at in m.findall('attributes'):
            if at.findtext('key/fifths') is not None:
                cur[0] = at.findtext('key/fifths')
            if at.findtext('time/beats') is not None:
                cur[1], cur[2] = at.findtext('time/beats'), at.findtext('time/beat-type')
        out.append(tuple(cur))
    return out


def clean_measure(m):
    """Drop repeat/ending barlines and every jump mark from a copied bar."""
    for b in list(m.findall('barline')):
        if b.find('repeat') is not None or b.find('ending') is not None:
            m.remove(b)
    for p in m.findall('print'):
        m.remove(p)
    for d in list(m.findall('direction')):
        for dt in list(d.findall('direction-type')):
            words = " ".join((w.text or '') for w in dt.iter('words'))
            if dt.find('segno') is not None or dt.find('coda') is not None or (words.strip() and JUMP_WORDS.match(words)):
                d.remove(dt)
        for s in d.findall('sound'):
            for a in JUMP_ATTRS:
                s.attrib.pop(a, None)
            if not s.attrib:
                d.remove(s)
        if d.find('direction-type') is None and d.find('sound') is None:
            m.remove(d)


def cut_ties(m, kind):
    """Remove a tie that has nowhere to land: 'start' on the bar's last notes, 'stop' on its first."""
    notes = [n for n in m.findall('note') if n.find('rest') is None]
    if not notes:
        return
    group = [notes[-1]] if kind == 'start' else [notes[0]]
    # a chord: every note of the final (or first) chord
    pos = list(m).index(group[0])
    kids = list(m)
    if kind == 'start':
        j = pos - 1
        while j >= 0 and kids[j].tag == 'note' and kids[j + 1].find('chord') is not None:
            group.append(kids[j])
            j -= 1
    else:
        j = pos + 1
        while j < len(kids) and kids[j].tag == 'note' and kids[j].find('chord') is not None:
            group.append(kids[j])
            j += 1
    for nt in group:
        for tie in nt.findall('tie'):
            if tie.get('type') == kind:
                nt.remove(tie)
        nots = nt.find('notations')
        if nots is not None:
            for td in nots.findall('tied'):
                if td.get('type') == kind:
                    nots.remove(td)
            if len(nots) == 0:
                nt.remove(nots)


def unroll_part(part, order, sigs):
    new = ET.Element('part')
    new.attrib.update(part.attrib)
    src = part.findall('measure')
    prev_sig = None
    for k, i in enumerate(order):
        m = copy.deepcopy(src[i])
        clean_measure(m)
        m.set('number', str(k + 1))
        if k + 1 < len(order) and order[k + 1] != i + 1:
            cut_ties(m, 'start')
        if k > 0 and order[k - 1] != i - 1:
            cut_ties(m, 'stop')
        sig = sigs[i]
        if k > 0 and sig != prev_sig:
            at = m.find('attributes')
            if at is None:
                at = ET.Element('attributes')
                m.insert(0, at)
            for tag in ('key', 'time'):
                for e in at.findall(tag):
                    at.remove(e)
            pos = 1 if at.find('divisions') is not None else 0
            if sig[0] is not None:
                key = ET.Element('key')
                ET.SubElement(key, 'fifths').text = sig[0]
                at.insert(pos, key)
                pos += 1
            if sig[1] is not None:
                t = ET.Element('time')
                ET.SubElement(t, 'beats').text = sig[1]
                ET.SubElement(t, 'beat-type').text = sig[2]
                at.insert(pos, t)
        prev_sig = sig
        if k == len(order) - 1:
            for b in m.findall('barline'):
                if b.get('location', 'right') == 'right':
                    m.remove(b)
            bl = ET.SubElement(m, 'barline')
            bl.set('location', 'right')
            ET.SubElement(bl, 'bar-style').text = 'light-heavy'
        new.append(m)
    return new


def read_mxl(path):
    with zipfile.ZipFile(path) as z:
        rf = ET.fromstring(z.read('META-INF/container.xml')).find('.//rootfile').get('full-path')
        return ET.fromstring(z.read(rf))


def unroll(src, out_dir=None):
    """Write "<stem> v2.mxl" (beside src, or in out_dir). Returns (output path, bars before, bars after, play order, warnings)."""
    root = read_mxl(src)
    parts = root.findall('part')
    infos = read_structure(parts[0])
    order, warns = play_order(infos)
    if not any(i['fwd'] or i['back'] or i['ending'] or i['dacapo'] or i['dalsegno'] or i['tocoda'] or i['fine'] for i in infos):
        warns.append("nothing to unroll: no repeats, endings or jumps found")
    for k, part in enumerate(parts):
        new = unroll_part(part, order, effective_signatures(part))
        root.remove(part)
        root.append(new)
    stem = os.path.splitext(os.path.basename(src))[0]
    out = os.path.join(out_dir or os.path.dirname(os.path.abspath(src)), f"{stem} v2.mxl")
    write_mxl(root, out)
    return out, len(infos), len(order), order, warns


def main():
    args = sys.argv[1:]
    out_dir = None
    if '--out' in args:
        k = args.index('--out')
        out_dir = args[k + 1] if k + 1 < len(args) else sys.exit("--out needs a folder")
        del args[k:k + 2]
    if not args:
        sys.exit(__doc__.split('\n\n')[0])
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    for f in args:
        out, n0, n1, order, warns = unroll(os.path.abspath(f), out_dir)
        print(f"{os.path.basename(out)}: {n0} bars -> {n1}\n  order: {seq(order)}")
        for w in warns:
            print("  CHECK:", w)


def seq(order):
    """The play order as runs of consecutive written bars: [0,1,2,0,1,3] -> '1-3, 1-2, 4'."""
    out, s, prev = [], None, None
    for i in order:
        b = i + 1
        if s is None:
            s = prev = b
        elif b == prev + 1:
            prev = b
        else:
            out.append((s, prev))
            s = prev = b
    if s is not None:
        out.append((s, prev))
    return ", ".join(f"{a}" if a == b else f"{a}-{b}" for a, b in out)


if __name__ == '__main__':
    main()
