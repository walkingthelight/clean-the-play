"""Markdown report for one run: one benchmark, any number of MIDI files.

"""
KEYS = {-7: 'C-flat', -6: 'G-flat', -5: 'D-flat', -4: 'A-flat', -3: 'E-flat', -2: 'B-flat', -1: 'F', 0: 'C',
        1: 'G', 2: 'D', 3: 'A', 4: 'E', 5: 'B', 6: 'F-sharp', 7: 'C-sharp'}


def quality(skipped, total):
    """Skip-rate context (guidance, not rules): under 10% excellent, up to 20% good,
    up to 25% not great but usable, up to 40% shaky, above 40% bad (a loss)."""
    if not total:
        return "no bars"
    pct = 100.0 * skipped / total
    band = ("excellent" if pct < 10 else "good" if pct <= 20 else "not great, usable" if pct <= 25
            else "shaky" if pct <= 40 else "bad")
    return f"{pct:.0f}% skipped: {band}"


def make_report(bench_name, measures, results):
    """results: list of dict(stem, insts, staves, off, log)."""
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
         "- Notes at MIDI 96 and above are take markers: they are never notated, and three or more close together start a new take. So does any silence of more than 4 seconds.",
         "- The output is a stack: the benchmark once, then one single-treble-staff part per take (`Take N`), every part bar for bar under the benchmark, so bar N of each take is the benchmark's bar N. A bar a take did not play is a full-bar rest. The benchmark must be unrolled (no repeats, endings or jumps); one that is not is refused.",
         "- A take that comes back to bars it already played (a restart with no marker) puts that stretch on a shared `Scrap` staff, labelled with the take it came from. A stretch of fewer than 6 bars gets no staff of its own: it is logged, and its notes go on the `Unique` staff.",
         "- Each melody note is located in the live take as a chord whose top note matches it. That chord is placed at the melody note's exact beat; bass and inner notes struck within 0.25 s before it (or quietly after it) join the chord.",
         "- A take may start late, jump ahead or stop early; the bars it did not play stay empty.",
         "- What is played before a take picks up the melody or after it leaves it goes on the `Unique` staff at the bottom, at the tempo of the nearest stretch of melody; notes outside the score get unnumbered bars.",
         "- What is played while the melody's last note is held is kept, up to that note's written end.",
         "- A bar is **skipped** (blank, labelled with the reason) when: fewer than 60% of its melody notes were found with the right pitch; its melody-anchored chords sit more than 1 felt beat from steady local tempo; or extra notes cannot be placed without colliding with melody-anchored chords. The next bar restarts alignment from scratch.",
         "- Wrong notes, missing melody notes and extra chords are kept/flagged, not corrected. Chords are capped at 4 notes. Note lengths are rounded to eighths (min. eighth), cut off at the next chord.\n"]
    for r in results:
        insts = r['insts']
        n_ok = sum(1 for x in insts if x['ok'])
        L.append(f"## {r['stem']}\n")
        if not insts:
            L.append("No bars could be aligned to the benchmark.\n")
        else:
            L.append(f"{len(insts)} bars out on {len(r['staves'])} staff/staves, **{n_ok} notated, {len(insts) - n_ok} skipped** "
                     f"({quality(len(insts) - n_ok, len(insts))}). Notes matched by pitch class, octave as played.\n")
            for st in r['staves']:
                bars = [st['bars'][k] for k in sorted(st['bars'])]
                ok = sum(1 for x in bars if x['ok'])
                L.append(f"### {st['name']} ({len(bars)} bars, {ok} notated)\n")
                L.append("| Score | Result | Melody notes found | Notes |")
                L.append("|---|---|---|---|")
                for m in bars:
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
                    L.append(f"| {m['score_m']} | {res} | {matched} | {'; '.join(notes)} |")
                L.append("")
        if any((r.get('outside') or {}).values()):
            o = r['outside']
            L.append(f"On the Unique staff, from before or after a take's stretch of the melody: {o['inside']} notes inside the score, "
                     f"{o['before']} before its first bar and {o['after']} after its last.")
        if r['log']:
            L.append("")
            L.append("Stray notes handled: " + " / ".join(r['log']))
        L.append("")
    return "\n".join(L) + "\n"
