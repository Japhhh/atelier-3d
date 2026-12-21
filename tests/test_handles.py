"""Drag handles (roadmap stage 4): handles.js puts grips on the selected part's faces, finds the
script setting each face follows by asking the engine, and drags it through Try sizes; the record
sent afterwards carries live.drag. The browser part needs node, studio/node_modules (npm install)
and Chrome. Run: python3 -m unittest discover tests
"""
import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "studio"))
sys.path.insert(0, str(ROOT / "studio" / "server"))
sys.path.insert(0, str(ROOT / "skill" / "scripts"))
import studio  # noqa: E402
from check_spec import load_spec  # noqa: E402
from feedback import check_record  # noqa: E402
from support import HAVE_BROWSER, HAVE_ENGINE, HAVE_NODE, last_json, remove_tree, run_node  # noqa: E402
from test_studio import copy_stool  # noqa: E402

E2E = ROOT / "studio" / "tests" / "handles.e2e.mjs"
HEAVY = ROOT / "studio" / "tests" / "heavy.e2e.mjs"


@unittest.skipUnless(HAVE_NODE, "needs node")
class DragMathTest(unittest.TestCase):
    def run_js(self, expr):
        code = f'import("./viewer/handles.js").then((h) => console.log(JSON.stringify({expr})))'
        proc = run_node("--input-type=module", "-e", code, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)

    def test_drag_value_snaps_to_the_step(self):
        self.assertEqual(self.run_js("[h.dragValue(25, 1, 1, 4.6), h.dragValue(300, 1, 0.5, 10.2), "
                                     "h.dragValue(275, 1, -1, 7), h.dragValue(3, 0.5, 1, -10), h.dragValue(25.3, 1, 1, 2)]"),
                         [30, 320, 268, 0.5, 27.3])

    def test_face_setting_prefers_own_size_then_least_else(self):
        box = lambda lo, hi: {"bbox_min": lo, "bbox_max": hi, "size": [b - a for a, b in zip(lo, hi)]}
        base = {"seat": box([-150, -150, 275], [150, 150, 300]), "leg_1": box([0, -14, 0], [28, 14, 275])}
        probes = [  # seat_height: everything rises, legs grow; seat_thickness: seat grows down, legs shrink
            {"param": "seat_height", "step": 1, "agreed": True,
             "built": {"seat": box([-150, -150, 276], [150, 150, 301]), "leg_1": box([0, -14, 0], [28, 14, 276])}},
            {"param": "seat_thickness", "step": 1, "agreed": True,
             "built": {"seat": box([-150, -150, 274], [150, 150, 300]), "leg_1": box([0, -14, 0], [28, 14, 274])}},
            {"param": "nothing", "step": 1, "agreed": False, "built": base},
        ]
        got = self.run_js(f"[h.FACES[0], h.FACES[1], h.FACES[3]].map((f) => [h.faceSetting('seat', f, {json.dumps(base)}, "
                          f"{json.dumps(probes)}), h.faceSetting('leg_1', f, {json.dumps(base)}, {json.dumps(probes)})])")
        (seat_top, leg_top), (seat_bottom, leg_bottom), (seat_left, _) = got
        self.assertEqual((seat_top["param"], seat_top["perUnit"]), ("seat_height", 1))
        self.assertEqual((seat_bottom["param"], seat_bottom["perUnit"], seat_bottom["own"]), ("seat_thickness", 1, True))
        self.assertEqual(leg_top["param"], "seat_height")       # resizes nothing else, where thickness resizes the seat
        self.assertIsNone(leg_bottom)                           # nothing moves the foot: no handle
        self.assertIsNone(seat_left)


