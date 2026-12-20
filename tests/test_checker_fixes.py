"""check_spec.py: floors with drain holes, each wall side on its own, touching area of contacts,
through holes open end to end, overlap depth along the contact, and spec errors for broken parts.

End-to-end cases copy a model from models/ and plant one fault. Run: python3 -m unittest discover tests
"""
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_hollow import CHECKER, cs, run_model  # noqa: E402

FLIPPED = ("^_tri = .*$", "_tri = [(-_under_arm, _front - gusset_depth), (-(_under_arm - gusset_height), "
           "_front - gusset_depth), (-(_under_arm - gusset_height), _front)]")


def run_files(files):
    """Write {name: text} to a temporary model folder and run the checker on its spec.yaml."""
    with tempfile.TemporaryDirectory() as tmp:
        for name, text in files.items():
            (Path(tmp) / name).write_text(text)
        proc = subprocess.run([sys.executable, str(CHECKER), str(Path(tmp) / "spec.yaml")],
                              capture_output=True, text=True, timeout=300)
    return proc.returncode, proc.stdout + proc.stderr


class FloorWithHolesTest(unittest.TestCase):
    def test_plant_pot_with_drain_passes(self):
        code, out = run_model("plant_pot")
        self.assertEqual(code, 0, out)
        self.assertRegex(out, r"note: pot: wall .*bottom_thickness 3\.0\d")
        self.assertIn("pot: 1 hole(s) go through it (genus), as spec", out)

    def test_plant_pot_thin_floor_fails(self):
        code, out = run_model("plant_pot", (r"^pot_bottom_thickness = 3", "pot_bottom_thickness = 1.5"))
        self.assertEqual(code, 1, out)
        self.assertRegex(out, r"pot: bottom_thickness \(floor\) 1\.5\d vs spec 3")

    def test_floor_top_between_steps_still_flush(self):
        # a 2.03 mm floor is found as 2.05 (0.05 mm steps): the posts on it still count as flush
        code, out = run_model("enclosure", (r"^base_bottom_thickness = 2\b", "base_bottom_thickness = 2.03"),
                              (r"bottom_thickness: 2\b", "bottom_thickness: 2.03"))
        self.assertEqual(code, 0, out)
        self.assertIn("bottom_thickness 2.05", out)


class WallSidesTest(unittest.TestCase):
    SPEC = ("name: tray\nunits: mm\noverall: { height: 30, width: 100, depth: 60 }\nparts:\n"
            "  tray: { shape: open_box, width: 100, depth: 60, height: 30, wall: 2, bottom_thickness: 2 }\n"
            "contacts:\n  - { a: tray.bottom, b: floor }\ntolerance: 1.0\n")
    SCRIPT = ('units("mm")\npivot("base")\nchord_tolerance = 0.2\n'
              'tray = box(100, 60, 30, z0=0) | cut(box(96, 56, 30, at=({x}, 0, 0), z0=2)) | mat("tray")\n')

    def test_cavity_off_centre_fails_on_thin_side(self):
        code, out = run_files({"spec.yaml": self.SPEC, "tray.sculta": self.SCRIPT.format(x=1.9)})
        self.assertEqual(code, 1, out)
        self.assertRegex(out, r"tray: wall on its \+x side 0\.10 at z [\d.]+ vs spec 2")
        self.assertRegex(out, r"tray: wall on its -x side 3\.90")

    def test_centred_cavity_passes(self):
        code, out = run_files({"spec.yaml": self.SPEC, "tray.sculta": self.SCRIPT.format(x=0)})
        self.assertEqual(code, 0, out)
        self.assertIn("each side +x 2.00, -x 2.00, +y 2.00, -y 2.00", out)


