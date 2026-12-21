"""Spec provenance (sources, image, scale_from) in check_spec.py, and compare.py's page.

The unit tests need no Sculta; the end-to-end ones build the real stool from a copy of its
spec with sources added. Run: python3 -m unittest discover tests
"""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "skill" / "scripts"
STOOL = ROOT / "models" / "stool"
sys.path.insert(0, str(SCRIPTS))
from check_spec import check_groups, check_sources, load_spec, spec_values  # noqa: E402

STOOL_SOURCES = """
sources:
  overall.height: given
  overall.width: given
  overall.depth: given
  seat.diameter: given
  seat.thickness: assumed
  seat.edge_fillet: assumed
  leg_1.diameter: assumed
  leg_1.length: given
  leg_1.inset_from_edge: assumed
  leg_2.inset_from_edge: assumed
  leg_3.inset_from_edge: assumed
"""
# A 1x1 PNG, enough to stand in for a photo or a render.
PNG = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010806000000"
                    "1f15c4890000000d49444154789c6360000002000001e221bc330000000049454e44ae426082")


def stool_spec(extra=STOOL_SOURCES):
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "spec.yaml"
        path.write_text((STOOL / "spec.yaml").read_text(encoding="utf-8") + extra, encoding="utf-8")
        return load_spec(path)


class SourceRulesTest(unittest.TestCase):
    def test_values_keyed_like_decisions(self):
        keys = set(spec_values(stool_spec("")))
        self.assertIn("seat.diameter", keys)
        self.assertIn("leg_1.inset_from_edge", keys)
        self.assertIn("overall.height", keys)
        self.assertNotIn("leg_2.same_as", keys)   # same_as parts add nothing

    def test_no_sources_block_is_still_valid(self):
        self.assertEqual(check_sources(stool_spec(""), STOOL), [])

    def test_complete_sources_pass(self):
        self.assertEqual(check_sources(stool_spec(), STOOL), [])

    def test_missing_unknown_and_bad_sources(self):
        extra = (STOOL_SOURCES.replace("  seat.thickness: assumed\n", "")
                 .replace("seat.edge_fillet: assumed", "seat.edge_fillet: guessed")
                 + "  seat.colour: given\n")
        errors = "\n".join(check_sources(stool_spec(extra), STOOL))
        self.assertIn("seat.thickness has no source", errors)
        self.assertIn("seat.edge_fillet is 'guessed'", errors)
        self.assertIn("seat.colour is not a value", errors)

    def test_derived_source(self):
        extra = STOOL_SOURCES.replace("leg_1.inset_from_edge: assumed", "leg_1.inset_from_edge: derived")
        self.assertEqual(check_sources(stool_spec(extra), STOOL), [])

    def test_image_values_need_an_uncertainty(self):
        extra = "scale_from: overall.height\n" + STOOL_SOURCES.replace("seat.diameter: given", "seat.diameter: image")
        self.assertIn("seat.diameter comes from the image but has no ± percent",
                      " ".join(check_sources(stool_spec(extra), STOOL)))
        bad = extra + "uncertainty:\n  seat.diameter: 0\n  seat.colour: 3\n"
        text = " ".join(check_sources(stool_spec(bad), STOOL))
        self.assertIn("seat.diameter must be a ± percent above 0", text)
        self.assertIn("uncertainty: seat.colour is not a value", text)
        good = extra + "uncertainty:\n  seat.diameter: 3\n  seat.thickness: 20\n"   # assumed may carry one too
        self.assertEqual(check_sources(stool_spec(good), STOOL), [])

    def test_image_values_need_a_given_scale(self):
        extra = STOOL_SOURCES.replace("seat.diameter: given", "seat.diameter: image") + "uncertainty:\n  seat.diameter: 3\n"
        self.assertIn("nothing sets its scale", " ".join(check_sources(stool_spec(extra), STOOL)))
        assumed = "scale_from: seat.thickness\n" + extra
        self.assertIn("must be a value the user gave",
                      " ".join(check_sources(stool_spec(assumed), STOOL)))
        for scale in ("overall.height", '"credit card in the photo, 85.6 mm"'):
            self.assertEqual(check_sources(stool_spec(f"scale_from: {scale}\n" + extra), STOOL), [])

    def test_image_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "reference").mkdir()
            (Path(tmp) / "reference" / "stool.png").write_bytes(PNG)
            good = "image: reference/stool.png\nimage_kind: angled_photo\nimage_view: iso\n"
            self.assertEqual(check_sources(stool_spec(good + STOOL_SOURCES), tmp), [])
            errors = " ".join(check_sources(stool_spec(
                "image: reference/missing.jpg\nimage_kind: photo\nimage_view: side\n"), tmp))
            for expected in ("missing.jpg not found", "image_kind must be", "image_view must be",
                             "needs a sources: block"):
                self.assertIn(expected, errors)


