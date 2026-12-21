"""check_spec.py must pass the real stool and catch each planted fault.

Faults are made from the current models/stool/stool.sculta at test time, so they follow
the model as it changes. Run: python3 -m unittest discover tests
"""
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHECKER = ROOT / "skill" / "scripts" / "check_spec.py"
SPEC = ROOT / "models" / "stool" / "spec.yaml"
SCRIPT = ROOT / "models" / "stool" / "stool.sculta"

# A leg built like _leg_at(i), but with its length changed by `delta` mm (top end moves).
LEG = ('{name} = cyl(leg_diameter / 2, leg_length + ({delta}), segs=_segs(leg_diameter / 2), '
       'at=(_leg_radius_pos * cos({i} * 2 * pi / leg_count), _leg_radius_pos * sin({i} * 2 * pi / leg_count), 0), '
       'z0=0) | mat("{name}")')


def run_check(source):
    with tempfile.TemporaryDirectory() as tmp:
        script = Path(tmp) / "stool.sculta"
        script.write_text(source, encoding="utf-8")
        proc = subprocess.run([sys.executable, str(CHECKER), str(SPEC), "--script", str(script)],
                              capture_output=True, text=True, encoding="utf-8", timeout=300)
    return proc.returncode, proc.stdout + proc.stderr


class CheckSpecTest(unittest.TestCase):
    def setUp(self):
        self.source = SCRIPT.read_text(encoding="utf-8")

    def assertCaught(self, source, *expected):
        code, out = run_check(source)
        self.assertEqual(code, 1, f"fault not caught (exit {code}):\n{out}")
        for pattern in expected:
            self.assertRegex(out, pattern)

    def test_real_stool_passes(self):
        code, out = run_check(self.source)
        self.assertEqual(code, 0, out)
        self.assertIn("PASS", out)

    def test_leg_3mm_short_floats(self):
        self.assertCaught(self.source + "\n" + LEG.format(name="leg_2", i=1, delta=-3) + "\n",
                          r"leg_2: size .* \(off -3 mm\)",
                          r"leg_2\.top on seat\.bottom: no contact")

    def test_leg_hairline_gap_inside_size_tolerance(self):
        # 0.3 mm is within the 1 mm size tolerance and lint reports nothing, so only the
        # missing contact can catch it.
        code, out = run_check(self.source + "\n" + LEG.format(name="leg_1", i=0, delta=-0.3) + "\n")
        self.assertEqual(code, 1, out)
        self.assertRegex(out, r"leg_1\.top on seat\.bottom: no contact")
        self.assertNotRegex(out, r"leg_1: size")

    def test_leg_pushed_into_seat(self):
        self.assertCaught(self.source + "\nleg_3 = leg_3 | move(0, 0, 5)\n",
                          r"leg_3\.top on seat\.bottom: Intersecting",
                          r"leg_3\.bottom on floor: not on floor")

    def test_seat_too_thick(self):
        # Legs are derived from the seat, so contacts still hold; only sizes catch this.
        source, n = re.subn(r"^seat_thickness = 25\b", "seat_thickness = 27", self.source, flags=re.M)
        self.assertEqual(n, 1, "seat_thickness = 25 not found in stool.sculta")
        code, out = run_check(source)
        self.assertEqual(code, 1, out)
        self.assertRegex(out, r"seat: size 27 vs spec 25")
        self.assertNotRegex(out, r"no contact|Intersecting")

    def test_origins_at_world_origin(self):
        # Without pivot, every part's origin is (0, 0, 0): outside the seat and every leg.
        source, n = re.subn(r"^pivot\(.*\n", "", self.source, flags=re.M)
        self.assertEqual(n, 1, "pivot(...) line not found in stool.sculta")
        code, out = run_check(source)
        self.assertEqual(code, 1, out)
        for part in ("seat", "leg_1", "leg_2", "leg_3"):
            self.assertRegex(out, rf"{part}: origin \(0, 0, 0\) is outside the part")

    def test_inst_instance_fails(self):
        # Sculta's eval --json leaves instances out of its parts, so without this they'd pass unchecked.
        code, out = run_check(self.source + '\n_peg = cyl(5, 10, z0=seat_height) | mat("peg")\n'
                                            'inst(_peg, at=[(0, 0, 0)], name="peg")\n')
        self.assertEqual(code, 1, out)
        self.assertRegex(out, r"peg: in the export but not a part")


if __name__ == "__main__":
    unittest.main()