class ContactAreaTest(unittest.TestCase):
    def test_bracket_passes_with_face_contacts(self):
        code, out = run_model("bracket")
        self.assertEqual(code, 0, out)
        self.assertRegex(out, r"gusset\.top on arm\.bottom: they touch over 39\d\.\d mm²")
        self.assertIn("back_plate: through holes along y: all 2 open end to end", out)

    def test_flipped_gusset_touches_only_along_an_edge(self):
        code, out = run_model("bracket", FLIPPED)
        self.assertEqual(code, 1, out)
        for c in ("gusset.top on arm.bottom", "gusset.side on back_plate.side"):
            self.assertRegex(out, rf"{c}: they touch over 0\.\d mm² \(0% .*only along an edge")
        self.assertNotRegex(out, r"- arm\.side on back_plate\.side")

    def test_edge_true_allows_an_edge_contact(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "bracket"
            shutil.copytree(Path(CHECKER).parents[2] / "models" / "bracket", folder)
            spec = (folder / "spec.yaml").read_text()
            spec = spec.replace("b: arm.bottom }", "b: arm.bottom, edge: true }")
            spec = spec.replace("{ a: gusset.side, b: back_plate.side }", "{ a: gusset.side, b: back_plate.side, edge: true }")
            (folder / "spec.yaml").write_text(spec)
            script = folder / "bracket.sculta"
            script.write_text(re.sub(FLIPPED[0], FLIPPED[1], script.read_text(), count=1, flags=re.M))
            proc = subprocess.run([sys.executable, str(CHECKER), str(folder / "spec.yaml")],
                                  capture_output=True, text=True, timeout=300)
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertIn("(edge: true)", proc.stdout)

    def test_edge_must_be_bool(self):
        spec = {"parts": {"a": {"shape": "box", "width": 1, "depth": 1, "height": 1},
                          "b": {"shape": "box", "width": 1, "depth": 1, "height": 1}},
                "contacts": [{"a": "a.top", "b": "b.bottom", "edge": "yes"}]}
        self.assertTrue(any("edge must be true or false" in e for e in cs.check_faces(spec)))


class HoleOpenTest(unittest.TestCase):
    def test_hole_behind_gusset_is_blocked(self):
        code, out = run_model("bracket", (r"^back_plate_upper_hole_height = 50", "back_plate_upper_hole_height = 100"),
                              (r"upper_hole_height: 50", "upper_hole_height: 100"))
        self.assertEqual(code, 1, out)
        self.assertIn("back_plate: through holes along y: gusset blocks a hole", out)

    def test_axis_needs_box_and_through(self):
        parts = {"p": {"shape": "rod", "diameter": 5, "length": 10}}
        self.assertTrue(any("box part only" in e for e in cs.check_faces(
            {"parts": parts, "holes": {"p": {"through": 1, "axis": "z"}}})))
        self.assertTrue(any("axis must be x, y or z" in e for e in cs.check_faces(
            {"parts": parts, "holes": {"p": {"through": 1, "axis": "up"}}})))


class OverlapDepthTest(unittest.TestCase):
    def test_pin_pushed_deep_fails_max_depth(self):
        spec = ("name: pin\nunits: mm\noverall: { height: 50, width: 40, depth: 40 }\nparts:\n"
                "  block: { shape: box, width: 40, depth: 40, height: 30 }\n"
                "  pin: { shape: rod, diameter: 1, length: 40 }\ncontacts:\n"
                "  - { a: block.bottom, b: floor }\n"
                "  - { a: pin.bottom, b: block.top, overlap: true, max_depth: 2 }\ntolerance: 1.0\n")
        script = ('units("mm")\npivot("base")\nblock = box(40, 40, 30, z0=0) | mat("block")\n'
                  'pin = cyl(0.5, 40, segs=16, at=(0, 0, 0), z0=10) | mat("pin")\n')
        code, out = run_files({"spec.yaml": spec, "pin.sculta": script})
        self.assertEqual(code, 1, out)
        self.assertIn("pin.bottom on block.top: they overlap 20.00 mm deep (its height (z)) vs max_depth 2", out)


class BrokenPartsTest(unittest.TestCase):
    BOX = {"shape": "box", "width": 1, "depth": 1, "height": 1}

    def errors(self, parts):
        return cs.check_faces({"parts": parts})

    def test_same_as_loops_are_spec_errors(self):
        self.assertTrue(any("loops back" in e for e in self.errors({"a": {"same_as": "a"}})))
        self.assertTrue(any("loops back" in e for e in self.errors({"a": {"same_as": "b"}, "b": {"same_as": "a"}})))
        self.assertIsNone(cs.resolved_shape({"same_as": "a"}, {"a": {"same_as": "a"}}))

    def test_part_that_is_not_a_block(self):
        spec = {"parts": {"a": self.BOX, "b": "a"}, "sources": {}}
        self.assertTrue(any("b: must be a { shape" in e for e in cs.check_faces(spec)))
        cs.spec_values(spec)                     # no crash

    def test_hollow_part_needs_numeric_wall(self):
        cup = {"shape": "cup", "diameter": 10, "height": 10, "bottom_thickness": 2}
        self.assertTrue(any("a cup needs wall" in e for e in self.errors({"c": cup})))
        self.assertTrue(any("wall must be a number" in e for e in self.errors({"c": {**cup, "wall": "2"}})))


if __name__ == "__main__":
    unittest.main()
