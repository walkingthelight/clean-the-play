"""A crash while filing plays leaves no filed play without a log row and no half-written log. Invented files only."""
import os
import pathlib
import subprocess
import sys
import tempfile
import textwrap
import unittest

from clean_the_play import ledger

SRC = str(pathlib.Path(__file__).resolve().parent.parent / 'src')
CHILD = textwrap.dedent('''
    import os, sys
    from unittest import mock
    from clean_the_play import run as R
    d, where = sys.argv[1], sys.argv[2]
    real = R.file_play

    def killed_after_the_move(*a):
        real(*a)
        os._exit(9)

    def stats(bench, paths, out, reports, report_path=None, stems=None, dedupe_dir=None):
        return [{'play': os.path.basename(p), 'output': 'x', 'bars': 4, 'skipped': 0} for p in paths]

    patches = [mock.patch.object(R, 'process_paths', stats), mock.patch.object(R.bench_convert, 'resolve', lambda *a, **k: set()),
               mock.patch.object(R, 'quality', lambda *a: 'ok')]
    if where == 'move':
        patches.append(mock.patch.object(R, 'file_play', killed_after_the_move))
    else:
        patches.append(mock.patch.object(os, 'replace', lambda *a: os._exit(9)))
    for p in patches:
        p.start()
    R.run_pending(False, d + '/out', d + '/reports', d + '/log.md', d + '/plays', d + '/bench', d + '/filed')
''')


class KilledWhileFiling(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = pathlib.Path(t.name)
        for n in ('plays', 'bench'):
            (self.d / n).mkdir()
        (self.d / 'bench' / 'first-song_benchmark.mxl').write_bytes(b'b')
        for n in ('first-song_play.mid', 'first-song_play2.mid'):
            (self.d / 'plays' / n).write_bytes(n.encode())

    def killed(self, where):
        r = subprocess.run([sys.executable, '-c', CHILD, str(self.d), where], capture_output=True, text=True,
                           env={**os.environ, 'PYTHONPATH': SRC, 'PYTHONDONTWRITEBYTECODE': '1'})
        self.assertEqual(r.returncode, 9, r.stdout + r.stderr)

    def test_every_filed_play_has_its_row(self):
        self.killed('move')
        filed = sorted(p.name for p in (self.d / 'filed').iterdir())
        self.assertEqual(len(filed), 1)
        self.assertEqual([r['Play'] for r in ledger.read_log(str(self.d / 'log.md'))], filed)

    def test_a_kill_while_saving_the_log_leaves_the_old_log_whole(self):
        ledger.append_rows(str(self.d / 'log.md'), [{'Processed': '2026-01-01 09:00', 'Play': 'earlier 260101.mid'}])
        before = (self.d / 'log.md').read_bytes()
        self.killed('save')
        self.assertEqual((self.d / 'log.md').read_bytes(), before)
        self.assertEqual(len(list((self.d / 'plays').iterdir())), 2)           # not moved before its row is saved


class LogFile(unittest.TestCase):
    def test_a_linked_log_stays_a_link_and_keeps_its_mode(self):
        with tempfile.TemporaryDirectory() as t:
            real, link = pathlib.Path(t, 'real.md'), pathlib.Path(t, 'log.md')
            ledger.append_rows(str(real), [{'Processed': '2026-01-01 09:00', 'Play': 'a'}])
            real.chmod(0o640)
            link.symlink_to(real)
            ledger.append_rows(str(link), [{'Processed': '2026-01-01 09:00', 'Play': 'b'}])
            self.assertTrue(link.is_symlink())
            self.assertEqual([r['Play'] for r in ledger.read_log(str(real))], ['a', 'b'])
            self.assertEqual(real.stat().st_mode & 0o777, 0o640)

    def test_two_runs_writing_at_once_lose_no_row(self):
        add = textwrap.dedent('''
            import sys
            from clean_the_play import ledger
            for i in range(60):
                ledger.append_rows(sys.argv[1], [{'Processed': '2026-01-01 09:00', 'Play': f'{sys.argv[2]}{i}'}])
        ''')
        with tempfile.TemporaryDirectory() as t:
            log = str(pathlib.Path(t, 'log.md'))
            ledger.append_rows(log, [])
            env = {**os.environ, 'PYTHONPATH': SRC, 'PYTHONDONTWRITEBYTECODE': '1'}
            for r in [subprocess.Popen([sys.executable, '-c', add, log, who], env=env) for who in 'abc']:
                self.assertEqual(r.wait(), 0)
            self.assertEqual(len(ledger.read_log(log)), 180)

    def test_a_read_only_log_is_refused_not_replaced(self):
        with tempfile.TemporaryDirectory() as t:
            log = pathlib.Path(t, 'log.md')
            ledger.append_rows(str(log), [])
            log.chmod(0o444)
            before = log.read_bytes()
            with self.assertRaises(PermissionError):
                ledger.append_rows(str(log), [{'Play': 'a'}])
            self.assertEqual(log.read_bytes(), before)


if __name__ == '__main__':
    unittest.main()
