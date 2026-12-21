"""check_spec.py on holes, openings, overlap depth, a cup's inside, capacity and box insets.

The end-to-end cases copy tests/fixtures/mug or models/enclosure into a temporary folder and plant one
fault (see test_hollow.run_model). Run: python3 -m unittest discover tests
"""
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "skill" / "scripts"))
import check_spec as cs  # noqa: E402
from test_hollow import fake_part, run_model  # noqa: E402


class FeatureModelsTest(unittest.TestCase):
    def test_models_pass_with_their_features(self):
        code, out = run_model("enclosure")
        self.assertEqual(code, 0, out)
        self.assertIn("note: lid: 4 hole(s) go through it (genus), as spec", out)
        self.assertIn("note: base: 1 hole(s) go through it (genus), as spec (1 opening(s))", out)
        self.assertRegex(out, r"note: base: opening on \+x at height 16: through the wall, width 9\.00")
        self.assertRegex(out, r"note: post_4: 1 blind hole\(s\) 10 deep from the top: found, diameter 2\.\d\d")
        code, out = run_model("mug")
        self.assertEqual(code, 0, out)
        self.assertRegex(out, r"note: handle\.side on body\.side: overlap 1\.75 mm deep \(max_depth 2\.5\)")
        self.assertRegex(out, r"note: handle\.side on body\.side: handle stays [\d.]+ mm clear of the inside of body")
        self.assertRegex(out, r"note: capacity of body filled to 10 below the rim: 34\d ml \(spec 350 ± 30\)")

    def test_blind_lid_holes(self):
        # the lid's hole cutters start above the lid's underside: the holes don't go through
        code, out = run_model("enclosure", (r"z0=base_height - lid_thickness\)", "z0=base_height + 1)"))
        self.assertEqual(code, 1, out)
        self.assertIn("lid: 0 hole(s) go through it (genus 0) vs spec 4 (4 hole(s)); a through hole may "
                      "have come out blind", out)

    def test_closed_slot(self):
        # the slot's cutter sits inside the wall and stops short of the outside
        code, out = run_model("enclosure", (r"^_wall_x = overall_width / 2 - base_wall / 2",
                                            "_wall_x = overall_width / 2 - base_wall * 2"))
        self.assertEqual(code, 1, out)
        self.assertIn("base: 0 hole(s) go through it (genus 0) vs spec 1 (1 opening(s))", out)
        self.assertIn("base: opening on +x at height 16: doesn't go through the wall at its centre height "
                      "(cut, but closed)", out)

    def test_slot_at_wrong_height(self):
        code, out = run_model("enclosure", (r"^base_opening_centre_height = base_height / 2",
                                            "base_opening_centre_height = base_height / 2 + 5"))
        self.assertEqual(code, 1, out)
        self.assertIn("base: opening on +x at height 16: doesn't go through the wall at its centre height "
                      "(no cut there", out)

    def test_slot_too_wide(self):
        code, out = run_model("enclosure", (r"^base_opening_width = 9", "base_opening_width = 12"))
        self.assertEqual(code, 1, out)
        self.assertIn("base: opening on +x at height 16: width 12.00 vs spec 9", out)

    def test_pilot_holes_too_shallow(self):
        code, out = run_model("enclosure", (r"^post_1_hole_depth = 10", "post_1_hole_depth = 6"))
        self.assertEqual(code, 1, out)
        self.assertRegex(out, r"post_1: 1 blind hole\(s\) 10 deep from the top: sections .* differ by 0")

    def test_posts_away_from_walls(self):
        code, out = run_model("enclosure", (r"^_post_x = _inner_w / 2 - _post_r(?= )",
                                            "_post_x = _inner_w / 2 - _post_r - 3"))
        self.assertEqual(code, 1, out)
        self.assertIn("post_1.bottom on base.inner_bottom: inset_x 3.00 (gap to the nearest inner wall along x) "
                      "vs spec 0", out)
        self.assertNotIn("inset_y", out)

    def test_handle_into_the_cavity(self):
        code, out = run_model("mug", (r"^_handle_root_x = .*", "_handle_root_x = _r_in - 2"))
        self.assertEqual(code, 1, out)
        self.assertIn("handle.side on body.side: handle reaches the inside of body", out)
        self.assertRegex(out, r"handle\.side on body\.side: they overlap [\d.]+ mm deep .* vs max_depth 2\.5")

    def test_mug_too_small(self):
        code, out = run_model("mug", spec_edit=(r"capacity_ml: 350", "capacity_ml: 450"))
        self.assertEqual(code, 1, out)
        self.assertRegex(out, r"capacity of body filled to 10 below the rim: 34\d ml vs spec 450 ml")

    def test_opening_with_a_number_is_spec_error(self):
        code, out = run_model("enclosure", spec_edit=(r"width: opening_width", "width: 9"))
        self.assertEqual(code, 2, out)
        self.assertIn("ERROR spec: openings 1: width must name one of base's sizes", out)


