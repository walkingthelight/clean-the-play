"""extend_notes: P2 chords rounded down to the P1 note are lengthened; improvised and tuplet bars are left alone."""
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "py scripts" / "clean_the_play"))
import extend_notes as X  # noqa: E402


def note(step, d, type_, chord=False, rest=False, tuplet=False):
    pitch = '<rest/>' if rest else f'<pitch><step>{step}</step><octave>4</octave></pitch>'
    return (f'<note>{"<chord/>" if chord else ""}{pitch}<duration>{d}</duration><voice>1</voice><type>{type_}</type>'
            f'{"<time-modification><actual-notes>3</actual-notes><normal-notes>2</normal-notes></time-modification>" if tuplet else ""}</note>')


def score(p1, p2):
    attrs = '<attributes><divisions>4</divisions></attributes>'
    return ET.fromstring(f'<score-partwise><part id="P1"><measure number="1">{attrs}{p1}</measure></part>'
                         f'<part id="P2"><measure number="1">{attrs}{p2}</measure></part></score-partwise>')


class ExtendNotes(unittest.TestCase):
    def test_gap_is_filled(self):
        root = score(note('C', 8, 'half') + note('D', 8, 'half'),
                     note('C', 6, 'half') + note('E', 2, 'eighth', rest=True) + note('D', 8, 'half'))
        changes, _ = X.process_score(root)
        self.assertEqual(len(changes), 1)
        durs = [(n.findtext('duration'), n.findtext('type'), len(n.findall('dot'))) for n in root.findall('part')[1].iter('note')]
        self.assertEqual(durs, [('8', 'half', 0), ('8', 'half', 0)])

    def test_held_note_with_other_playing_is_left_alone(self):
        root = score(note('C', 16, 'whole'),
                     note('C', 4, 'quarter') + note('E', 2, 'eighth', rest=True) + note('G', 10, 'half'))
        changes, sk = X.process_score(root)
        self.assertEqual((changes, sk['held_improv']), ([], 1))

    def test_tuplet_is_left_alone(self):
        root = score(note('C', 8, 'half', tuplet=True) + note('D', 8, 'half'),
                     note('C', 6, 'half') + note('E', 2, 'eighth', rest=True) + note('D', 8, 'half'))
        changes, sk = X.process_score(root)
        self.assertEqual((changes, sk['tuplet']), ([], 1))

    def test_leftover_rest_and_bar_length(self):
        root = score(note('C', 4, 'quarter') + note('E', 4, 'quarter', rest=True) + note('G', 8, 'half'),
                     note('C', 2, 'eighth') + note('E', 6, 'eighth', rest=True) + note('G', 8, 'half'))
        X.process_score(root)
        notes = list(root.findall('part')[1].iter('note'))
        self.assertEqual(sum(int(n.findtext('duration')) for n in notes), 16)
        self.assertEqual([(n.find('rest') is not None, n.findtext('duration')) for n in notes],
                         [(False, '4'), (True, '4'), (False, '8')])


if __name__ == '__main__':
    unittest.main()
