"""`--regenerate --list` shows what would be redone and writes nothing. Invented files only."""
import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from clean_the_play import bench_convert, paths, run


def snapshot(root):
    return {str(p.relative_to(root)): (p.read_bytes() if p.is_file() else None, p.stat().st_mtime_ns) for p in sorted(root.rglob('*'))}


class RegenerateList(unittest.TestCase):
    def run_main(self, *argv):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            for sub in ('plays', 'bench', 'out/_best'):
                (d / sub).mkdir(parents=True)
            (d / 'bench' / 'first-song_benchmark.mscz').write_bytes(b'invented')
            for name in ('first-song 990101.mid', 'first-song 990101_2.mid', 'second-song 990101.mid'):
                (d / 'plays' / name).write_bytes(b'invented')
            for name in ('out/first-song 990101.mxl', 'out/_best/first-song 990101_2.mxl'):
                (d / name).write_text('old transcript')
            before, out = snapshot(d), io.StringIO()
            with mock.patch.multiple(paths, CLEAN_THE_PLAY_PLAYS=d / 'plays', CLEAN_THE_PLAY_BENCHMARKS=d / 'bench',
                                     CLEAN_THE_PLAY_TRANSCRIPTS=d / 'out', CLEAN_THE_PLAY_DEDUPES=d / 'dedupe',
                                     CLEAN_THE_PLAY_REPORTS=d / 'reports'), \
                    mock.patch.object(bench_convert, 'resolve') as convert, mock.patch.object(run, 'process_paths') as process, \
                    mock.patch.object(sys, 'argv', ['run', *argv]), contextlib.redirect_stdout(out):
                try:
                    run.main()
                except SystemExit as e:
                    self.assertIn(e.code, (0, None), e.code)
            self.assertEqual(snapshot(d), before)
            convert.assert_not_called()
            process.assert_not_called()
            return out.getvalue()

    def test_lists_every_song_and_changes_nothing(self):
        out = self.run_main('--regenerate', '--list')
        for name in ('first-song 990101.mid', 'first-song 990101_2.mid', 'second-song 990101.mid', 'no benchmark'):
            self.assertIn(name, out)
        self.assertIn('would regenerate 2 play(s) of 1 song(s)', out)

    def test_lists_only_the_songs_named(self):
        out = self.run_main('--regenerate', '--list', 'first-song')
        self.assertIn('first-song 990101.mid', out)
        self.assertNotIn('second-song', out)


class BatchAndSingleList(unittest.TestCase):
    def run_main(self, names, *argv):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d) / 'in'
            folder.mkdir()
            for name in names:
                (folder / name).write_bytes(b'invented')
            before, out = snapshot(Path(d)), io.StringIO()
            with mock.patch.object(bench_convert, 'resolve') as convert, mock.patch.object(run, 'process_paths') as process, \
                    mock.patch.object(sys, 'argv', ['run', *argv, str(folder), *(['--out', str(Path(d) / 'out')] if '--batch' in argv else [])]), \
                    contextlib.redirect_stdout(out):
                run.main()
            self.assertEqual(snapshot(Path(d)), before)
            convert.assert_not_called()
            process.assert_not_called()
            return out.getvalue()

    def test_batch_lists_and_writes_nothing(self):
        out = self.run_main(('first_benchmark.mscz', 'first_play.mid', 'second_benchmark.mxl', 'second_play2.mid'), '--batch', '--list')
        for name in ('first_benchmark.mscz', 'first_play.mid', 'second_benchmark.mxl', 'second_play2.mid'):
            self.assertIn(name, out)

    def test_single_folder_lists_and_writes_nothing(self):
        out = self.run_main(('first_benchmark.mscz', 'take.mid'), '--list')
        for name in ('first_benchmark.mscz', 'take.mid'):
            self.assertIn(name, out)


if __name__ == '__main__':
    unittest.main()
