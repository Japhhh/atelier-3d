"""check_spec.py on hollow shapes (cup, open_box), contact faces and per-axis box sizes.

The end-to-end cases copy tests/fixtures/mug or models/enclosure into a temporary folder and plant one
fault, so the enclosure cases follow the model as it changes. Run: python3 -m unittest discover tests
"""
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHECKER = ROOT / "skill" / "scripts" / "check_spec.py"
sys.path.insert(0, str(ROOT / "skill" / "scripts"))
import check_spec as cs  # noqa: E402


def run_model(model, script_edit=None, spec_edit=None):
    """Copy a model, apply (pattern, replacement) edits to its script/spec, run the checker."""
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp) / model
        fixture = ROOT / "tests" / "fixtures" / model      # the mug with its handle on
        shutil.copytree(fixture if fixture.is_dir() else ROOT / "models" / model, folder)
        for name, edit in ((f"{model}.sculta", script_edit), ("spec.yaml", spec_edit)):
            if edit:
                path = folder / name
                text, n = re.subn(edit[0], edit[1], path.read_text(encoding="utf-8"), flags=re.M)
                assert n == 1, f"{edit[0]!r} not found once in {model}/{name}"
                path.write_text(text, encoding="utf-8")
        proc = subprocess.run([sys.executable, str(CHECKER), str(folder / "spec.yaml")],
                              capture_output=True, text=True, encoding="utf-8", timeout=300)
    return proc.returncode, proc.stdout + proc.stderr


class HollowModelsTest(unittest.TestCase):
    def test_mug_passes_as_cup(self):
        code, out = run_model("mug")
        self.assertEqual(code, 0, out)
        self.assertRegex(out, r"note: body: wall 3\.\d+ measured at \d heights, bottom_thickness 6\.00")
        self.assertIn("handle.side on body.side: checked by touch only, not by height", out)

    def test_enclosure_passes_as_open_box(self):
        code, out = run_model("enclosure")
        self.assertEqual(code, 0, out)
        self.assertRegex(out, r"note: base: wall 2\.00 measured at \d heights")

    def test_floor_thinned_posts_float(self):
        # The cavity starts 1.5 mm lower: the floor is 0.5 mm thick and the posts (still from
        # z 2) float above it while touching the walls, so lint alone sees them touching.
        code, out = run_model("enclosure", (r"^(_cavity = box\(.*)z0=_floor_top\)", r"\1z0=_floor_top - 1.5)"))
        self.assertEqual(code, 1, out)
        self.assertRegex(out, r"base: bottom_thickness \(floor\) 0\.5\d vs spec 2")
        for post in ("post_1", "post_2", "post_3", "post_4"):
            self.assertRegex(out, rf"{post}\.bottom on base\.inner_bottom: {post}\.bottom at z 2 but "
                                  r"base\.inner_bottom at z 0\.5.*floats above the floor")

    def test_cup_wall_too_thin(self):
        code, out = run_model("mug", (r"^body_wall = 3\.5", "body_wall = 2.5"))
        self.assertEqual(code, 1, out)
        self.assertRegex(out, r"body: wall 2\.\d+ at z [\d.]+ vs spec 3\.5")

    def test_cup_floor_too_thick(self):
        code, out = run_model("mug", (r"^body_bottom_thickness = 6", "body_bottom_thickness = 8"))
        self.assertEqual(code, 1, out)
        self.assertRegex(out, r"body: bottom_thickness \(floor\) 8\.00 vs spec 6")

    def test_unknown_face_is_spec_error(self):
        code, out = run_model("mug", spec_edit=(r"b: body\.side", "b: body.banana"))
        self.assertEqual(code, 2, out)
        self.assertRegex(out, r"ERROR spec: contact handle\.side on body\.banana: body \(cup\) has no face 'banana'")

    def test_inner_bottom_on_a_box_is_spec_error(self):
        code, out = run_model("enclosure", spec_edit=(r"shape: open_box", "shape: box"))
        self.assertEqual(code, 2, out)
        self.assertRegex(out, r"base \(box\) has no face 'inner_bottom'; known: top, bottom, side")


def fake_part(lo, hi):
    return {"bbox_min": lo, "bbox_max": hi, "size": [h - l for l, h in zip(lo, hi)],
            "watertight": True, "non_manifold_edges": 0, "non_manifold_verts": 0}


class UnitTest(unittest.TestCase):
    def spec(self, **block):
        return {"tolerance": 1.0, "contacts": [{"a": "block.bottom", "b": "floor"}],
                "parts": {"block": {"shape": "box", "width": 10, "depth": 20, "height": 5, **block}}}

    def test_box_turned_90_fails_unless_rotated(self):
        result = {"parts": {"block": fake_part([0, 0, 0], [20, 10, 5])}, "lint": {}}
        fails = cs.check(self.spec(), result)
        self.assertTrue(any(re.match(r"block: width \(x\) 20 vs spec 10.*rotated: true", f) for f in fails), fails)
        self.assertTrue(any(f.startswith("block: depth (y) 10 vs spec 20") for f in fails), fails)
        self.assertEqual(cs.check(self.spec(rotated=True), result), [])

    def test_box_per_axis_passes(self):
        result = {"parts": {"block": fake_part([0, 0, 0], [10, 20, 5])}, "lint": {}}
        self.assertEqual(cs.check(self.spec(), result), [])

    def test_rotated_hollow_is_spec_error(self):
        spec = {"parts": {"tub": {"shape": "open_box", "width": 10, "depth": 10, "height": 5, "wall": 1,
                                  "bottom_thickness": 1, "rotated": True}}}
        self.assertTrue(any("can't be rotated" in e for e in cs.check_faces(spec)))

    def test_floor_contact_by_side_is_spec_error(self):
        spec = self.spec()
        spec["contacts"] = [{"a": "block.side", "b": "floor"}]
        self.assertTrue(any("by its top or bottom" in e for e in cs.check_faces(spec)))

    def test_pair_contact_needs_a_face(self):
        spec = self.spec()
        spec["parts"]["peg"] = {"shape": "rod", "diameter": 2, "length": 4}
        spec["contacts"] = [{"a": "peg", "b": "block.top"}]
        self.assertTrue(any("peg needs a face" in e for e in cs.check_faces(spec)))

    def test_unrecognised_section_output_fails_loudly(self):
        spec = {"parts": {"tub": {"shape": "cup", "diameter": 10, "height": 20, "wall": 1, "bottom_thickness": 2}}}
        built = {"tub": fake_part([-5, -5, 0], [5, 5, 20])}
        plan = cs.hollow_queries(spec, built)
        self.assertEqual(cs.parse_sections("query: section(tub, z=1.0) area=3 loops=1"), [])
        fails, _, hollow = cs.measure_hollow(spec, built, plan, [], 0.3)
        self.assertEqual(hollow, {})
        self.assertTrue(any("can't check wall or bottom_thickness" in f for f in fails), fails)

    def test_section_parser(self):
        line = ("query: section(body, z=50.000): loops=2 area=857.6171 perim=492.4381 "
                "xy=[-41.000,-41.000]..[41.000,41.000] size=[82.000,82.000]")
        self.assertEqual(cs.parse_sections("OK\n" + line), [("body", 50.0, 2, 857.6171, 492.4381)])


if __name__ == "__main__":
    unittest.main()
