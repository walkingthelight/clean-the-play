"""Take markers: three or more very high notes (MIDI 96 and above) close together mean "starting over".

Marker notes are never notated and never affect alignment. They split the file into takes. A silence of more than
PAUSE_NEW_TAKE_S between notes also starts a new take (split_on_pauses), marker or no marker.

Project: Clean the Play (melody-anchored MIDI transcription)
Status: active
Needs: stdlib only
"""
MARKER_MIN_PITCH = 96     # C7; nothing played for real goes this high
MARKER_GAP = 1.0          # s: high notes closer together than this belong to one marker
MARKER_MIN_NOTES = 3
PAUSE_NEW_TAKE_S = 4.0    # s: nothing sounding for longer than this = the player stopped; what follows is a new take


def split_takes(notes):
    """notes: (on, off, pitch, vel) tuples. Returns (takes, log); takes = non-empty lists of notes."""
    hi = sorted(n for n in notes if n[2] >= MARKER_MIN_PITCH)
    lo = sorted(n for n in notes if n[2] < MARKER_MIN_PITCH)
    groups = []
    for n in hi:
        if groups and n[0] - groups[-1][-1][0] <= MARKER_GAP:
            groups[-1].append(n)
        else:
            groups.append([n])
    log, starts = [], []
    for g in groups:
        if len(g) >= MARKER_MIN_NOTES:
            starts.append(g[0][0])
            log.append(f"{g[0][0]:.2f}s: take marker ({len(g)} high notes); new take")
        else:
            log.append(f"{g[0][0]:.2f}s: {len(g)} stray high note(s) (not a marker); ignored")
    takes = [[] for _ in range(len(starts) + 1)]
    for n in lo:
        takes[sum(1 for s in starts if s <= n[0])].append(n)
    return [t for t in takes if t], log


def split_on_pauses(takes, gap=PAUSE_NEW_TAKE_S):
    """Split each take wherever nothing sounds for more than `gap` seconds (a held note counts as sounding until it ends).
    Returns (takes, log)."""
    out, log = [], []
    for t in takes:
        t = sorted(t)
        cur, end = [], None
        for n in t:
            if cur and n[0] - end > gap:
                log.append(f"{n[0]:.2f}s: {n[0] - end:.1f} s of silence; new take")
                out.append(cur)
                cur, end = [], None
            cur.append(n)
            end = n[1] if end is None else max(end, n[1])
        if cur:
            out.append(cur)
    return out, log
