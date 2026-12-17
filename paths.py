"""Filesystem locations for Clean the Play.

WORKING_FOLDER holds `projects in work/clean_the_play/`, the data folders the scripts read and write (benchmark .mscz/.mxl and
live .mid in; transcribed .mxl and reports out). Data never lives in this repo. Edit the default below to match your
machine, or point everything at a scratch copy with the CTP_WORKING_FOLDER environment variable:

    CTP_WORKING_FOLDER=/tmp/scratch python3 run.py --pending --list
"""
import os
from pathlib import Path

WORKING_FOLDER = Path(os.environ.get("CTP_WORKING_FOLDER", "/Users/carlosdeleon/_Claude Working Folder"))

CLEAN_THE_PLAY_PROJECT = WORKING_FOLDER / "projects in work" / "clean_the_play"   # --batch output (_transcribed.mxl)
CLEAN_THE_PLAY = CLEAN_THE_PLAY_PROJECT / "working files"   # benchmark .mscz/.mxl + live .mid in; _transcribed.mxl + report out (subfolders are archives)
CLEAN_THE_PLAY_BATCH = CLEAN_THE_PLAY / "_to_be_processed"      # --pending input: plays waiting to be run; (--batch input: <song>_benchmark.mxl + <song>_play[N].mid)
CLEAN_THE_PLAY_TRANSCRIPTS = CLEAN_THE_PLAY / "_transcripts"    # --pending output: <play>_transcribed.mxl
CLEAN_THE_PLAY_DEDUPES = CLEAN_THE_PLAY / "_dedupe_takes"            # --pending output: <name> dedup.mxl (Common + Unique staves; dedupe_takes.py)
CLEAN_THE_PLAY_FULL_TAKES = CLEAN_THE_PLAY / "_full_takes"        # <song> full.mxl: every take of every play of a song (Common / Rare / Unique staves; full_takes.py)
CLEAN_THE_PLAY_QUARTET_ASSIGNMENT = CLEAN_THE_PLAY_FULL_TAKES / "quartet_assignment.csv"   # song -> instrument family (full_to_mp3 --quartet auto)
CLEAN_THE_PLAY_FULL_AUDIO = Path("/Users/carlosdeleon/Library/Mobile Documents/com~apple~CloudDocs/My Arrangements/My Arrangements Audio/_full plays")   # full_to_mp3.py output (iCloud)
CLEAN_THE_PLAY_REPORTS = CLEAN_THE_PLAY / "_reports"            # transcription reports are saved here
CLEAN_THE_PLAY_BENCHMARKS = CLEAN_THE_PLAY / "_benchmarks"      # --pending: benchmarks stay here, <song>_benchmark.mscz (or .mxl)
CLEAN_THE_PLAY_CACHE = CLEAN_THE_PLAY / "_benchmark_cache"          # .mscz benchmarks converted to .mxl (bench_convert.py); safe to delete
CLEAN_THE_PLAY_PLAYS = CLEAN_THE_PLAY / "_plays"                # --pending: plays are filed here once transcribed
CLEAN_THE_PLAY_MATCHES = CLEAN_THE_PLAY_PROJECT / "clean_the_play_matches.json"   # --matches: {play file: benchmark file}, written before a run
CLEAN_THE_PLAY_LOG = CLEAN_THE_PLAY_PROJECT / "clean_the_play_log.md"   # which plays have been processed, and when