class GroupsTest(unittest.TestCase):
    def test_stool_groups_are_valid(self):
        self.assertEqual(check_groups(load_spec(STOOL / "spec.yaml")), [])

    def test_bad_groups(self):
        base = (STOOL / "spec.yaml").read_text(encoding="utf-8")
        bad = base.replace("  legs: { title: Legs, parts: leg_1 leg_2 leg_3 }",
                           "  legs: { title: Legs, parts: leg_1 leg_9 }\n  pair: { parts: leg_1 seat }\n  seat: { parts: leg_2 leg_3 }\n  solo: { parts: leg_2 }")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "spec.yaml"; path.write_text(bad, encoding="utf-8")
            errors = " ".join(check_groups(load_spec(path)))
        for expected in ("lists 'leg_9', which is not a part", "leg_1 is in both legs and pair",
                         "seat has the same name as a part", "solo needs at least two parts"):
            self.assertIn(expected, errors)


class EndToEndTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        shutil.copy(STOOL / "stool.sculta", self.tmp)
        (self.tmp / "reference").mkdir()
        (self.tmp / "reference" / "stool.png").write_bytes(PNG)

    def run_script(self, name, *args):
        return subprocess.run([sys.executable, str(SCRIPTS / name), *map(str, args)],
                              capture_output=True, text=True, encoding="utf-8", timeout=300)

    def write_spec(self, extra):
        spec = self.tmp / "spec.yaml"
        spec.write_text((STOOL / "spec.yaml").read_text(encoding="utf-8") + extra, encoding="utf-8")
        return spec

    def test_stool_with_sources_passes_and_reports_them(self):
        proc = self.run_script("check_spec.py", self.write_spec(STOOL_SOURCES))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("sources: 5 given, 0 derived, 0 image, 6 assumed", proc.stdout)

    def test_bad_sources_stop_before_building(self):
        proc = self.run_script("check_spec.py",
                               self.write_spec(STOOL_SOURCES.replace("given", "measured", 1)))
        self.assertEqual(proc.returncode, 2, proc.stdout)
        self.assertIn("ERROR spec: sources: overall.height is 'measured'", proc.stdout)

    def test_compare_page(self):
        spec = self.write_spec("image: reference/stool.png\nimage_kind: angled_photo\n"
                               "image_view: iso\nscale_from: overall.height\n" + STOOL_SOURCES)
        render = self.tmp / "stool_iso.png"
        render.write_bytes(PNG)
        proc = self.run_script("compare.py", spec, render)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        page = (self.tmp / "compare.html").read_text(encoding="utf-8")
        self.assertEqual(page.count("data:image/png;base64,"), 2)
        self.assertIn('<td>seat.thickness</td><td class="num">25</td><td class="assumed">', page)
        self.assertIn("iso view", page)

    def test_compare_needs_an_image(self):
        render = self.tmp / "stool_iso.png"
        render.write_bytes(PNG)
        proc = self.run_script("compare.py", self.write_spec(""), render)
        self.assertEqual(proc.returncode, 2)


if __name__ == "__main__":
    unittest.main()
