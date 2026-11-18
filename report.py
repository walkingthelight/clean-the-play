"""Markdown report for one run: one benchmark, any number of MIDI files.

Project: Clean the Play (melody-anchored MIDI transcription)
Status: active
Needs: stdlib only
"""
KEYS = {-7: 'C-flat', -6: 'G-flat', -5: 'D-flat', -4: 'A-flat', -3: 'E-flat', -2: 'B-flat', -1: 'F', 0: 'C',
        1: 'G', 2: 'D', 3: 'A', 4: 'E', 5: 'B', 6: 'F-sharp', 7: 'C-sharp'}


def take_spans(A, flat):
    """'m2-m9' style spans for the notated runs of one take, in score-bar labels."""
    out = []
    for r in A['runs']:
        if len(r) < 3:
            continue
        a, b = flat[A['kof'][r[0]]]['measure'], flat[A['kof'][r[-1]]]['measure']
        f = lambda x: x if x == 'pickup' else f"m{x}"
        out.append(f(a) if a == b else f"{f(a)}-{f(b)}")
    return out


def quality(skipped, total):
    """Skip-rate context (Carlos, 2026-11-07; guidance, not rules): under 10% excellent, up to 20% good,
    up to 25% not great but usable, up to 40% shaky, above 40% bad (a loss)."""
    if not total:
        return "no bars"
    pct = 100.0 * skipped / total
    band = ("excellent" if pct < 10 else "good" if pct <= 20 else "not great, usable" if pct <= 25
            else "shaky" if pct <= 40 else "bad")
    return f"{pct:.0f}% skipped: {band}"


def make_report(bench_name, measures, results):
    """results: list of dict(stem, insts, off, takes (list of span lists), log)."""
    m0 = measures[0]
    meters = sorted({(m['beats'], m['beat_type']) for m in measures})
    pick = [m for m in measures if m['implicit']]
    L = [f"# Melody-anchored transcription: {bench_name}\n",
         f"Benchmark: *{bench_name}.mxl* ({len(measures)} bars"
         + (f", including a {pick[0]['len']:g}-beat pickup" if pick else "")
         + f", {', '.join(f'{a}/{b}' for a, b in meters)}, {KEYS.get(m0['fifths'], '?')} major/minor key signature"
         + ", melody only; chord symbols ignored).\n",
         "## How each file was read\n",
         "- The live MIDI is compared only against this benchmark. Takes are never compared with each other.",
         "- Notes at MIDI 96 and above are take markers: they are never notated, and three or more close together start a new take at the benchmark's first bar. Between two takes the output has two marker bars: in the transcription a C major chord (C4 E4 G4) filling the first bar, then an empty bar; in the benchmark part two empty bars. They are not counted in the bar totals below.",
         "- Each melody note is located in the live take as a chord whose top note matches it. That chord is placed at the melody note's exact beat; bass and inner notes struck within 0.25 s before it (or quietly after it) join the chord.",
         "- Repeats, restarts and skipped notes are allowed: the output is unrolled in performance order, and each bar is labelled `= score m.N` when it differs from its output number. Repeat signs and endings in the benchmark are not interpreted; bars are matched as written.",
         "- A bar is **skipped** (blank, labelled with the reason) when: fewer than 60% of its melody notes were found with the right pitch; its melody-anchored chords sit more than 1 felt beat from steady local tempo; or extra notes cannot be placed without colliding with melody-anchored chords. The next bar restarts alignment from scratch.",
         "- Wrong notes, missing melody notes and extra chords are kept/flagged, not corrected. Chords are capped at 4 notes. Note lengths are rounded to eighths (min. eighth), cut off at the next chord.\n"]
    for r in results:
        insts = r['insts']
        n_ok = sum(1 for x in insts if x['ok'])
        L.append(f"## {r['stem']}\n")
        if not insts:
            L.append("No bars could be aligned to the benchmark.\n")
        else:
            tk = " | ".join(f"take {i}: " + ", ".join(sp) for i, sp in enumerate([t for t in r['takes'] if t], 1))
            L.append(f"{len(insts)} bars out, **{n_ok} notated, {len(insts) - n_ok} skipped** "
                     f"({quality(len(insts) - n_ok, len(insts))}). Notes matched by pitch class, octave as played. Takes found: {tk}.\n")
            L.append("| Out | Score | Result | Melody notes found | Notes |")
            L.append("|---|---|---|---|---|")
            brk = set(r.get('breaks') or ())
            out_n = 0
            for i, m in enumerate(insts, 1):
                if (i - 1) in brk:
                    L.append(f"| {out_n + 1}-{out_n + 2} | - | take marker | - | new take follows |")
                    out_n += 2
                out_n += 1
                res = "notated" if m['ok'] else "**skipped**"
                notes = []
                if not m['ok']:
                    notes.append("; ".join(m['reasons']))
                notes.extend(m['flags'])
                big = [e for e in m['early'] if float(e.split()[-1][:-1]) >= 0.75]
                if big and m['ok']:
                    notes.append("timing: " + ", ".join(big))
                if m.get('pause'):
                    notes.append(m['pause'])
                if m['ok'] and m['n_expected'] == 0 and not m['events']:
                    notes.append("no melody attack in this bar")
                matched = f"{m['n_good']}/{m['n_expected']}" if m['n_expected'] else "-"
                L.append(f"| {out_n} | {m['score_m']} | {res} | {matched} | {'; '.join(notes)} |")
        if r['log']:
            L.append("")
            L.append("Stray notes handled: " + " / ".join(r['log']))
        L.append("")
    return "\n".join(L) + "\n"
