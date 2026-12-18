"""The Greensleeves example: the generator writes the committed inputs byte for byte, and the pipeline reads them."""
import importlib.util
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from clean_the_play import align_lib  # noqa: E402

EXAMPLE = ROOT / 'examples' / 'greensleeves'
spec = importlib.util.spec_from_file_location('make_example', EXAMPLE / 'make_example.py')
make_example = importlib.util.module_from_spec(spec)
spec.loader.exec_module(make_example)


class Greensleeves(unittest.TestCase):
    def test_generator_reproduces_the_committed_inputs(self):
        with tempfile.TemporaryDirectory() as d:
            sys.argv = ['make_example.py', d]
            make_example.main()
            for f in sorted((EXAMPLE / 'inputs').iterdir()):
                if f.suffix == '.mid':
                    self.assertEqual((Path(d) / f.name).read_bytes(), f.read_bytes(), f.name)
                else:                                              # the .mxl is a zip; compare the score inside
                    a, b = zipfile.ZipFile(Path(d) / f.name), zipfile.ZipFile(f)
                    self.assertEqual(a.read(a.namelist()[-1]), b.read(b.namelist()[-1]))

    def test_benchmark_is_a_valid_unrolled_6_8_score(self):
        with tempfile.TemporaryDirectory() as d:
            z = zipfile.ZipFile(EXAMPLE / 'inputs' / 'greensleeves_benchmark.mxl')
            p = Path(d) / 'b.xml'
            p.write_bytes(z.read(z.namelist()[-1]))
            _, _, measures, flat, _, _ = align_lib.parse_score(str(p))
        self.assertEqual((len(measures), measures[1]['beats'], measures[1]['beat_type']), (11, 6, 8))
        self.assertEqual(len(flat), 1 + 4 + 4 + 4 + 3 + 3 + 3 + 4 + 4 + 4 + 1)


if __name__ == '__main__':
    unittest.main()
