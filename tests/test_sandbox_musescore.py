"""MuseScore through a sandbox's request folder (sandbox_musescore.py). A made-up stand-in answers; MuseScore is not started."""
import json
import os
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from clean_the_play import bench_convert, musescore, mxl_io, sandbox_musescore

XML = '<?xml version="1.0" encoding="UTF-8"?>\n<score-partwise version="4.0"/>\n'
MSS = '<museScore version="4.20"><Style><minNoteDistance>0.5</minNoteDistance></Style></museScore>'


class Answers(threading.Thread):
    """Answers requests as the runner does. A job whose input holds b"bad" fails its whole request."""

    def __init__(self, box, folder):
        super().__init__(daemon=True)
        self.box, self.folder, self.asked, self.stop = box, folder, [], threading.Event()

    def run(self):
        while not self.stop.is_set():
            for request in sorted(self.box.glob("*.request.json")):
                result = request.with_name(request.name.replace("request", "result"))
                if result.exists():
                    continue
                jobs = json.loads(request.read_text())["jobs"]
                self.asked.append(jobs)
                if any(b"bad" in (self.folder / j["in"]).read_bytes() for j in jobs):
                    answer = {"ok": False, "why": "MuseScore failed on a made-up file"}
                else:
                    for j in jobs:
                        self.make(j["type"], self.folder / j["out"])
                    answer = {"ok": True, "files": [j["out"] for j in jobs]}
                result.with_suffix(".partial").write_text(json.dumps(answer))
                result.with_suffix(".partial").rename(result)
            time.sleep(0.01)

    def make(self, kind, path):
        if kind == "mscz":
            with zipfile.ZipFile(path, "w") as z:
                z.writestr("result.mscx", '<Part id="1"><Instrument id="piano"/></Part><BeamMode>no</BeamMode>')
                z.writestr("score_style.mss", MSS)
        else:
            path.write_text(XML if kind == "musicxml" else "made-up audio")


class Made(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.top = Path(os.path.realpath(temp.name))
        self.tmp, self.run, self.songs = (self.top / n for n in ("tmp", "run", "songs"))
        for folder in (self.tmp / "musescore", self.run, self.songs):
            folder.mkdir(parents=True)
        env = mock.patch.dict(os.environ, {"HOME": str(self.tmp), "TMPDIR": str(self.tmp)})
        env.start()
        self.addCleanup(env.stop)
        was = os.getcwd()
        os.chdir(self.run)
        self.addCleanup(os.chdir, was)
        self.answers = Answers(self.tmp / "musescore", self.run)
        self.answers.start()
        self.addCleanup(self.answers.join)
        self.addCleanup(self.answers.stop.set)
        never = mock.patch("subprocess.run", side_effect=AssertionError("a program was started"))
        never.start()
        self.addCleanup(never.stop)

    def put(self, name, data="made up"):
        path = self.songs / name
        path.write_text(data)
        return path


class Requests(Made):
    def test_only_inside_such_a_sandbox(self):
        self.assertIsNotNone(sandbox_musescore.box())
        with mock.patch.dict(os.environ, {"HOME": str(self.top)}):
            self.assertIsNone(sandbox_musescore.box())
        (self.tmp / "musescore").rmdir()
        self.assertIsNone(sandbox_musescore.box())
        self.answers.stop.set()

    def test_a_score_gets_the_standard_style_and_no_song_name_leaves_the_script(self):
        source, target = self.put("The Tall Pines full.mxl"), self.songs / "The Tall Pines full.mscz"
        self.assertEqual(musescore.mxls_to_mscz([(source, target)], self.tmp), {target})
        with zipfile.ZipFile(target) as z:
            style = z.read("score_style.mss").decode()
            self.assertNotIn("BeamMode", z.read("result.mscx").decode())
        for value in ("<minNoteDistance>1.4<", "<lyricsMinDistance>1.6<", "<lyricsPosBelow>3<"):
            self.assertIn(value, style)
        self.assertNotIn("Pines", json.dumps(self.answers.asked))
        self.assertEqual(list(self.run.iterdir()), [])

    def test_a_benchmark_becomes_a_readable_mxl(self):
        source = self.put("The Tall Pines_benchmark.mscz")
        (made,) = bench_convert.resolve([str(source)], cache_dir=str(self.songs / "cache")).values()
        self.assertEqual(mxl_io.read_root(made).tag, "score-partwise")
        self.assertEqual(self.answers.asked[0][0]["type"], "musicxml")
        self.assertTrue(self.answers.asked[0][0]["out"].endswith(".musicxml"))

    def test_job_files_go_in_requests_of_twenty_at_most(self):
        jobs = [(self.put(f"{i}.mscz"), self.songs / f"{i}.mp3") for i in range(45)]
        musescore.run_jobs(jobs, self.tmp / "jobs.json")
        self.assertEqual([len(a) for a in self.answers.asked], [20, 20, 5])
        self.assertTrue(all(target.exists() for _, target in jobs))

    def test_one_bad_score_does_not_stop_the_rest_and_keeps_its_old_file(self):
        good, bad = self.put("a.mxl"), self.put("b.mxl", "bad")
        (self.songs / "b.mscz").write_text("old")
        made = musescore.mxls_to_mscz([(good, self.songs / "a.mscz"), (bad, self.songs / "b.mscz")], self.tmp)
        self.assertEqual(made, {self.songs / "a.mscz"})
        self.assertEqual((self.songs / "b.mscz").read_text(), "old")
        self.assertEqual(list(self.run.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
