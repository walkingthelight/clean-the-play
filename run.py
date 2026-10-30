#!/usr/bin/env python3
"""Folder-driven runner.

Usage: python3 "py scripts/clean_the_play/run.py" [FOLDER]        (default: pa.paths.CLEAN_THE_PLAY)

FOLDER's top level holds exactly one benchmark .mxl and any number of .mid/.midi takes. Subfolders are
archives of finished work and are never read. Writes, into FOLDER:
  <midi stem>_transcribed.mxl           one per MIDI file
  <benchmark stem>_transcription_report.md

Project: Clean the Play (melody-anchored MIDI transcription)
Status: active
Needs: pip: mido; pa.paths
"""
import os
import sys
import tempfile
import zipfile
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))   # repo root, for pa.paths
from pa import paths  # noqa: E402
from align_lib import parse_score  # noqa: E402
from transcribe import analyse_file, build_instances, build_score, write_xml  # noqa: E402
from report import make_report, take_spans  # noqa: E402

CONTAINER = ('<?xml version="1.0" encoding="UTF-8"?>\n<container>\n  <rootfiles>\n'
             '    <rootfile full-path="{n}.musicxml" media-type="application/vnd.recordare.musicxml+xml"/>\n'
             '  </rootfiles>\n</container>\n')


def discover(folder):
    files = [f for f in sorted(os.listdir(folder)) if os.path.isfile(os.path.join(folder, f)) and not f.startswith('.')]
    mxls = [f for f in files if f.lower().endswith('.mxl') and not f.endswith('_transcribed.mxl')]
    mids = [f for f in files if f.lower().endswith(('.mid', '.midi'))]
    if len(mxls) != 1:
        sys.exit(f"Expected exactly one benchmark .mxl in {folder}, found {len(mxls)}: {mxls}")
    if not mids:
        sys.exit(f"No .mid/.midi files in {folder}")
    return mxls[0], mids


def unpack_score(mxl_path, dest):
    with zipfile.ZipFile(mxl_path) as z:
        root = ET.fromstring(z.read('META-INF/container.xml'))
        rf = root.find('.//rootfile').get('full-path')
        out = os.path.join(dest, 'score.xml')
        with open(out, 'wb') as f:
            f.write(z.read(rf))
    return out


def main():
    folder = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else str(paths.CLEAN_THE_PLAY))
    bench, mids = discover(folder)
    bstem = os.path.splitext(bench)[0]
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        root, part, measures, flat, fim, info = parse_score(unpack_score(os.path.join(folder, bench), tmp))
        title = root.find('work/work-title')
        title = title.text if title is not None else bstem
        for mf in mids:
            stem = os.path.splitext(mf)[0]
            off, As, flog = analyse_file(os.path.join(folder, mf), flat, fim)
            insts, log, takes = [], list(flog), []
            for A in As:
                ins, stray = build_instances(A, flat, measures)
                insts.extend(ins)
                log.extend(A['log'] + stray)
                takes.append(take_spans(A, flat))
            results.append(dict(stem=stem, insts=insts, off=off, takes=takes, log=log))
            if not insts:
                print(f"{stem}: nothing aligned; no output written")
                continue
            sc = build_score(measures, insts, f"{title} - {stem} (live transcription)", info)
            xml_path = os.path.join(tmp, f"{stem}_transcribed.musicxml")
            write_xml(sc, xml_path)
            with zipfile.ZipFile(os.path.join(folder, f"{stem}_transcribed.mxl"), 'w', zipfile.ZIP_DEFLATED) as z:
                z.writestr('META-INF/container.xml', CONTAINER.format(n=f"{stem}_transcribed"))
                z.write(xml_path, f"{stem}_transcribed.musicxml")
            n_ok = sum(1 for x in insts if x['ok'])
            print(f"{stem}: {len(insts)} bars out, {n_ok} notated, {len(insts) - n_ok} skipped, octave {off}, {len(As)} take(s)")
    rep = os.path.join(folder, f"{bstem}_transcription_report.md")
    with open(rep, 'w') as f:
        f.write(make_report(bstem, measures, results))
    print("report:", rep)


if __name__ == '__main__':
    main()