@unittest.skipUnless(HAVE_ENGINE and HAVE_BROWSER, "needs node, studio/node_modules and Chrome")
class DragHandlesInBrowserTest(unittest.TestCase):
    def test_drag_handles(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            spec = copy_stool(tmp / "models" / "stool")
            model = studio.Model(spec)
            studio.do_bundle(model)
            ready, box = threading.Event(), {}
            threading.Thread(target=studio.serve, args=(model, 0, False, lambda h: (box.update(h=h), ready.set()), False),
                             daemon=True).start()
            self.assertTrue(ready.wait(10))
            args = [E2E, f"http://127.0.0.1:{box['h'].server_address[1]}/"]
            if os.environ.get("ATELIER_SHOTS"):
                args.append(os.environ["ATELIER_SHOTS"])
            try:
                proc = run_node(*args, timeout=600)
            finally:
                box["h"].shutdown()
            self.assertEqual(proc.returncode, 0, proc.stderr)
            r = last_json(proc)
            self.assertEqual(r["errors"], [])
            self.assertEqual(r["none"], 0)                       # nothing selected, no handles

            # the seat: top follows the (agreed) seat height, underside the thickness, sides the diameter
            seat = r["seat"]
            self.assertEqual({f: s["param"] for f, s in seat.items()},
                             {"top": "seat_height", "bottom": "seat_thickness", "right": "seat_diameter",
                              "left": "seat_diameter", "front": "seat_diameter", "back": "seat_diameter"})
            self.assertEqual(seat["right"]["perUnit"], 0.5)      # a radius moves half the diameter
            self.assertTrue(all(s["agreed"] for s in seat.values()))

            t = r["topDrag"]
            self.assertTrue(t["panelOpen"] and t["draft"] and t["cameraStill"])
            new = int(t["field"])
            self.assertGreater(new, 300)
            self.assertAlmostEqual(t["seatTop"], new, delta=0.2)  # the draft's seat top rose with it
            self.assertEqual(t["label"], f"Seat height 300 → {new} mm (agreed)")
            self.assertIsNone(t["labelAfter"])
            self.assertIn("Checked: everything still touches", t["status"])
            self.assertIn("This changes a size you agreed", t["status"])

            c = r["cancel"]                                      # Escape puts the value back
            self.assertNotEqual(c["during"], c["before"])
            self.assertEqual(c["after"], c["before"])

            b = r["bottomDrag"]
            self.assertEqual(b["param"], "seat_thickness")
            thick = int(b["field"])
            self.assertGreater(thick, 25)
            self.assertAlmostEqual(b["bottom"], 300 - thick, delta=0.2)
            self.assertTrue(b["label"].startswith("Seat thickness 25 → "))

            # a leg: the probe decides; its foot stands on the floor, so nothing moves it
            leg = r["leg"]
            self.assertNotIn("bottom", leg)
            self.assertEqual(leg["front"]["param"], "leg_diameter")
            self.assertEqual(leg["left"]["param"], "leg_diameter")
            self.assertEqual((leg["right"]["param"], leg["right"]["perUnit"], leg["right"]["agreed"]),
                             ("leg_inset_from_edge", -1, False))
            self.assertEqual(leg["top"]["param"], "seat_height")
            self.assertIn(["top", True], r["legBehind"])          # under the seat: drawn faint
            self.assertTrue(r["cutHidden"] and r["cutBack"])

            self.assertIn("Thickness 25 →", r["bubble"])
            rec = json.loads((spec.parent / "feedback" / "r3-01.json").read_text(encoding="utf-8"))
            to = int(r["sent"]["field"])
            self.assertEqual((rec["part"], rec["edit"]), ("seat", {"param": "seat.thickness", "from": 25, "to": to}))
            self.assertEqual(rec["live"]["settings"], {"seat_thickness": to})
            self.assertEqual(rec["live"]["drag"], {"part": "seat", "face": "bottom", "from_mm": 275, "to_mm": 300 - to})
        finally:
            remove_tree(tmp)

    def test_a_heavy_model_does_not_freeze_the_page(self):
        """A 93-setting truck once queued 93 half-second rebuilds when a part was clicked."""
        tmp = Path(tempfile.mkdtemp())
        try:
            model = studio.Model(copy_stool(tmp / "models" / "stool"))
            studio.do_bundle(model)
            ready, box = threading.Event(), {}
            threading.Thread(target=studio.serve, args=(model, 0, False, lambda h: (box.update(h=h), ready.set()), False),
                             daemon=True).start()
            self.assertTrue(ready.wait(10))
            try:
                proc = run_node(HEAVY, f"http://127.0.0.1:{box['h'].server_address[1]}/", timeout=600)
            finally:
                box["h"].shutdown()
            self.assertEqual(proc.returncode, 0, proc.stderr)
            r = last_json(proc)
            self.assertEqual(r["errors"], [])
            self.assertTrue(r["limitFound"])
            self.assertEqual((r["afterClick"], r["afterSecond"], r["afterPanel"]), (1, 1, 2))   # one timing build each
            self.assertEqual(r["grips"], 0)
            self.assertIn("This changes a size you agreed", r["status"])       # still said, on the try itself
        finally:
            remove_tree(tmp)


class DragRecordTest(unittest.TestCase):
    def setUp(self):
        self.spec = load_spec(ROOT / "models" / "stool" / "spec.yaml")

    def rec(self, drag):
        return {"schema": "atelier.feedback/1", "model": "stool", "build": "abc", "round": 3, "kind": "change",
                "part": "seat", "text": "", "edit": {"param": "seat.thickness", "from": 25, "to": 30},
                "live": {"settings": {"seat_thickness": 30}, "changes": [{"param": "seat.thickness", "from": 25, "to": 30}],
                         "drag": drag}}

    def test_good_and_described(self):
        rec = self.rec({"part": "seat", "face": "bottom", "from_mm": 275, "to_mm": 270})
        self.assertEqual(check_record(rec, self.spec)[0], [])
        text = "\n".join(studio.describe({"type": "feedback", "id": "r3-01", "file": "f", "warnings": [], "record": rec}, {}))
        self.assertIn("tried live: seat_thickness = 30", text)
        self.assertIn("by dragging seat's bottom face from z = 275 to 270 mm", text)

    def test_bad(self):
        for drag in ("top", {"part": "seat"}, {"part": "seat", "face": "up", "from_mm": 1, "to_mm": 2},
                     {"part": "", "face": "top", "from_mm": 1, "to_mm": 2}, {"part": "seat", "face": "top", "from_mm": "a", "to_mm": 2}):
            self.assertTrue(check_record(self.rec(drag), self.spec)[0], drag)


if __name__ == "__main__":
    unittest.main()
