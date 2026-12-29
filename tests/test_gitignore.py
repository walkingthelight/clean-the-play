"""Data files stay out of git, and nothing already tracked is ignored."""
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KINDS = ('mid', 'midi', 'mscz', 'mscx', 'mxl', 'musicxml', 'xml', 'pdf', 'db', 'sqlite', 'sqlite3', 'png')


def git(*args):
    return subprocess.run(["git", "-C", str(ROOT), "-c", "core.excludesFile=/dev/null", *args], capture_output=True, text=True)


class IgnoreList(unittest.TestCase):
    def test_data_files_are_ignored(self):
        for kind in KINDS:
            for name in (f"made-up.{kind}", f"some/folder/made-up.{kind}"):
                self.assertEqual(git("check-ignore", "-q", "--no-index", name).returncode, 0, name)

    def test_no_tracked_file_is_ignored(self):
        self.assertEqual(git("ls-files", "-ci", "--exclude-standard").stdout, "")


if __name__ == "__main__":
    unittest.main()