class FeatureSpecTest(unittest.TestCase):
    def spec(self):
        return {"parts": {"tub": {"shape": "open_box", "width": 40, "depth": 30, "height": 20, "wall": 2,
                                  "bottom_thickness": 2, "slot_w": 5, "slot_h": 3, "slot_z": 10},
                          "peg": {"shape": "rod", "diameter": 4, "length": 10, "deep": 4},
                          "plate": {"shape": "disc", "diameter": 50, "thickness": 3}},
                "contacts": []}

    def errors(self, **blocks):
        spec = self.spec()
        spec.update(blocks)
        return cs.check_faces(spec)

    def test_good_blocks(self):
        self.assertEqual(self.errors(
            holes={"plate": 3, "peg": {"blind": 1, "depth": "deep"}},
            openings=[{"part": "tub", "on": "-y", "width": "slot_w", "height": "slot_h", "centre_height": "slot_z"}],
            checks={"capacity_ml": 20, "capacity_tolerance_ml": 2, "fill_below_rim": 0},
            contacts=[{"a": "peg.bottom", "b": "tub.inner_bottom", "inset_x": 0, "inset_y": 3},
                      {"a": "peg.side", "b": "plate.side", "overlap": True, "max_depth": 1}]), [])

    def test_bad_blocks(self):
        errs = self.errors(
            holes={"ghost": 1, "peg": {"blind": 1}, "plate": {"through": 1.5}},
            openings=[{"part": "plate", "on": "up", "width": "slot_w", "height": 3, "centre_height": "slot_z"}],
            checks={"capacity_ml": 20},
            contacts=[{"a": "peg.side", "b": "plate.side", "max_depth": 1},
                      {"a": "peg.bottom", "b": "plate.top", "inset_x": 0}])
        for want in ("holes: ghost: not a part", "holes: peg: needs depth", "holes: plate: through must be a whole",
                     "openings 1: plate is a disc", "openings 1: on must be one of", "openings 1: height must name",
                     "checks: capacity_tolerance_ml must be a number", "max_depth is for a contact with overlap: true",
                     "inset_x and inset_y are for a part standing on an open_box's inner_bottom"):
            self.assertTrue(any(want in e for e in errs), (want, errs))

    def test_capacity_needs_a_part_when_two_are_hollow(self):
        spec = self.spec()
        spec["parts"]["cup"] = {"shape": "cup", "diameter": 10, "height": 10, "wall": 1, "bottom_thickness": 1}
        spec["checks"] = {"capacity_ml": 1, "capacity_tolerance_ml": 1, "fill_below_rim": 0}
        self.assertTrue(any("capacity_part" in e for e in cs.check_faces(spec)))

    def test_new_contact_values_need_sources(self):
        spec = self.spec()
        spec["contacts"] = [{"a": "peg.bottom", "b": "tub.inner_bottom", "inset_x": 0, "inset_y": 3}]
        spec["checks"] = {"capacity_ml": 20, "capacity_tolerance_ml": 2, "fill_below_rim": 0}
        values = cs.spec_values(spec)
        for key in ("peg.inset_x", "peg.inset_y", "checks.capacity_ml", "checks.fill_below_rim"):
            self.assertIn(key, values)

    def test_genus(self):
        spec = self.spec()
        spec["holes"] = {"plate": 2}
        built = {"plate": {**fake_part([-25, -25, 0], [25, 25, 3]), "genus": 1}}
        fails = cs.check_genus(spec, built)
        self.assertTrue(any(f.startswith("plate: 1 hole(s) go through it (genus 1) vs spec 2") for f in fails), fails)
        del built["plate"]["genus"]
        self.assertTrue(any("Sculta gave no genus" in f for f in cs.check_genus(spec, built)))

    def test_unrecognised_query_output_fails_loudly(self):
        spec = self.spec()
        spec["openings"] = [{"part": "tub", "on": "+x", "width": "slot_w", "height": "slot_h", "centre_height": "slot_z"}]
        spec["contacts"] = [{"a": "peg.side", "b": "tub.side", "overlap": True, "max_depth": 1}]
        spec["checks"] = {"capacity_ml": 20, "capacity_tolerance_ml": 2, "fill_below_rim": 0}
        built = {"tub": fake_part([-20, -15, 0], [20, 15, 20]), "peg": fake_part([18, -2, 5], [22, 2, 15])}
        lines, plan = cs.feature_queries(spec, built, 0.2)
        self.assertTrue(lines)
        fails, notes = cs.measure_features(spec, built, plan, [], {}, {}, 1.0)
        self.assertEqual(notes, [])
        for want in ("opening on +x at height 10: can't check", "can't check max_depth",
                     "can't check that peg stays out of the inside of tub", "capacity of tub filled to 0 below the rim: can't measure"):
            self.assertTrue(any(want in f for f in fails), (want, fails))

    def test_clearance_parser(self):
        text = ("query: clearance(handle, atelier_inside_body): CLEAR min_dist=1.3055 closest_a=[1,2,3] closest_b=[1,2,3]\n"
                "query: clearance(a, b): INTERSECTING (min_dist=0.0000, aabb_gap=[-2.195,-46.000,-77.980])")
        self.assertEqual(cs.parse_clearances(text), {("handle", "atelier_inside_body"): ("CLEAR", 1.3055),
                                                     ("a", "b"): ("INTERSECTING", 0.0)})


if __name__ == "__main__":
    unittest.main()
