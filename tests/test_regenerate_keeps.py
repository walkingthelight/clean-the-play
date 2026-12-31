"""`--regenerate` sets a play's old files aside, and deletes none, when the play stops lining up. Invented files only."""
import contextlib
import io
import pathlib
import tempfile
import unittest
from unittest import mock

from clean_the_play import run as R


class SetAside(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = pathlib.Path(t.name)
        for n in ('plays', 'bench', 'out/_best', 'dedupes', 'reports'):
            (self.d / n).mkdir(parents=True)
        (self.d / 'plays' / 'first-song 260101.mid').write_bytes(b'm')
        (self.d / 'bench' / 'first-song_benchmark.mxl').write_bytes(b'b')
        self.old = {'out/first-song 260101.mxl': b'plain', 'out/_best/first-song 260101.mxl': b'kept',
                    'dedupes/first-song 260101 dedup.mxl': b'dedup'}
        for n, data in self.old.items():
            (self.d / n).write_bytes(data)

    def regen(self):
        d = self.d
        stats = [{'play': 'first-song 260101', 'output': '', 'bars': 0, 'skipped': 0}]
        with mock.patch.object(R.bench_convert, 'resolve', lambda ps, strict=False: set(ps)), \
                mock.patch.object(R, 'process_paths', lambda *a, **k: stats), contextlib.redirect_stdout(io.StringIO()) as out:
            R.regenerate(str(d / 'plays'), str(d / 'bench'), str(d / 'out'), str(d / 'dedupes'), str(d / 'reports'))
        return out.getvalue()

    def files(self):
        return sorted(p.read_bytes() for n in ('out', 'dedupes') for p in (self.d / n).rglob('*') if p.is_file())

    def test_nothing_is_deleted_and_it_says_where_they_went(self):
        said = self.regen()
        self.assertEqual(self.files(), sorted(self.old.values()))
        for n in self.old:
            self.assertFalse((self.d / n).exists(), n)                     # not left looking current
        self.assertIn('_set_aside', said)
        self.assertEqual(len(list((self.d / 'out' / '_set_aside').glob('*/_best/*.mxl'))), 1)

    def test_a_second_run_does_not_cover_the_first(self):
        self.regen()
        for n, data in self.old.items():
            (self.d / n).write_bytes(data + b'2')
        self.regen()
        self.assertEqual(len(self.files()), 6)


if __name__ == '__main__':
    unittest.main()
