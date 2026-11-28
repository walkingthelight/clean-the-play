"""Clean the Play: the pieces that decide what a bar becomes, on tiny synthetic inputs (no MIDI or score files).

  * score parsing: pickup bar length, bar starts, tie merging, 2/4 and felt beats, spelling from the score;
  * markers split a file into takes and are never notes;
  * the aligner follows a melody played an octave down and calls a repeated top note an extra;
  * slot resolution: an extra moves to a free eighth, or merges when none is free.

Run:  python3 -m unittest discover -s tests -v     (from the repo root; needs mido, see requirements.txt)
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import align_lib  # noqa: E402
import ledger  # noqa: E402
import dedupe_takes  # noqa: E402
import unroll_benchmark  # noqa: E402
import markers  # noqa: E402
import transcribe  # noqa: E402

SCORE = """<?xml version="1.0"?><score-partwise version="4.0"><part-list/><part id="P1">
<measure number="X1" implicit="yes"><attributes><divisions>4</divisions><key><fifths>-1</fifths></key>
<time><beats>2</beats><beat-type>4</beat-type></time></attributes>
<note><pitch><step>A</step><octave>4</octave></pitch><duration>3</duration></note>
<note><pitch><step>B</step><alter>-1</alter><octave>4</octave></pitch><duration>1</duration></note></measure>
<measure number="2"><note><pitch><step>D</step><octave>5</octave></pitch><duration>8</duration><tie type="start"/></note></measure>
<measure number="3"><note><pitch><step>D</step><octave>5</octave></pitch><duration>8</duration><tie type="stop"/></note></measure>
<measure number="4"><note><pitch><step>C</step><octave>5</octave></pitch><duration>8</duration></note></measure>
</part></score-partwise>"""


def score():
    d = tempfile.mkdtemp()
    p = Path(d) / "s.xml"
    p.write_text(SCORE)
    return align_lib.parse_score(str(p))


class ScoreParsing(unittest.TestCase):
    def test_pickup_meter_ties_and_spelling(self):
        root, part, ms, flat, fim, info = score()
        self.assertEqual([m["len"] for m in ms], [1.0, 2.0, 2.0, 2.0])
        self.assertEqual([m["start"] for m in ms], [0.0, 1.0, 3.0, 5.0])
        self.assertTrue(ms[0]["implicit"])
        self.assertEqual(ms[0]["label"], "pickup")
        self.assertEqual([len(m["attacks"]) for m in ms], [2, 1, 0, 1])      # tied bar has no attack
        self.assertEqual(flat[2]["dur"], 4.0)                                # the tie is one attack of 4 beats
        self.assertEqual(info["spell"][10], ("B", -1))                       # spelled as the score spells it
        self.assertEqual(info["fifths"], -1)

    def test_stacked_notes_in_the_benchmark_are_refused(self):
        d = tempfile.mkdtemp()
        p = Path(d) / "s.xml"
        p.write_text(SCORE.replace("<duration>8</duration></note></measure>\n</part>",
                                   "<duration>8</duration></note><note><chord/><pitch><step>E</step><octave>5</octave></pitch>"
                                   "<duration>8</duration></note></measure>\n</part>"))
        with self.assertRaises(SystemExit):
            align_lib.parse_score(str(p))

    def test_divisions_six_with_triplets_parse_to_quarter_beats(self):
        d = tempfile.mkdtemp()
        p = Path(d) / "s.xml"
        p.write_text('<?xml version="1.0"?><score-partwise version="4.0"><part-list/><part id="P1"><measure number="1">'
                     '<attributes><divisions>6</divisions><key><fifths>0</fifths></key><time><beats>2</beats><beat-type>4</beat-type></time></attributes>'
                     '<note><pitch><step>C</step><octave>5</octave></pitch><duration>4</duration></note>'
                     '<note><pitch><step>D</step><octave>5</octave></pitch><duration>4</duration></note>'
                     '<note><pitch><step>E</step><octave>5</octave></pitch><duration>4</duration></note></measure></part></score-partwise>')
        _, _, ms, flat, _, info = align_lib.parse_score(str(p))
        self.assertEqual(ms[0]["len"], 2.0)
        self.assertEqual([round(a["pos"], 4) for a in flat], [0.0, 0.6667, 1.3333])
        self.assertEqual(info["divisions"], 6)

    def test_divisions_one_parses_and_output_grid_holds_a_sixteenth(self):
        d = tempfile.mkdtemp()
        p = Path(d) / "s.xml"
        p.write_text('<?xml version="1.0"?><score-partwise version="4.0"><part-list/><part id="P1"><measure number="1">'
                     '<attributes><divisions>1</divisions><key><fifths>0</fifths></key><time><beats>4</beats><beat-type>4</beat-type></time></attributes>'
                     '<note><pitch><step>C</step><octave>5</octave></pitch><duration>2</duration></note>'
                     '<note><pitch><step>D</step><octave>5</octave></pitch><duration>2</duration></note></measure></part></score-partwise>')
        _, _, ms, flat, _, info = align_lib.parse_score(str(p))
        self.assertEqual([a["pos"] for a in flat], [0.0, 2.0])
        self.assertEqual(info["divisions"], 1)
        import math
        self.assertEqual([d * (4 // math.gcd(d, 4)) for d in (1, 2, 3, 4, 6, 8)], [4, 4, 12, 4, 12, 8])

    def test_batch_pairs_benchmarks_with_plays_and_reports_orphans(self):
        import run
        d = Path(tempfile.mkdtemp())
        for f in ("a-b_benchmark.mxl", "a-b_play.mid", "a-b_play2.mid", "c_benchmark.mxl", "c_play.mid",
                  "c_play_transcribed.mxl", ".DS_Store"):
            (d / f).write_text("x")
        sets, problems = run.discover_batch(str(d))
        self.assertEqual(sets, [("a-b_benchmark.mxl", ["a-b_play.mid", "a-b_play2.mid"]), ("c_benchmark.mxl", ["c_play.mid"])])
        self.assertEqual(problems, [])
        (d / "Z-i_benchmark.mxl").write_text("x")
        (d / "Z-I_play.mid").write_text("x")                    # case differs: still a pair
        sets, problems = run.discover_batch(str(d))
        self.assertIn(("Z-i_benchmark.mxl", ["Z-I_play.mid"]), sets)
        self.assertEqual(problems, [])
        (d / "Z-i_benchmark.mxl").unlink()
        (d / "Z-I_play.mid").unlink()
        (d / "lonely_benchmark.mxl").write_text("x")
        (d / "orphan_play.mid").write_text("x")
        (d / "nostandard.mxl").write_text("x")
        _, problems = run.discover_batch(str(d))
        self.assertEqual(len(problems), 3)
        self.assertTrue(any("lonely_benchmark.mxl" in p and "no matching" in p for p in problems))
        self.assertTrue(any("orphan_play.mid" in p for p in problems))
        self.assertTrue(any("nostandard.mxl" in p and "_benchmark" in p for p in problems))

    def test_mscz_benchmarks_are_listed_and_the_mscz_wins_over_an_mxl(self):
        import run
        d = Path(tempfile.mkdtemp())
        for f in ("a_benchmark.mscz", "a_benchmark.mxl", "b_benchmark.mxl", "a_play.mid", "b_play.mid"):
            (d / f).write_text("x")
        sets, problems = run.discover_batch(str(d))
        self.assertEqual(sets, [("a_benchmark.mscz", ["a_play.mid"]), ("b_benchmark.mxl", ["b_play.mid"])])
        self.assertEqual(problems, [])
        plays, benches = d / "plays", d / "benches"
        plays.mkdir()
        benches.mkdir()
        for f in ("a_benchmark.mscz", "a_benchmark.mxl", "c_benchmark.mxl"):
            (benches / f).write_text("x")
        (plays / "a_play.mid").write_text("m")
        (plays / "c_play.mid").write_text("m")
        (plays / "d_play.mid").write_text("m")
        todo, waiting, _, _ = ledger.find_pending(str(plays), str(benches), [])
        self.assertEqual(todo, {"a_benchmark.mscz": ["a_play.mid"], "c_benchmark.mxl": ["c_play.mid"]})
        self.assertEqual(waiting, [("d_play.mid", "d_benchmark.mscz")])
        self.assertEqual(ledger.suggest(str(plays), str(benches))[0][:2], ("a_play.mid", "a_benchmark.mscz"))

    def test_bench_convert_caches_by_content_and_replaces_old_versions(self):
        import bench_convert
        d = Path(tempfile.mkdtemp())
        src, cache = d / "s_benchmark.mscz", d / "cache"
        src.write_bytes(b"v1")
        calls = []

        def fake(jobs):       # stands in for the MuseScore launch
            calls.append(len(jobs))
            for a, b in jobs:
                Path(b).write_bytes(Path(a).read_bytes() + b"-mxl")
        real = bench_convert._run_musescore
        bench_convert._run_musescore = fake
        try:
            mx = d / "x.mxl"
            mx.write_text("x")
            r = bench_convert.resolve([str(src), str(mx)], str(cache))
            self.assertEqual(r[str(mx)], str(mx))                                  # .mxl is used as it is
            first = r[str(src)]
            self.assertEqual(Path(first).read_bytes(), b"v1-mxl")
            self.assertEqual(bench_convert.resolve([str(src)], str(cache))[str(src)], first)
            self.assertEqual(calls, [1])                                           # second call: cache hit, no launch
            src.write_bytes(b"v2")                                                 # benchmark edited in MuseScore
            second = bench_convert.resolve([str(src)], str(cache))[str(src)]
            self.assertNotEqual(first, second)
            self.assertEqual(os.listdir(cache), [os.path.basename(second)])        # the old conversion is gone
            bench_convert._run_musescore = lambda jobs: None                       # MuseScore makes nothing
            src.write_bytes(b"v3")
            with self.assertRaises(SystemExit):
                bench_convert.resolve([str(src)], str(cache))
            self.assertEqual(bench_convert.resolve([str(src)], str(cache), strict=False), {})
        finally:
            bench_convert._run_musescore = real

    def test_skip_rate_bands(self):
        import report
        self.assertEqual(report.quality(0, 50), "0% skipped: excellent")
        self.assertEqual(report.quality(9, 100), "9% skipped: excellent")
        self.assertEqual(report.quality(10, 100), "10% skipped: good")
        self.assertEqual(report.quality(20, 100), "20% skipped: good")
        self.assertEqual(report.quality(21, 100), "21% skipped: not great, usable")
        self.assertEqual(report.quality(25, 100), "25% skipped: not great, usable")
        self.assertEqual(report.quality(26, 100), "26% skipped: shaky")
        self.assertEqual(report.quality(40, 100), "40% skipped: shaky")
        self.assertEqual(report.quality(41, 100), "41% skipped: bad")

    def test_log_round_trip_and_pending_logic(self):
        d = Path(tempfile.mkdtemp())
        plays, benches = d / "plays", d / "benchmarks"
        plays.mkdir(); benches.mkdir()
        for f in ("a_benchmark.mxl", "B-c_benchmark.mxl"):
            (benches / f).write_text("x")
        for f, body in (("a_play.mid", "1"), ("a_play2.mid", "2"), ("b-C_play.mid", "3"),
                        ("d_play.mid", "4"), ("odd name.mid", "5"), ("a_play3.mid", "6")):
            (plays / f).write_text(body)
        log = d / "log.md"
        self.assertEqual(ledger.read_log(str(log)), [])
        ledger.append_rows(str(log), [
            {"Processed": "2026-11-07 10:00", "Play": "a_play.mid", "Benchmark": "a_benchmark.mxl", "Bars out": 10,
             "Skipped": 1, "Output": "a_play_transcribed.mxl", "Report": "r.md", "SHA": ledger.play_sha(str(plays / "a_play.mid"))},
            {"Processed": "2026-11-07 10:00", "Play": "a_play3.mid", "SHA": "deadbeef00"},      # same name, different content
            {"Processed": "2026-11-01 00:00", "Play": "old-name.mid", "SHA": "", "Note": "backfilled"}])
        rows = ledger.read_log(str(log))
        self.assertEqual([r["Play"] for r in rows], ["a_play.mid", "a_play3.mid", "old-name.mid"])
        self.assertEqual(rows[0]["Bars out"], "10")
        ledger.append_rows(str(log), [])                                  # appending nothing keeps the file readable
        todo, waiting, misnamed, changed = ledger.find_pending(str(plays), str(benches), ledger.read_log(str(log)))
        self.assertEqual(todo, {"a_benchmark.mxl": ["a_play2.mid", "a_play3.mid"], "B-c_benchmark.mxl": ["b-C_play.mid"]})
        self.assertEqual(waiting, [("d_play.mid", "d-benchmark.mscz".replace("-benchmark", "_benchmark")), ("odd name.mid", "odd-name_benchmark.mscz")])
        self.assertEqual(misnamed, [])
        self.assertEqual(changed, ["a_play3.mid"])
        self.assertTrue(ledger.is_processed(rows, "old-name.mid", "anything"))   # no hash: matched by name

    def test_loose_pairing_ignores_play_suffix_case_and_punctuation(self):
        d = Path(tempfile.mkdtemp())
        plays, benches = d / "plays", d / "benchmarks"
        plays.mkdir(); benches.mkdir()
        for f in ("long_long_time_benchmark.mscz", "ill-make-love-to-you_benchmark.mxl", "careless-love_benchmark.mscz"):
            (benches / f).write_text("x")
        for i, f in enumerate(("Long,-long-time.mid", "I\u2019ll-Make-love-to-you.mid", "Careless-Love_play.mid", "careless-love.mid", "other.mid")):
            (plays / f).write_text(str(i))
        todo, waiting, misnamed, _ = ledger.find_pending(str(plays), str(benches), [])
        self.assertEqual(todo, {"long_long_time_benchmark.mscz": ["Long,-long-time.mid"],
                                "ill-make-love-to-you_benchmark.mxl": ["I\u2019ll-Make-love-to-you.mid"],
                                "careless-love_benchmark.mscz": ["Careless-Love_play.mid", "careless-love.mid"]})
        self.assertEqual([w[0] for w in waiting], ["other.mid"])
        self.assertEqual(misnamed, [])

    def test_piano_benchmark_keeps_only_the_treble_staff(self):
        import xml.etree.ElementTree as ET
        from align_lib import parse_score, top_staff_only
        def note(step, staff, voice, chord=False):
            return (f"<note>{'<chord/>' if chord else ''}<pitch><step>{step}</step><octave>{4 if staff == 1 else 3}</octave></pitch>"
                    f"<duration>4</duration><voice>{voice}</voice><staff>{staff}</staff></note>")
        bar = lambda n, extra="": (f'<measure number="{n}">{extra}' + note("C", 1, 1) + note("E", 1, 1) + "<backup><duration>8</duration></backup>"
                                   + note("C", 2, 5) + note("G", 2, 5, chord=True) + note("C", 2, 5) + note("G", 2, 5) + "</measure>")
        head = ('<attributes><divisions>4</divisions><key><fifths>0</fifths></key><time><beats>2</beats><beat-type>4</beat-type></time>'
                '<staves>2</staves><clef number="1"><sign>G</sign><line>2</line></clef><clef number="2"><sign>F</sign><line>4</line></clef></attributes>')
        xml = f'<score-partwise><part-list/><part id="P1">{bar(1, head)}{bar(2)}</part></score-partwise>'
        p = Path(tempfile.mkdtemp()) / "piano.xml"
        p.write_text(xml)
        _, part, measures, flat, _, _ = parse_score(str(p))
        self.assertEqual([a['midi'] for a in flat], [60, 64, 60, 64])          # treble only, bass chords never seen
        self.assertEqual([m['len'] for m in measures], [2.0, 2.0])
        for tag in ('staff', 'staves', 'backup'):
            self.assertEqual(list(part.iter(tag)), [])
        self.assertEqual([c.findtext('sign') for c in part.iter('clef')], ['G'])
        one = ET.fromstring('<score-partwise><part id="P1"><measure number="1"><note><pitch><step>C</step><octave>4</octave></pitch>'
                            '<duration>4</duration></note></measure></part></score-partwise>')
        self.assertFalse(top_staff_only(one))                                  # a one-staff score is left alone
        two_voices = xml.replace("<voice>1</voice><staff>1</staff></note><note><pitch><step>E", "<voice>2</voice><staff>1</staff></note><note><pitch><step>E", 1)
        p.write_text(two_voices)
        with self.assertRaises(SystemExit):
            parse_score(str(p))

    def test_played_note_is_split_like_the_benchmark_when_it_matches(self):
        import xml.etree.ElementTree as ET
        from transcribe import bench_pieces, piano_measure
        # 4/4, divisions 4: G quarter, F eighth, D as two tied eighths (beat 2.5), C eighth, rest
        def nt(step, d, ty, tie=None):
            return (f"<note><pitch><step>{step}</step><octave>4</octave></pitch><duration>{d}</duration>"
                    + (f'<tie type="{tie}"/>' if tie else '') + f"<type>{ty}</type></note>")
        el = ET.fromstring("<measure number='2'>" + nt("G", 4, "quarter") + nt("F", 2, "eighth") + nt("D", 2, "eighth", "start")
                           + nt("D", 2, "eighth", "stop") + nt("C", 2, "eighth") + "<note><rest/><duration>4</duration></note></measure>")
        self.assertEqual(bench_pieces(el, 4), {0: (7, [4]), 4: (5, [2]), 6: (2, [2, 2]), 10: (0, [2])})
        m = dict(elem=el, len=4.0, implicit=False, beats=4, beat_type=4, fifths=0, felt=1)
        ev = lambda start, dur, p: dict(start=start, dur=dur, pitches=[p])
        # the played D (62) held a quarter from beat 2.5 = the benchmark's two tied eighths: written the benchmark's way
        inst = dict(ok=True, reasons=[], flags=[], events=[ev(0, 1, 67), ev(1, .5, 65), ev(1.5, 1, 62), ev(2.5, .5, 60)])
        me = piano_measure(2, m, inst, None, {i: ("C", 0) for i in range(12)} | {2: ("D", 0), 5: ("F", 0), 7: ("G", 0)}, None, True, div=4, src_div=4)
        d_notes = [n for n in me.findall('note') if n.findtext('pitch/step') == 'D']
        self.assertEqual([n.findtext('duration') for n in d_notes], ['2', '2'])
        self.assertEqual([[t.get('type') for t in n.findall('tie')] for n in d_notes], [['start'], ['stop']])
        # a different length (a held half beat longer) is not the benchmark's note: the ordinary split is used
        inst['events'][2] = ev(1.5, 1.5, 62)
        inst['events'][3] = ev(3.0, .5, 60)
        me = piano_measure(2, m, inst, None, {i: ("C", 0) for i in range(12)} | {2: ("D", 0), 5: ("F", 0), 7: ("G", 0)}, None, True, div=4, src_div=4)
        self.assertEqual([n.findtext('duration') for n in me.findall('note') if n.findtext('pitch/step') == 'D'], ['6'])

    def test_dated_report_names_do_not_overwrite(self):
        import run
        d = tempfile.mkdtemp()
        p1 = run.dated_report_path(d, "x_benchmark.mxl", "2026-11-07")
        self.assertTrue(p1.endswith("x_benchmark_transcription_report_2026-11-07.md"))
        Path(p1).write_text("x")
        p2 = run.dated_report_path(d, "x_benchmark.mxl", "2026-11-07")
        self.assertTrue(p2.endswith("_2026-11-07_2.md"))

    def test_felt_beat(self):
        f = align_lib.felt_len
        self.assertEqual((f(4, 4), f(3, 4), f(2, 4), f(2, 2)), (1.0, 1.0, 1.0, 2.0))
        self.assertEqual((f(6, 8), f(12, 8), f(3, 8)), (1.5, 1.5, 0.5))


class Markers(unittest.TestCase):
    def n(self, t, p):
        return (t, t + 0.1, p, 60)

    def test_marker_splits_takes_and_is_removed(self):
        notes = [self.n(1, 57), self.n(2, 60), self.n(10, 102), self.n(10.01, 104), self.n(10.02, 106),
                 self.n(10.3, 102), self.n(12, 57)]
        takes, _ = markers.split_takes(notes)
        self.assertEqual([[x[2] for x in t] for t in takes], [[57, 60], [57]])

    def test_edges_make_no_empty_takes_and_stray_high_note_is_not_a_marker(self):
        hi = [self.n(0, 102), self.n(0.01, 104), self.n(0.02, 106)]
        takes, _ = markers.split_takes(hi + [self.n(1, 57)] + hi)
        self.assertEqual(len(takes), 1)
        takes, log = markers.split_takes([self.n(1, 57), self.n(5, 104), self.n(9, 60)])
        self.assertEqual(len(takes), 1)
        self.assertTrue(any("stray" in l for l in log))


class Alignment(unittest.TestCase):
    def test_melody_in_another_octave_matches_by_pitch_class(self):
        _, _, ms, flat, fim, _ = score()
        # melody A4 Bb4 D5 C5 played an octave down; the held D is struck again later
        notes = [(1.0, 1.4, 57, 60), (2.0, 2.4, 58, 60), (3.0, 3.4, 62, 60), (4.0, 4.4, 62, 60), (6.0, 6.4, 60, 60)]
        cl = align_lib.make_clusters(notes)
        off = 0                                                               # matching is by pitch class, no octave shift
        cost, path = align_lib.align(cl, flat, fim, off)
        self.assertEqual(cost, align_lib.align(cl, flat, fim, -12)[0] + 0.0)   # a whole-octave shift changes nothing
        self.assertEqual(sum(1 for k, e in path if e == 1), 1)                # one D is an extra (either one: a tie)
        A = transcribe.analyse_take(cl, flat, off, cost, path, 0)
        self.assertEqual(sorted(A["kof"]), [0, 1, 2, 4])                      # the FIRST D strike is the melody note
        self.assertEqual(A["free_extras"], [3])


class Slots(unittest.TestCase):
    def ex(self, start, true, pitches=(55,)):
        return dict(start=start, true=true, pitches=list(pitches), kind="extra", top_on=0, top_off=1)

    def test_extra_moves_to_a_free_eighth(self):
        mel = [dict(start=0.0, pitches=[62], kind="melody")]
        kept, notes = transcribe.resolve_slots([self.ex(0.0, 0.2)], mel, 2.0)
        self.assertEqual((kept[0]["start"], kept[0]["moved_from"], notes), (0.5, 0.0, []))

    def test_extra_merges_when_no_slot_is_free(self):
        mel = [dict(start=0.0, pitches=[62], kind="melody"), dict(start=0.5, pitches=[64], kind="melody")]
        kept, notes = transcribe.resolve_slots([self.ex(0.0, 0.2, (50,))], mel, 0.5 + 0.5)
        self.assertEqual(kept, [])
        self.assertEqual(mel[0]["pitches"], [50, 62])
        self.assertEqual(len(notes), 1)

    def test_pre_strike_merges_into_its_melody_chord_without_going_above_it(self):
        mel = [dict(start=0.0, pitches=[50, 62], kind="melody")]
        pre = dict(self.ex(0.0, 0.0, (55, 66)), pre=True)
        kept, notes = transcribe.resolve_slots([pre], mel, 2.0)
        self.assertEqual((kept, mel[0]["pitches"]), ([], [50, 55, 62]))


class Writing(unittest.TestCase):
    def test_legal_split_covers_long_bars(self):
        for d in (1, 5, 7, 16, 24, 32, 40):
            self.assertEqual(sum(transcribe.legal_split(d)), d)
        self.assertTrue(all(v in transcribe.TYPE for v in transcribe.legal_split(40)))


if __name__ == "__main__":
    unittest.main()


class FilingPlays(unittest.TestCase):
    def test_renamed_to_creation_date_and_never_overwrites(self):
        import run
        with tempfile.TemporaryDirectory() as d:
            src, arc = os.path.join(d, 'src'), os.path.join(d, 'arc')
            os.makedirs(src); os.makedirs(arc)
            made = []
            for nm in ('Song_play.mid', 'Song_play2.mid', 'Other_play_20200101.mid'):
                p = os.path.join(src, nm)
                open(p, 'wb').write(nm.encode())
                made.append(p)
            open(os.path.join(arc, 'Song %s.mid' % ledger.created_date(made[0], '%y%m%d')), 'wb').write(b'old')
            names = ledger.final_names(made, arc)
            day = ledger.created_date(made[0], '%y%m%d')
            self.assertEqual(sorted(names.values()),
                             sorted([f'Song {day}_2.mid', f'Song {day}_3.mid', f'Other {day}.mid']))
            first = os.path.join(src, 'Song_play.mid')
            run.file_play(first, arc, names[first])
            self.assertFalse(os.path.exists(first))
            self.assertEqual(open(os.path.join(arc, 'Song %s.mid' % day), 'rb').read(), b'old')   # untouched
            with self.assertRaises(FileExistsError):
                run.file_play(made[1], arc, 'Song %s.mid' % day)

    def test_dated_play_names_pair(self):
        for stem in ('x_play_20261108', 'x_play_20261108_2', 'x_play', 'X_PLAY2'):
            self.assertEqual(ledger.PLAY_RE.match(stem).group('song').lower(), 'x')
        self.assertIsNone(ledger.PLAY_RE.match('x_take_20261108'))


class BestTranscripts(unittest.TestCase):
    def test_same_song_under_old_and_new_benchmark_names(self):
        import best_transcripts as bt
        self.assertEqual(bt.song_key('There Are Worse Things I Could Do (benchmark).mxl'),
                         bt.song_key('there-are-worse-things-i-could-do_benchmark.mxl'))
        self.assertEqual(bt.song_key('Father to Son benchmark.mxl'), bt.song_key('father-to-son_benchmark.mxl'))
        self.assertNotEqual(bt.song_key('The-great-pretender_benchmark.mxl'), bt.song_key('the-greatest_benchmark.mxl'))

    def test_lowest_skip_share_wins_then_more_bars(self):
        import best_transcripts as bt, zipfile
        with tempfile.TemporaryDirectory() as d:
            def make(name, skipped, bars):
                xml = '<score-partwise>' + ('<measure number="1">SKIPPED</measure>' * skipped
                      + '<measure number="2"></measure>' * (bars - skipped)) * 2 + '</score-partwise>'
                with zipfile.ZipFile(os.path.join(d, name), 'w') as z:
                    z.writestr('x.musicxml', xml)
            make('a_transcribed.mxl', 3, 20)      # 15%
            make('b_transcribed.mxl', 1, 10)      # 10%
            make('c_transcribed.mxl', 3, 40)      # 7.5%: more skipped bars than b, but the lower share
            make('f_transcribed.mxl', 0, 16)      # zero skipped, under half the longest take: flagged (the length bonus still lets it win)
            make('d 261108.mxl', 0, 5)            # a different song, new-style file name
            rows = [dict(Output=f'{n}_transcribed.mxl', Benchmark='s_benchmark.mxl')
                    for n in 'abcf'] + [dict(Output='d 261108.mxl', Benchmark='z_benchmark.mxl')] + [dict(Output='e_transcribed.mxl', Benchmark='')]
            open(os.path.join(d, 'e_transcribed.mxl'), 'w').close()
            best, missing, _ = bt.choose(d, rows)
            self.assertEqual(best['s'][0], 'f_transcribed.mxl')
            self.assertEqual(bt.flags(best, _)['s'], 'SHORT')
            os.remove(os.path.join(d, 'f_transcribed.mxl'))
            rows = [r for r in rows if r['Output'] != 'f_transcribed.mxl']
            best, missing, _ = bt.choose(d, rows)
            self.assertEqual(best['s'][0], 'c_transcribed.mxl')
            self.assertEqual(best['z'][0], 'd 261108.mxl')
            self.assertEqual(missing, ['e_transcribed.mxl'])


class Matches(unittest.TestCase):
    def _dirs(self):
        d = Path(tempfile.mkdtemp())
        (d / "plays").mkdir(); (d / "bench").mkdir()
        for f in ("odd name.mid", "other.mid"):
            (d / "plays" / f).write_text("x")
        for f in ("Some Song (benchmark).mxl", "light-of-a-clear-blue-morning_benchmark.mxl"):
            (d / "bench" / f).write_text("x")
        return d

    def test_matches_file_pairs_any_names_and_refuses_a_bad_entry_whole(self):
        d = self._dirs()
        good = d / "m.json"
        good.write_text('{"odd name.mid": "Some Song (benchmark).mxl"}')
        self.assertEqual(ledger.read_matches(str(good), str(d / "plays"), str(d / "bench")),
                         {"Some Song (benchmark).mxl": ["odd name.mid"]})
        bad = d / "bad.json"
        bad.write_text('{"odd name.mid": "Some Song (benchmark).mxl", "ghost.mid": "nope.mxl"}')
        with self.assertRaises(SystemExit) as cm:
            ledger.read_matches(str(bad), str(d / "plays"), str(d / "bench"))
        self.assertIn("ghost.mid", str(cm.exception))
        self.assertIn("nope.mxl", str(cm.exception))

    def test_final_name_uses_the_matched_song(self):
        d = self._dirs()
        p = str(d / "plays" / "odd name.mid")
        names = ledger.final_names([p], str(d / "arc"), {p: ledger.song_key("Some Song (benchmark).mxl")})
        self.assertEqual(list(names.values())[0], f"some-song {ledger.created_date(p, '%y%m%d')}.mid")

    def test_suggest_scores_whole_word_extensions_high_and_lookalikes_low(self):
        d = self._dirs()
        (d / "plays" / "light-of-a-clear-blue_play7.mid").write_text("x")
        (d / "plays" / "some-sing_play.mid").write_text("x")
        got = {p: (b, s) for p, b, s, _ in ledger.suggest(str(d / "plays"), str(d / "bench"))}
        self.assertEqual(got["light-of-a-clear-blue_play7.mid"], ("light-of-a-clear-blue-morning_benchmark.mxl", 0.9))
        self.assertLess(got["some-sing_play.mid"][1], 0.9)


class Stacking(unittest.TestCase):
    def _inst(self, run, mi):
        return dict(run=run, mi=mi, score_m=str(mi + 1), ok=True, reasons=[], flags=[], events=[])

    def _run(self, run, a, b):
        return [self._inst(run, mi) for mi in range(a, b + 1)]

    def test_pause_over_four_seconds_starts_a_new_take(self):
        n = lambda on, off: (on, off, 60, 80)
        takes, log = markers.split_on_pauses([[n(0, 1), n(2, 3), n(7.5, 8)], [n(10, 20), n(23, 24)]])
        self.assertEqual([len(t) for t in takes], [2, 1, 2])      # 4.5 s of silence splits; a held note counts until it ends
        self.assertEqual(len(log), 1)

    def test_short_runs_are_logged_not_notated(self):
        staves, log = transcribe.assign_staves([(1, self._run(0, 0, 4) + self._run(1, 10, 20))])
        self.assertEqual(sorted(staves[0]['bars']), list(range(10, 21)))
        self.assertTrue(any('fewer than 6' in l for l in log))

    def test_forward_jump_stays_on_the_take_staff_and_restart_goes_to_scrap(self):
        t1 = self._run(0, 0, 9) + self._run(1, 14, 20)           # plays on, then skips ahead: one staff
        t2 = self._run(0, 0, 7) + self._run(1, 0, 19)            # restarts at the top with no marker
        staves, log = transcribe.assign_staves([(1, t1), (2, t2)])
        self.assertEqual([s['name'] for s in staves], ['Take 1', 'Take 2', 'Scrap 1'])
        self.assertEqual(sorted(staves[0]['bars']), list(range(0, 10)) + list(range(14, 21)))
        self.assertEqual(sorted(staves[1]['bars']), list(range(0, 20)))     # the longer pass is the take's own staff
        self.assertEqual(sorted(staves[2]['bars']), list(range(0, 8)))
        self.assertIn('take 2', staves[2]['labels'][0])

    def test_scrap_staff_is_shared_and_opens_another_only_on_overlap(self):
        t = self._run(0, 0, 19) + self._run(1, 0, 7) + self._run(2, 10, 17) + self._run(3, 2, 9)
        staves, _ = transcribe.assign_staves([(1, t)])
        self.assertEqual([s['name'] for s in staves], ['Take 1', 'Scrap 1', 'Scrap 2'])
        self.assertEqual(sorted(staves[1]['bars']), list(range(0, 8)) + list(range(10, 18)))

    def test_stack_has_one_part_per_staff_each_bar_for_bar_with_the_benchmark(self):
        _, _, measures, _, _, info = score()
        bars = [dict(self._inst(0, mi), n_expected=0, n_good=0, n_wrong=0, early=[], bpm=None, maxdev=None, t0=None,
                     take=0, pause=None) for mi in (1, 2)]
        staves = [dict(name='Take 1', kind='take', bars={x['mi']: x for x in bars}, labels={})]
        sc = transcribe.build_stack_score(measures, staves, 't', info)
        parts = sc.findall('part')
        self.assertEqual([p.get('id') for p in parts], ['P1', 'P2'])
        self.assertEqual([len(p.findall('measure')) for p in parts], [len(measures)] * 2)
        self.assertEqual(sc.findtext('part-list/score-part[@id="P2"]/part-name'), 'Take 1')
        self.assertIsNone(sc.find('part/measure/barline/repeat'))

    def test_rolled_benchmarks_are_refused(self):
        for extra in ('<barline location="right"><repeat direction="backward"/></barline>',
                      '<barline location="left"><ending number="1" type="start"/></barline>',
                      '<direction><direction-type><words>D.C.</words></direction-type><sound dacapo="yes"/></direction>',
                      '<direction><direction-type><coda/></direction-type></direction>'):
            d = tempfile.mkdtemp()
            p = Path(d) / "s.xml"
            p.write_text(SCORE.replace('</measure>\n</part>', extra + '</measure>\n</part>'))
            with self.assertRaises(SystemExit) as cm:
                align_lib.parse_score(str(p))
            self.assertIn('not unrolled', str(cm.exception))

    def test_benchmark_instrument_is_read(self):
        d = tempfile.mkdtemp()
        p = Path(d) / "s.xml"
        p.write_text('<?xml version="1.0"?><score-partwise version="4.0"><part-list><score-part id="P1"><part-name>x</part-name>'
                     '<score-instrument id="I"><instrument-name>Flute</instrument-name></score-instrument>'
                     '<midi-instrument id="I"><midi-program>74</midi-program></midi-instrument></score-part></part-list>'
                     '<part id="P1"><measure number="1"><attributes><divisions>4</divisions><key><fifths>0</fifths></key>'
                     '<time><beats>4</beats><beat-type>4</beat-type></time></attributes>'
                     '<note><pitch><step>C</step><octave>5</octave></pitch><duration>16</duration></note></measure></part></score-partwise>')
        *_, info = align_lib.parse_score(str(p))
        self.assertEqual(info["instrument"], ("Flute", 74))


class Dedupe(unittest.TestCase):
    STARTS, LENS = [0, 16], [16, 16]            # two 4/4 bars, in sixteenths

    def _take(self, label, evs):
        return (label, label, [dict(on=o, dur=d, pitch=p) for o, d, p in evs])

    def test_needed_is_a_majority_with_a_floor_of_three(self):
        self.assertEqual([dedupe_takes.needed(n) for n in (1, 2, 3, 4, 5, 7)], [3, 3, 3, 3, 3, 4])

    def test_agreed_note_is_common_and_a_lone_note_is_unique_with_its_take(self):
        melody = [(0, 8, 72)]
        takes = [self._take(f"T{i}", melody) for i in (1, 2, 3)] + [self._take("T4", melody + [(8, 4, 55)])]
        common, unique, st = dedupe_takes.vote(takes, self.STARTS, self.LENS, {0: 0})
        self.assertEqual([(c['on'], c['pitches']) for c in common], [(0, [72])])
        self.assertEqual([(u['on'], u['pitch'], u['takes']) for u in unique], [(8, 55, {'T4'})])

    def test_misaligned_take_goes_to_unique_and_does_not_vote(self):
        takes = [self._take(f"T{i}", [(0, 8, 72)]) for i in (1, 2, 3)] + [self._take("T4", [(2, 8, 72)])]
        common, unique, _ = dedupe_takes.vote(takes, self.STARTS, self.LENS, {0: 0})
        self.assertEqual([c['on'] for c in common], [0])
        self.assertEqual([(u['on'], u['takes']) for u in unique], [(2, {'T4'})])

    def test_agreed_wrong_note_is_moved_to_unique_by_the_hard_rule(self):
        takes = [self._take(f"T{i}", [(0, 8, 74)]) for i in (1, 2, 3)]      # all play D; the benchmark has C
        common, unique, st = dedupe_takes.vote(takes, self.STARTS, self.LENS, {0: 0})
        self.assertEqual(common, [])
        self.assertTrue(unique[0]['notscore'])
        self.assertEqual(unique[0]['takes'], {'T1', 'T2', 'T3'})
        self.assertEqual(st['moved_not_score'], 1)

    def test_a_bar_two_takes_played_has_nothing_common_and_a_non_player_does_not_vote_against(self):
        takes = [self._take("T1", [(0, 8, 72), (16, 8, 72)]), self._take("T2", [(0, 8, 72), (16, 8, 72)]),
                 self._take("T3", [(0, 8, 72)]), self._take("T4", [(0, 8, 72)])]
        common, unique, _ = dedupe_takes.vote(takes, self.STARTS, self.LENS, {})
        self.assertEqual([c['on'] for c in common], [0])                    # bar 2 had only two players: all unique
        self.assertEqual(sorted({u['on'] for u in unique}), [16])

    def test_a_fifth_overlapping_voice_opens_a_second_unique_staff(self):
        unique = [dict(on=0, dur=16 - i, pitch=60 + i, takes={'T1'}, notscore=False, opt=False) for i in range(5)]
        lanes = dedupe_takes.unique_lanes(unique)
        self.assertEqual(len(lanes), 5)
        self.assertEqual(-(-len(lanes) // dedupe_takes.VOICES_PER_STAFF), 2)

    def test_a_note_one_vote_short_is_marked_opt_in_its_own_chord(self):
        base = [(0, 8, 72)]
        # six takes played bar 1, 4 votes needed: G3 has 3 (one short, "opt."), C4 has 1 (not marked)
        takes = [self._take(f"T{i}", base + [(8, 4, 55)]) for i in (1, 2, 3)] + [self._take(f"T{i}", base) for i in (4, 5, 6)]
        takes[0][2].append(dict(on=8, dur=4, pitch=60))
        common, unique, _ = dedupe_takes.vote(takes, self.STARTS, self.LENS, {})
        by = {u['pitch']: u['opt'] for u in unique}
        self.assertEqual(by, {55: True, 60: False})
        lanes = dedupe_takes.unique_lanes(unique)
        self.assertEqual(sorted(c['label'] or '' for lane in lanes for c in lane), ['', 'opt.'])

    def test_every_voice_fills_its_bar(self):
        _, _, measures, _, _, info = score()
        starts = [round(m['start'] * 4) for m in measures]
        lens = [round(m['len'] * 4) for m in measures]
        v1 = [dict(on=starts[1] + 4, dur=lens[1], pitches=[60], label='T1')]       # crosses into the next bar
        v2 = [dict(on=starts[1], dur=4, pitches=[64])]
        part = dedupe_takes.staff_part('P9', [v1, v2], measures, starts, lens, transcribe.make_spell(info))
        for m in part.findall('measure'):
            tot = {}
            for n in m.findall('note'):
                if n.find('chord') is None:
                    tot[n.findtext('voice')] = tot.get(n.findtext('voice'), 0) + int(n.findtext('duration'))
            self.assertEqual(len(set(tot.values())), 1, tot)


class Unroll(unittest.TestCase):
    def _bars(self, spec):
        """spec: one string per bar, tokens: F forward repeat, B backward, E1/E2/E12 start an ending (right after it is stop), S segno
        name, T tocoda, C coda, DS, DC, FI fine."""
        infos = []
        for s in spec:
            inf = dict(fwd=False, back=None, ending=None, dacapo=False, dalsegno=None, tocoda=None, fine=False, segno=None, coda=None)
            for tok in s.split():
                if tok == 'F': inf['fwd'] = True
                elif tok == 'B': inf['back'] = 2
                elif tok.startswith('E'): inf['ending'] = {int(c) for c in tok[1:]}
                elif tok == 'S': inf['segno'] = 'a'
                elif tok == 'T': inf['tocoda'] = 'c'
                elif tok == 'C': inf['coda'] = 'c'
                elif tok == 'DS': inf['dalsegno'] = 'a'
                elif tok == 'DC': inf['dacapo'] = True
                elif tok == 'FI': inf['fine'] = True
            infos.append(inf)
        return infos

    def test_repeat_with_two_endings(self):
        order, warns = unroll_benchmark.play_order(self._bars(['', 'F', '', 'E1 B', 'E2', '']))
        self.assertEqual(order, [0, 1, 2, 3, 1, 2, 4, 5])
        self.assertEqual(warns, [])

    def test_repeat_without_a_forward_sign_goes_to_the_top(self):
        order, _ = unroll_benchmark.play_order(self._bars(['', '', 'B']))
        self.assertEqual(order, [0, 1, 2, 0, 1, 2])

    def test_three_endings_each_closed_by_a_repeat(self):
        order, _ = unroll_benchmark.play_order(self._bars(['F', '', 'E1 B', 'E2 B', 'E3']))
        self.assertEqual(order, [0, 1, 2, 0, 1, 3, 0, 1, 4])

    def test_da_capo_al_fine(self):
        order, _ = unroll_benchmark.play_order(self._bars(['', 'FI', '', 'DC']))
        self.assertEqual(order, [0, 1, 2, 3, 0, 1])

    def test_dal_segno_al_coda(self):
        order, warns = unroll_benchmark.play_order(self._bars(['', 'S', 'T', 'DS', 'C', '']))
        self.assertEqual(order, [0, 1, 2, 3, 1, 2, 4, 5])
        self.assertEqual(warns, [])

    def test_an_ending_no_pass_reaches_is_warned(self):
        _, warns = unroll_benchmark.play_order(self._bars(['F', 'E1', 'E2', '']))
        self.assertTrue(any('never played' in w for w in warns))

    def test_unrolled_file_has_no_marks_and_passes_the_benchmark_check(self):
        d = tempfile.mkdtemp()
        xml = ('<?xml version="1.0"?><score-partwise version="4.0"><part-list><score-part id="P1"><part-name>x</part-name></score-part></part-list>'
               '<part id="P1">'
               '<measure number="1"><attributes><divisions>4</divisions><key><fifths>0</fifths></key><time><beats>4</beats><beat-type>4</beat-type></time></attributes>'
               '<barline location="left"><repeat direction="forward"/></barline>'
               '<note><pitch><step>C</step><octave>5</octave></pitch><duration>16</duration></note></measure>'
               '<measure number="2"><note><pitch><step>D</step><octave>5</octave></pitch><duration>16</duration></note>'
               '<barline location="right"><repeat direction="backward"/></barline></measure>'
               '</part></score-partwise>')
        src = Path(d) / "s.mxl"
        import zipfile
        with zipfile.ZipFile(src, 'w') as z:
            z.writestr('META-INF/container.xml', '<container><rootfiles><rootfile full-path="s.xml"/></rootfiles></container>')
            z.writestr('s.xml', xml)
        out, n0, n1, order, warns = unroll_benchmark.unroll(str(src))
        self.assertEqual((n0, n1, order), (2, 4, [0, 1, 0, 1]))
        self.assertTrue(out.endswith('s v2.mxl'))
        root = unroll_benchmark.read_mxl(out)
        self.assertIsNone(root.find('.//repeat'))
        self.assertEqual([m.get('number') for m in root.findall('part/measure')], ['1', '2', '3', '4'])
        with zipfile.ZipFile(out) as z:
            Path(d, 'o.xml').write_bytes(z.read([n for n in z.namelist() if n.endswith('.musicxml')][0]))
        align_lib.parse_score(str(Path(d) / 'o.xml'))        # not refused as rolled
