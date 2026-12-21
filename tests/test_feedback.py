"""feedback.py: Studio comment records are checked against the real stool spec and saved.

Run: python3 -m unittest discover tests
"""
import copy
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "skill" / "scripts" / "feedback.py"
STOOL = ROOT / "models" / "stool"
sys.path.insert(0, str(SCRIPT.parent))
from check_spec import load_spec  # noqa: E402
from feedback import build_id, check_record, next_id  # noqa: E402

SPEC = load_spec(STOOL / "spec.yaml")
LOCKED = json.loads((STOOL / "decisions.json").read_text(encoding="utf-8"))["locked"]
BUILD = build_id(STOOL / "stool.sculta")

GOOD = {
    "schema": "atelier.feedback/1", "model": "stool", "build": BUILD, "round": 3,
    "kind": "comment", "part": "leg_2", "face": "side", "point_mm": [104.2, -60.1, 140.0],
    "normal": [0.866, -0.5, 0.0],
    "camera": {"position_mm": [620, -910, 540], "target_mm": [0, 0, 150], "fov": 35},
    "text": "the legs look a bit thin", "edit": None, "measure": None, "screenshot": None,
}


def rec(**changes):
    r = copy.deepcopy(GOOD)
    r.update(changes)
    return r


def check(r):
    return check_record(r, SPEC, BUILD, LOCKED)


class RecordTest(unittest.TestCase):
    def test_good_comment(self):
        self.assertEqual(check(GOOD), ([], []))

    def test_general_comment_without_a_part(self):
        self.assertEqual(check(rec(part=None, face=None, point_mm=None, normal=None)), ([], []))

    def test_format_errors(self):
        errors, _ = check(rec(schema="v0", model="mug", kind="rant", round=0, face="front",
                              point_mm=[1, 2], normal=[0, 0, 2], camera={"fov": 35}))
        text = "\n".join(errors)
        for expected in ("schema must be", "model 'mug'", "kind must be", "round must be",
                         "face must be", "point_mm must be", "normal must be a unit",
                         "camera needs"):
            self.assertIn(expected, text)

    def test_unknown_part(self):
        errors, _ = check(rec(part="leg_4"))
        self.assertIn("part 'leg_4' is not in the spec", errors[0])

    def test_group_comment(self):
        self.assertEqual(check(rec(group="legs", part="leg_1", face=None, point_mm=None, normal=None)), ([], []))
        self.assertIn("group 'arms' is not in the spec", check(rec(group="arms"))[0][0])
        self.assertIn("part 'seat' is not in group 'legs'", check(rec(group="legs", part="seat"))[0][0])

    def test_several_parts(self):
        both = ["seat", "leg_2"]
        self.assertEqual(check(rec(part="seat", parts=both)), ([], []))
        for bad in (["seat"], "seat", ["seat", "seat"], ["seat", 1], ["seat", "arm"], ["leg_2", "seat"]):
            self.assertTrue(check(rec(part="seat", parts=bad))[0], bad)
        self.assertTrue(check(rec(parts=["leg_1", "leg_2"], part="leg_1", group="legs"))[0])
        self.assertIn("a keep is about one part, not several",
                      check(rec(kind="keep", part="seat", parts=both, edit={"param": "seat.thickness", "from": 25, "to": 25}))[0])

    def test_comment_needs_text(self):
        self.assertIn("a comment needs text", check(rec(text="  "))[0])

    def test_stale_build(self):
        errors, warnings = check(rec(build="000000000000"))
        self.assertEqual(errors, [])
        self.assertIn("stale: made on build 000000000000", warnings[0])

    def test_change_to_locked_shared_size(self):
        # leg_2 copies leg_1, whose diameter is locked: both must be raised.
        errors, warnings = check(rec(kind="change", edit={"param": "leg_2.diameter", "from": 28, "to": 32}))
        self.assertEqual(errors, [])
        text = "\n".join(warnings)
        self.assertIn("shared: leg_2 copies its sizes from leg_1", text)
        self.assertIn("leg_1, leg_2, leg_3", text)
        self.assertIn("agreed: leg_1.diameter = 28 is locked", text)

    def test_change_to_unlocked_size(self):
        errors, warnings = check(rec(kind="change", part="seat", face="top",
                                     edit={"param": "seat.edge_fillet", "from": 0, "to": 8}))
        self.assertEqual((errors, warnings), ([], []))

    def test_bad_edits(self):
        cases = [
            ({"param": "leg_2.colour", "from": 1, "to": 2}, "has no size 'colour'"),
            ({"param": "diameter", "from": 28, "to": 32}, "must be <part>.<size>"),
            ({"param": "seat.thickness", "from": 25, "to": 30}, "not on the clicked part"),
            ({"param": "leg_2.diameter", "from": 28, "to": None}, "needs edit.to"),
            ({"param": "leg_2.diameter", "from": 28, "to": 28}, "nothing to change"),
        ]
        for edit, expected in cases:
            with self.subTest(edit=edit):
                self.assertIn(expected, " ".join(check(rec(kind="change", edit=edit))[0]))
        self.assertIn("needs an edit", check(rec(kind="change"))[0][0])
        self.assertIn("only change and keep", check(rec(edit={"param": "leg_2.diameter"}))[0][0])

    def test_moved_value(self):
        _, warnings = check(rec(kind="change", edit={"param": "leg_2.diameter", "from": 25, "to": 32}))
        self.assertTrue(any(w.startswith("moved: edit.from is 25") for w in warnings))

    def test_keep(self):
        errors, warnings = check(rec(kind="keep", part="seat", edit={"param": "seat.thickness", "from": 25, "to": 25}))
        self.assertEqual(errors, [])
        self.assertIn("already locked", warnings[0])
        self.assertIn("must equal edit.from", check(rec(kind="keep", part="seat",
                      edit={"param": "seat.thickness", "from": 25, "to": 30}))[0][0])

    def test_measure(self):
        good = {"a_mm": [0, 0, 0], "b_mm": [0, 0, 275], "distance_mm": 275.0}
        self.assertEqual(check(rec(kind="measure", measure=good, text="")), ([], []))
        self.assertIn("doesn't match its points", check(rec(kind="measure", measure={**good, "distance_mm": 270}))[0][0])
        self.assertIn("a measure needs", check(rec(kind="measure"))[0][0])


class CommandTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        for name in ("spec.yaml", "stool.sculta", "decisions.json"):
            shutil.copy(STOOL / name, self.tmp)
        self.spec = self.tmp / "spec.yaml"

    def run_cmd(self, *args, stdin=None):
        return subprocess.run([sys.executable, str(SCRIPT), *map(str, args)], input=stdin,
                              capture_output=True, text=True, encoding="utf-8", timeout=60)

    def test_build_id(self):
        proc = self.run_cmd("build", self.spec)
        self.assertEqual((proc.returncode, proc.stdout.strip()), (0, BUILD))

    def test_save_numbers_records_per_round(self):
        for expected in ("r3-01", "r3-02"):
            proc = self.run_cmd("save", self.spec, "-", stdin=json.dumps(GOOD))
            self.assertEqual(proc.returncode, 0, proc.stdout)
            self.assertIn(f"SAVED {self.tmp / 'feedback' / (expected + '.json')}", proc.stdout)
        saved = json.loads((self.tmp / "feedback" / "r3-02.json").read_text(encoding="utf-8"))
        self.assertEqual((saved["id"], saved["text"]), ("r3-02", GOOD["text"]))
        self.assertEqual(next_id(self.tmp / "feedback", 4), "r4-01")

    def test_save_refuses_bad_record_and_writes_nothing(self):
        proc = self.run_cmd("save", self.spec, "-", stdin=json.dumps(rec(part="leg_9")))
        self.assertEqual(proc.returncode, 2)
        self.assertIn("ERROR", proc.stdout)
        self.assertFalse((self.tmp / "feedback").exists())

    def test_check_prints_warnings_and_passes(self):
        path = self.tmp / "r.json"
        path.write_text(json.dumps(rec(build="000000000000")), encoding="utf-8")
        proc = self.run_cmd("check", self.spec, path)
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertIn("WARN", proc.stdout)
        self.assertIn("OK", proc.stdout)


if __name__ == "__main__":
    unittest.main()
