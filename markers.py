"""Take markers: three or more very high notes (MIDI 96 and above) close together mean "starting over".

Marker notes are never notated and never affect alignment. They split the file into takes.

Project: Clean the Play (melody-anchored MIDI transcription)
Status: active
Needs: stdlib only
"""
MARKER_MIN_PITCH = 96     # C7; nothing played for real goes this high
MARKER_GAP = 1.0          # s: high notes closer together than this belong to one marker
MARKER_MIN_NOTES = 3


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
