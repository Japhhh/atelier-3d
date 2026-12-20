"""Live edits (roadmap stage 4): bundle.py ships the Sculta engine and the script with the
editable settings, live.js rebuilds and checks in plain words (run against the real engine in
node: studio/tests/live-engine.mjs), and feedback.py accepts what a live try sends.
The node part needs node and studio/node_modules (npm install). Run: python3 -m unittest discover tests
"""
import json
import shutil
import subprocess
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
import studio  # noqa: E402
from check_spec import load_spec  # noqa: E402
from feedback import check_record  # noqa: E402
from test_studio import copy_stool  # noqa: E402

HAVE_ENGINE = bool(shutil.which("node")) and (bundle.SCULTA_PKG / "wasm" / "sculta.wasm").is_file()


@unittest.skipUnless(HAVE_ENGINE, "needs node and studio/node_modules/sculta-3d")
class LiveBundleTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.spec = copy_stool(cls.tmp / "models" / "stool")
        cls.out, cls.data = bundle.bundle(cls.spec, cls.tmp / "a")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def test_bundle_ships_engine_script_and_settings(self):
        live = self.data["live"]
        for f in (live["engine"], live["wasm"], live["script"], "live.js"):
            self.assertTrue((self.out / f).is_file(), f)
        names = {p["name"]: p for p in live["params"]}
        self.assertEqual(names["leg_diameter"], {"name": "leg_diameter", "value": 28, "step": 1, "locked": False})
        self.assertTrue(names["seat_height"]["locked"])
        self.assertNotIn("chord_tolerance", names)        # build quality, not a size
        self.assertEqual(len(self.data["contacts"]), 6)

    def test_live_checks_against_the_engine(self):
        proc = subprocess.run(["node", "tests/live-engine.mjs", str(self.out)], capture_output=True, text=True,
                              timeout=60, cwd=ROOT / "studio")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        r = json.loads(proc.stdout.strip().splitlines()[-1])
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
        self.assertLess(thick["ms"], 500)


class LiveRecordTest(unittest.TestCase):
    def setUp(self):
        self.spec = load_spec(ROOT / "models" / "stool" / "spec.yaml")

    def rec(self, **kw):
        return {"schema": "atelier.feedback/1", "model": "stool", "build": "abc", "round": 3, "kind": "change",
                "part": "leg_1", "text": "", "edit": {"param": "leg_1.diameter", "from": 28, "to": 32},
                "live": {"settings": {"leg_diameter": 32}, "changes": [{"param": "leg_1.diameter", "from": 28, "to": 32}]}, **kw}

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
