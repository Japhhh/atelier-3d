"""decisions.py: locked values hold, can't be changed without --change, rounds are recorded,
diffs and commit messages come from git, and the build check fails when an agreed value moved.
Run: python3 -m unittest discover tests
"""
import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "skill" / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "studio"))
import decisions  # noqa: E402
from support import remove_tree  # noqa: E402
from test_studio import copy_stool  # noqa: E402


def run(*args):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = decisions.main([str(a) for a in args])
    return code, buf.getvalue()


class SettingsTest(unittest.TestCase):
    def test_script_settings(self):
        s = decisions.script_settings('units("mm")\npivot("base")  # origin\nseat_height = 300\nchord_tolerance = 0.2\n'
                                      'finish = "oak"\n_helper = 4\nleg_length = _seat_bottom\n  indented = 3\n')
        self.assertEqual(s, {"pivot": "base", "seat_height": 300, "chord_tolerance": 0.2, "finish": "oak"})

    def test_values_follow_same_as_and_contacts(self):
        spec = {"overall": {"height": 300}, "parts": {"leg_1": {"shape": "rod", "diameter": 28}, "leg_2": {"same_as": "leg_1"}},
                "contacts": [{"a": "leg_2.top", "b": "seat.bottom", "inset_from_edge": 35, "inset_to": "outer_face"}]}
        v = decisions.values(spec, "seat_height = 300\n")
        self.assertEqual((v["overall.height"], v["leg_2.diameter"], v["leg_2.inset_to"], v["seat_height"]),
                         (300, 28, "outer_face", 300))
        self.assertNotIn("leg_2.diameter", decisions.values(spec, "", expand=False))


class DecisionsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.spec = copy_stool(self.tmp / "models" / "stool")
        self.script = self.spec.parent / "stool.sculta"
        self.dec = self.spec.parent / "decisions.json"

    def tearDown(self):
        remove_tree(self.tmp)

    def locked(self):
        return json.loads(self.dec.read_text(encoding="utf-8"))["locked"]

    def test_stool_holds(self):
        code, out = run("check", self.spec)
        self.assertEqual((code, out.strip()), (0, "OK 9 locked values hold"))

    def test_moved_value_is_broken(self):
        self.script.write_text(self.script.read_text(encoding="utf-8").replace("chord_tolerance = 0.2", "chord_tolerance = 0.5"), encoding="utf-8")
        self.spec.write_text(self.spec.read_text(encoding="utf-8").replace("diameter: 28", "diameter: 32"), encoding="utf-8")
        code, out = run("check", self.spec)
        self.assertEqual(code, 1)
        self.assertIn("BROKEN locked leg_1.diameter = 28 was agreed, but it is now 32", out)
        self.assertIn("BROKEN locked chord_tolerance = 0.2", out)

    def test_lock_unlock_and_change(self):
        self.assertEqual(run("lock", self.spec, "seat.edge_fillet")[1].strip(), "LOCKED seat.edge_fillet = 0")
        self.assertEqual(self.locked()["seat.edge_fillet"], 0)
        self.assertIn("already locked", run("lock", self.spec, "seat.edge_fillet")[1])
        code, out = run("lock", self.spec, "leg_1.diameter", "32")       # the spec still says 28
        self.assertEqual(code, 2)
        self.assertIn("make the edit first", out)
        self.spec.write_text(self.spec.read_text(encoding="utf-8").replace("diameter: 28", "diameter: 32"), encoding="utf-8")
        code, out = run("lock", self.spec, "leg_1.diameter", "32")       # agreed: needs --change
        self.assertEqual(code, 2)
        self.assertIn("needs the person's yes", out)
        code, out = run("lock", self.spec, "leg_1.diameter", "32", "--change")
        self.assertEqual((code, out.strip()), (0, "CHANGED leg_1.diameter 28 -> 32 (agreed again)"))
        self.assertEqual(self.locked()["leg_1.diameter"], 32)
        self.assertEqual(run("check", self.spec)[0], 0)
        self.assertEqual(run("unlock", self.spec, "leg_1.diameter")[1].strip(), "UNLOCKED leg_1.diameter (was 32)")
        self.assertNotIn("leg_1.diameter", self.locked())
        self.assertEqual(run("lock", self.spec, "no_such.thing")[0], 2)

    def test_unknown_key_refused_with_a_suggestion(self):
        code, out = run("lock", self.spec, "leg_1.diamter", "28")
        self.assertEqual(code, 2)
        self.assertIn("did you mean leg_1.diameter", out)
        self.assertNotIn("leg_1.diamter", self.locked())

    def test_two_contacts_of_one_part_are_told_apart(self):
        spec = {"parts": {"a": {}, "b": {}}, "contacts": [
            {"a": "a.top", "b": "b.bottom", "inset_from_edge": 5, "inset_to": "center"},
            {"a": "a.side", "b": "b.side", "inset_from_edge": 9, "inset_to": "center"}]}
        v = decisions.values(spec, "")
        self.assertEqual((v["a.top.inset_from_edge"], v["a.side.inset_from_edge"]), (5, 9))
        self.assertNotIn("a.inset_from_edge", v)

    def test_new_contact_settings_and_checks_lockable(self):
        spec = {"parts": {"post_1": {}, "base": {}}, "checks": {"capacity_ml": 350},
                "contacts": [{"a": "post_1.bottom", "b": "base.inner_bottom", "inset_x": 0, "inset_y": 0},
                             {"a": "handle.side", "b": "body.side", "overlap": True, "max_depth": 2.5}]}
        v = decisions.values(spec, "")
        self.assertEqual((v["post_1.inset_x"], v["handle.max_depth"], v["checks.capacity_ml"]), (0, 2.5, 350))

    def test_last_assignment_counts_and_exponents(self):
        self.assertEqual(decisions.script_settings("x = 2\nx = 3\ny = 1e3\n"), {"x": 3, "y": 1000.0})

    def test_spec_and_script_setting_must_agree(self):
        self.spec.write_text(self.spec.read_text(encoding="utf-8").replace("thickness: 25", "thickness: 30"), encoding="utf-8")
        self.dec.write_text('{"locked": {}, "history": []}', encoding="utf-8")
        code, out = run("check", self.spec)
        self.assertEqual(code, 1)
        self.assertIn("seat.thickness is 30 in the spec but the script sets seat_thickness = 25", out)

    def test_lock_several_keys(self):
        code, out = run("lock", self.spec, "seat.edge_fillet", "leg_count")
        self.assertEqual(code, 0)
        self.assertEqual((self.locked()["seat.edge_fillet"], self.locked()["leg_count"]), (0, 3))
        self.assertIn("LOCKED leg_count = 3", out)

    def test_accept_needs_a_passing_build_and_a_new_build(self):
        self.assertIn("already accepted as round 2", run("accept", self.spec, "--edit", "same")[1])
        self.script.write_text(self.script.read_text(encoding="utf-8") + "# round 3\n", encoding="utf-8")          # a new build
        self.assertEqual(run("accept", self.spec, "--edit", "first")[0], 0)
        code, out = run("accept", self.spec, "--edit", "again")
        self.assertEqual(code, 1)
        self.assertIn("already accepted as round 3", out)
        self.script.write_text(self.script.read_text(encoding="utf-8").replace("leg_diameter = 28", "leg_diameter = 32"), encoding="utf-8")
        code, out = run("accept", self.spec, "--edit", "thicker legs")   # the spec still says 28 mm
        self.assertEqual(code, 1)
        self.assertIn("the build check fails", out)

    def test_accept_round(self):
        self.script.write_text(self.script.read_text(encoding="utf-8") + "# round 3\n", encoding="utf-8")          # a new build
        code, out = run("accept", self.spec, "--edit", "seat.edge_fillet 0 -> 8")
        self.assertEqual((code, out.strip()), (0, "ACCEPTED round 3: seat.edge_fillet 0 -> 8"))
        self.assertEqual(json.loads(self.dec.read_text(encoding="utf-8"))["history"][-1],
                         {"round": 3, "edits": ["seat.edge_fillet 0 -> 8"], "accepted": True,
                          "build": decisions.hashlib.sha1(self.script.read_bytes()).hexdigest()[:12]})
        self.spec.write_text(self.spec.read_text(encoding="utf-8").replace("thickness: 25", "thickness: 30"), encoding="utf-8")
        code, out = run("accept", self.spec)
        self.assertEqual(code, 1)                                         # a broken agreement blocks it
        self.assertIn("seat.thickness", out)

    def test_diff_and_message_from_git(self):
        git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com"]
        subprocess.run(["git", "init", "-q"], cwd=self.tmp, check=True)
        subprocess.run(git + ["add", "-A"], cwd=self.tmp, check=True)
        subprocess.run(git + ["commit", "-qm", "r2"], cwd=self.tmp, check=True)
        self.assertIn("no value changes", run("diff", self.spec)[1])
        self.spec.write_text(self.spec.read_text(encoding="utf-8").replace("edge_fillet: 0", "edge_fillet: 8"), encoding="utf-8")
        self.script.write_text(self.script.read_text(encoding="utf-8").replace("leg_count = 3", "leg_count = 4"), encoding="utf-8")
        code, out = run("diff", self.spec)
        self.assertEqual(out.splitlines(), ["leg_count 3 -> 4", "seat.edge_fillet 0 -> 8 mm"])
        self.assertEqual(run("diff", self.spec, "--message")[1].strip(), "stool: leg_count 3 -> 4, seat.edge_fillet 0 -> 8 mm")
        self.assertEqual(run("accept", self.spec, "--from-git", "HEAD", "--no-check")[0], 0)
        self.assertEqual(json.loads(self.dec.read_text(encoding="utf-8"))["history"][-1]["edits"], ["leg_count 3 -> 4", "seat.edge_fillet 0 -> 8"])

    def test_build_check_fails_on_broken_agreement(self):
        import bundle
        self.script.write_text(self.script.read_text(encoding="utf-8").replace("chord_tolerance = 0.2", "chord_tolerance = 0.3"), encoding="utf-8")
        _, data = bundle.bundle(self.spec, self.tmp / "out")
        self.assertFalse(data["check"]["pass"])
        self.assertTrue(any("locked chord_tolerance" in p for p in data["check"]["problems"]), data["check"]["problems"])


if __name__ == "__main__":
    unittest.main()
