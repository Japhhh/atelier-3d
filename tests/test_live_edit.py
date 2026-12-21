"""Live edits (roadmap stage 4): bundle.py ships the Sculta engine and the script with the
editable settings, live.js rebuilds and checks in plain words (run against the real engine in
node: studio/tests/live-engine.mjs), and feedback.py accepts what a live try sends.
The node part needs node and studio/node_modules (npm install). Run: python3 -m unittest discover tests
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "studio"))
sys.path.insert(0, str(ROOT / "studio" / "server"))
sys.path.insert(0, str(ROOT / "skill" / "scripts"))
import bundle  # noqa: E402
from decisions import script_settings  # noqa: E402
import studio  # noqa: E402
from check_spec import load_spec  # noqa: E402
from feedback import check_record  # noqa: E402
from portable import SCULTA_VERSION  # noqa: E402
from support import HAVE_BROWSER, HAVE_ENGINE, last_json, remove_tree, run_node  # noqa: E402
from test_studio import copy_stool  # noqa: E402

LIVE_E2E = ROOT / "studio" / "tests" / "liveedit.e2e.mjs"


@unittest.skipUnless(HAVE_ENGINE, "needs node and studio/node_modules/sculta-3d")
class LiveBundleTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.spec = copy_stool(cls.tmp / "models" / "stool")
        cls.out, cls.data = bundle.bundle(cls.spec, cls.tmp / "a")

    @classmethod
    def tearDownClass(cls):
        remove_tree(cls.tmp)

    def test_bundle_ships_engine_script_and_settings(self):
        live = self.data["live"]
        for f in (live["engine"], live["wasm"], live["script"], "live.js"):
            self.assertTrue((self.out / f).is_file(), f)
        names = {p["name"]: p for p in live["params"]}
        self.assertEqual(names["leg_diameter"], {"name": "leg_diameter", "value": 28, "step": 1, "locked": False})
        self.assertTrue(names["seat_height"]["locked"])
        self.assertNotIn("chord_tolerance", names)        # build quality, not a size
        self.assertEqual(len(self.data["contacts"]), 6)

    def test_no_setting_reads_twice_over(self):
        """A part called "base" once gave "Base base thickness"."""
        names = [n for f in sorted((ROOT / "models").glob("*/*.sculta"))
                 for n in script_settings(f.read_text(encoding="utf-8"))]
        code = ("import { settingLabel } from './viewer/liveui.js';"
                f"console.log(JSON.stringify({json.dumps(names)}.map(settingLabel)))")
        proc = run_node("--input-type=module", "-e", code, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        labels = last_json(proc)
        self.assertIn("Base bottom thickness", labels)
        for label in labels:
            words = label.lower().split()
            self.assertFalse([a for a, b in zip(words, words[1:]) if a == b], label)

    def test_bundle_carries_the_engines_licence(self):
        vendor = (self.out / self.data["live"]["engine"]).parent
        self.assertEqual((vendor / "LICENSE").read_bytes(), (bundle.SCULTA_PKG / "LICENSE").read_bytes())
        source = (vendor / "SOURCE.txt").read_text(encoding="utf-8")
        self.assertIn(self.data["live"]["version"], source)
        self.assertIn(f"https://github.com/wrong-nebula/sculta/archive/{bundle.SCULTA_COMMITS[SCULTA_VERSION]}", source)

    def test_live_checks_against_the_engine(self):
        proc = run_node("tests/live-engine.mjs", self.out, timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        r = last_json(proc)
        self.assertEqual((r["same"]["problems"], r["same"]["changed"]), ([], []))
        thick = r["thicker"]
        self.assertEqual(thick["problems"], [])
        self.assertEqual({(c["owner"], c["key"], c["from"], c["to"], c["agreed"]) for c in thick["changed"]},
                         {("leg_1", "diameter", 28, 32, True)})
        self.assertIn("Leg 1 and Leg 2 run into each other.", r["huge"]["problems"])
        # a knock-on: a higher seat makes the agreed legs longer
        self.assertIn(("leg_1", "length", 275, 295), {(c["owner"], c["key"], c["from"], c["to"]) for c in r["lifted"]["changed"]})
        self.assertIn("error", r["bad"])
        self.assertEqual(r["missing"], "no setting nope in the script")
        self.assertEqual(r["lastWins"], "x = 2 # a\nx = 7 # b\n")
        self.assertLess(r["fastest"], 500)               # the best of five: a busy computer can pause any one


@unittest.skipUnless(HAVE_ENGINE and HAVE_BROWSER, "needs node, studio/node_modules and Chrome")
class TrySizesInBrowserTest(unittest.TestCase):
    def test_try_sizes_and_send(self):
        import threading
        tmp = Path(tempfile.mkdtemp())
        try:
            spec = copy_stool(tmp / "models" / "stool")
            model = studio.Model(spec)
            studio.do_bundle(model)
            ready, box = threading.Event(), {}
            threading.Thread(target=studio.serve, args=(model, 0, False, lambda h: (box.update(h=h), ready.set()), False),
                             daemon=True).start()
            self.assertTrue(ready.wait(10))
            try:
                proc = run_node(LIVE_E2E, f"http://127.0.0.1:{box['h'].server_address[1]}/", timeout=600)
            finally:
                box["h"].shutdown()
            self.assertEqual(proc.returncode, 0, proc.stderr)
            r = last_json(proc)
            self.assertEqual(r["errors"], [])
            self.assertTrue(r["bodyHidden"])
            self.assertEqual(r["labels"], ["Seat height", "Seat diameter", "Seat thickness", "Leg diameter",
                                           "Leg distance from the edge", "Number of legs"])
            # agreed by name (seat_height) or because it changes an agreed size (the rest)
            self.assertEqual(set(r["agreedRows"]), {"Seat height", "Seat diameter", "Seat thickness", "Leg diameter"})
            self.assertTrue(r["sendDisabled"])
            self.assertIn("Leg 1 and Leg 2 run into each other.", r["huge"])
            self.assertIn("Checked: everything still touches", r["ok"])
            self.assertIn("Legs: Diameter 28 → 36 mm (agreed)", r["ok"])
            self.assertTrue(r["draft"])
            self.assertAlmostEqual(r["legBefore"], 28, delta=0.2)
            self.assertAlmostEqual(r["legDraft"], 36, delta=0.2)
            self.assertIn("Nothing is saved", r["hint"])
            self.assertEqual(r["queuedLabel"], "Send 1 comment to your assistant")
            self.assertIn("Diameter 28 → 36 mm", r["bubble"])
            self.assertEqual(r["afterReset"], {"draft": False, "leg": r["legBefore"], "value": "28"})
            self.assertGreater(r["cutRangeDraft"][1], 400)           # the 450 mm draft can be cut near its top
            self.assertLessEqual(r["leak"], 0)                         # Size on and off frees what it made
            self.assertGreater(r["refClear"], 0)                       # the hand stays clear of a wider draft seat
            self.assertIn("not the sizes you're trying", r["dlNote"])
            self.assertEqual(r["dlItems"], ["For a 3D printer", "For CAD", "For Blender and 3D apps", "STL, one piece"])
            self.assertEqual((r["download"]["name"], r["download"]["zip"]), ("stool-version-1.3mf", True))
            self.assertGreater(r["download"]["size"], 10000)
            self.assertIn("Saved stool-version-1.3mf", r["dlStatus"])
            rec = json.loads((spec.parent / "feedback" / "r3-01.json").read_text(encoding="utf-8"))
            self.assertEqual((rec["kind"], rec["part"], rec["edit"], rec["text"]),
                             ("change", "leg_1", {"param": "leg_1.diameter", "from": 28, "to": 36}, "A bit sturdier"))
            self.assertEqual(rec["live"], {"settings": {"leg_diameter": 36}, "changes": [{"param": "leg_1.diameter", "from": 28, "to": 36}]})
            self.assertTrue((spec.parent / "feedback" / rec["screenshot"]).read_bytes().startswith(b"\xff\xd8"))
        finally:
            remove_tree(tmp)


class LiveRecordTest(unittest.TestCase):
    def setUp(self):
        self.spec = load_spec(ROOT / "models" / "stool" / "spec.yaml")

    def rec(self, **kw):
        return {"schema": "atelier.feedback/1", "model": "stool", "build": "abc", "round": 3, "kind": "change",
                "part": "leg_1", "text": "", "edit": {"param": "leg_1.diameter", "from": 28, "to": 32},
                "live": {"settings": {"leg_diameter": 32}, "changes": [{"param": "leg_1.diameter", "from": 28, "to": 32}]}, **kw}

    def test_screenshot_must_be_a_picture_name(self):
        self.assertEqual(check_record(self.rec(screenshot="r3-01.jpg"), self.spec)[0], [])
        self.assertTrue(check_record(self.rec(screenshot="/Users/x/.ssh/id_rsa"), self.spec)[0])

    def test_cut_face(self):
        rec = self.rec(cut={"axis": "across", "at_mm": 150})
        self.assertEqual(check_record(rec, self.spec)[0], [])
        self.assertTrue(check_record(self.rec(cut={"axis": "diagonal", "at_mm": 1}), self.spec)[0])
        text = "\n".join(studio.describe({"type": "feedback", "id": "r3-01", "file": "f", "warnings": [], "record": rec}, {}))
        self.assertIn("on a cut face: Studio's Cut (across at 150 mm)", text)

    def test_good_and_described(self):
        self.assertEqual(check_record(self.rec(), self.spec)[0], [])
        text = "\n".join(studio.describe({"type": "feedback", "id": "r3-01", "file": "f", "warnings": [], "record": self.rec()}, {}))
        self.assertIn("tried live: leg_diameter = 32 (script settings)", text)
        self.assertIn("which changes leg_1.diameter 28 -> 32", text)

    def test_bad(self):
        for live in ({}, {"settings": {}}, {"settings": {"leg_diameter": "big"}},
                     {"settings": {"leg_diameter": 32}, "changes": [{"param": "x"}]}):
            self.assertTrue(check_record(self.rec(live=live), self.spec)[0], live)


if __name__ == "__main__":
    unittest.main()
