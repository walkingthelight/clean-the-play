"""Where Clean the Play reads and writes, and where MuseScore is.

Nothing here is tied to one machine. Each setting is looked up in this order: an environment variable, then the config file, then
the default.

    setting        environment variable   config key    default
    project dir    CTP_PROJECT_DIR        project_dir   ~/clean-the-play
    data dir       CTP_DATA_DIR           data_dir      <project dir>/working files
    audio dir      CTP_AUDIO_DIR          audio_dir     <data dir>/_full_audio     (full_to_mp3.py output)
    MuseScore 4    CTP_MUSESCORE          musescore     found on PATH or in the usual install folder

The config file is TOML, `~/.config/clean-the-play/config.toml` (or the file named by CTP_CONFIG):

    project_dir = "~/music/clean-the-play"
    audio_dir = "~/Music/full plays"

The project dir holds the run log and the benchmark matches; the data dir holds the folders the scripts read and write (benchmark
.mscz/.mxl and live .mid in; transcribed .mxl and reports out). Data never lives in the repository. To try things out on a scratch copy:

    CTP_PROJECT_DIR=/tmp/scratch python3 -m clean_the_play.run --pending --list
"""
import os
import shutil
import tomllib
from pathlib import Path


def _config():
    path = Path(os.environ.get("CTP_CONFIG", "~/.config/clean-the-play/config.toml")).expanduser()
    try:
        with open(path, "rb") as f:
            return tomllib.load(f)
    except FileNotFoundError:
        return {}


def _setting(env, key, default):
    value = os.environ.get(env) or _config().get(key)
    return Path(value).expanduser() if value else Path(default).expanduser()


def musescore_path():
    """The MuseScore 4 command-line program: CTP_MUSESCORE / config `musescore`, else the macOS app, else a name on PATH."""
    given = os.environ.get("CTP_MUSESCORE") or _config().get("musescore")
    if given:
        return str(Path(given).expanduser())
    mac = "/Applications/MuseScore 4.app/Contents/MacOS/mscore"
    if os.path.exists(mac):
        return mac
    return shutil.which("mscore") or shutil.which("musescore") or shutil.which("MuseScore4") or mac


CLEAN_THE_PLAY_PROJECT = _setting("CTP_PROJECT_DIR", "project_dir", "~/clean-the-play")   # run log, benchmark matches
CLEAN_THE_PLAY_TAKE_RULES = CLEAN_THE_PLAY_PROJECT / "take_rules.json"  # per-song voting rules for full_takes.py (optional)
CLEAN_THE_PLAY = _setting("CTP_DATA_DIR", "data_dir", CLEAN_THE_PLAY_PROJECT / "working files")   # benchmark .mscz/.mxl + live .mid in; transcriptions + reports out (subfolders are archives)
CLEAN_THE_PLAY_BATCH = CLEAN_THE_PLAY / "_to_be_processed"      # --pending input: plays waiting to be run; (--batch input: <song>_benchmark.mxl + <song>_play[N].mid)
CLEAN_THE_PLAY_TRANSCRIPTS = CLEAN_THE_PLAY / "_transcripts"    # --pending output: <song> <YYMMDD>.mxl
CLEAN_THE_PLAY_DEDUPES = CLEAN_THE_PLAY / "_dedupe_takes"       # --pending output: <name> dedup.mxl (Common + Unique staves; dedupe_takes.py)
CLEAN_THE_PLAY_FULL_TAKES = CLEAN_THE_PLAY / "_full_takes"      # <song> full.mscz: a song's recent plays combined (benchmark, Piano, Unique; full_takes.py)
CLEAN_THE_PLAY_QUARTET_ASSIGNMENT = CLEAN_THE_PLAY_FULL_TAKES / "quartet_assignment.csv"   # song -> instrument family (full_to_mp3 --quartet auto)
CLEAN_THE_PLAY_FULL_AUDIO = _setting("CTP_AUDIO_DIR", "audio_dir", CLEAN_THE_PLAY / "_full_audio")   # full_to_mp3.py output
CLEAN_THE_PLAY_REPORTS = CLEAN_THE_PLAY / "_reports"            # transcription reports are saved here
CLEAN_THE_PLAY_BENCHMARKS = CLEAN_THE_PLAY / "_benchmarks"      # --pending: benchmarks stay here, <song>_benchmark.mscz (or .mxl)
CLEAN_THE_PLAY_CACHE = CLEAN_THE_PLAY / "_benchmark_cache"      # .mscz benchmarks converted to .mxl (bench_convert.py); safe to delete
CLEAN_THE_PLAY_PLAYS = CLEAN_THE_PLAY / "_plays"                # --pending: plays are filed here once transcribed
CLEAN_THE_PLAY_MATCHES = CLEAN_THE_PLAY_PROJECT / "clean_the_play_matches.json"   # --matches: {play file: benchmark file}, written before a run
CLEAN_THE_PLAY_LOG = CLEAN_THE_PLAY_PROJECT / "clean_the_play_log.md"   # which plays have been processed, and when
