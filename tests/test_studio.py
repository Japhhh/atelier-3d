"""Studio: bundle.py writes a working viewer bundle, and the viewer (driven in headless Chrome)
shows the real model and makes feedback records that feedback.py accepts.

The browser part needs node, studio/node_modules (cd studio && npm install) and Chrome
(or $CHROME); it is skipped when any is missing. Run: python3 -m unittest discover tests
"""
import functools
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STOOL = ROOT / "models" / "stool"
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "studio"))
sys.path.insert(0, str(ROOT / "skill" / "scripts"))
import bundle  # noqa: E402
from check_spec import load_spec  # noqa: E402
from feedback import build_id, check_record  # noqa: E402
from support import HAVE_BROWSER, HAVE_NODE, last_json, remove_tree, run_node  # noqa: E402

E2E = ROOT / "studio" / "tests" / "viewer.e2e.mjs"


def copy_stool(dest):
    dest.mkdir(parents=True)
    for name in ("spec.yaml", "stool.sculta", "decisions.json"):
        shutil.copy(STOOL / name, dest)
    return dest / "spec.yaml"


class StudioTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.spec = copy_stool(cls.tmp / "models" / "stool")
        cls.a, cls.data = bundle.bundle(cls.spec, cls.tmp / "a")
        # b: bundled, then rebuilt with 32 mm legs, so it has a previous version to compare
        cls.b = cls.tmp / "b"
        bundle.bundle(cls.spec, cls.b)
        script = cls.spec.parent / "stool.sculta"
        script.write_text(script.read_text(encoding="utf-8").replace("leg_diameter = 28", "leg_diameter = 32"), encoding="utf-8")
        _, cls.rebuilt = bundle.bundle(cls.spec, cls.b)
        script.write_text(script.read_text(encoding="utf-8").replace("leg_diameter = 32", "leg_diameter = 28"), encoding="utf-8")

    @classmethod
    def tearDownClass(cls):
        remove_tree(cls.tmp)

    def test_bundle_contents(self):
        for f in ("index.html", "viewer.css", "viewer.js", "model.glb", "model.json"):
            self.assertTrue((self.a / f).is_file(), f)
        d = self.data
        self.assertEqual((d["title"], d["version"], d["round"], d["build"]), ("Low stool", 1, 3, build_id(STOOL / "stool.sculta")))
        self.assertTrue(d["check"]["pass"], d["check"]["problems"])
        self.assertEqual(d["groups"], {"legs": {"title": "Legs", "parts": ["leg_1", "leg_2", "leg_3"]}})
        self.assertEqual(d["locked"]["leg_1.diameter"], 28)
        self.assertIsNone(d["previous"])

    def test_rebuild_keeps_previous_and_reports_failed_check(self):
        self.assertTrue((self.b / "previous.glb").is_file())
        self.assertEqual(self.rebuilt["previous"]["build"], self.data["build"])
        self.assertFalse(self.rebuilt["check"]["pass"])
        self.assertTrue(any("leg_1: size" in p for p in self.rebuilt["check"]["problems"]), self.rebuilt["check"]["problems"])

    def test_versions_keep_their_build(self):
        self.assertEqual((self.rebuilt["version"], self.rebuilt["previous"]["version"]), (2, 1))
        (v,) = self.rebuilt["versions"]                   # the 28 mm stool; the failed one isn't listed
        self.assertEqual((v["version"], v["build"], v["round"], v["accepted"]), (1, self.data["build"], 2, True))
        self.assertEqual(v["glb"], f"builds/{self.data['build']}.glb")
        self.assertTrue((self.b / v["glb"]).is_file())
        self.assertTrue((self.b / "builds" / f"{self.rebuilt['build']}.glb").is_file())

    def test_a_new_model_is_a_new_version(self):
        spec, out = copy_stool(self.tmp / "v" / "stool"), self.tmp / "v_out"
        script = spec.parent / "stool.sculta"
        first = script.read_text(encoding="utf-8")

        def build(text):
            script.write_text(text, encoding="utf-8")
            d = bundle.bundle(spec, out)[1]
            return d["version"], [v["version"] for v in d["versions"]], d["check"]["pass"]
        self.assertEqual(build(first), (1, [1], True))
        self.assertEqual(build(first), (1, [1], True))                                      # nothing changed
        self.assertEqual(build(first + "\n# a\n"), (2, [1, 2], True))
        broken = first.replace("leg_diameter = 28", "leg_diameter = 32")
        self.assertEqual(build(broken), (3, [1, 2], False))
        self.assertEqual(build(broken), (3, [1, 2], False))
        self.assertEqual(build(first + "\n# b\n"), (3, [1, 2, 3], True))                    # the fix takes the number
        fixed = json.loads((out / "model.json").read_text(encoding="utf-8"))
        self.assertEqual(fixed["previous"]["version"], 2)                                  # not the failed try
        self.assertEqual(build(first), (4, [1, 2, 3, 4], True))                             # going back is a new version
        rows = json.loads((out / "model.json").read_text(encoding="utf-8"))["versions"]
        self.assertEqual([v["accepted"] for v in rows], [True, False, False, True])
        self.assertTrue(all((out / v["glb"]).is_file() for v in rows))
        self.assertTrue(all(v["at"] for v in rows[1:]))

    def test_before_is_the_last_version_even_if_it_failed_later(self):
        spec, out = copy_stool(self.tmp / "later" / "stool"), self.tmp / "later_out"
        script, plain = spec.parent / "stool.sculta", spec.read_text(encoding="utf-8")
        bundle.bundle(spec, out)
        script.write_text(script.read_text(encoding="utf-8") + "\n# 2\n", encoding="utf-8")
        _, second = bundle.bundle(spec, out)
        spec.write_text(plain.replace("thickness: 25", "thickness: 40"), encoding="utf-8")       # the spec first
        self.assertFalse(bundle.bundle(spec, out)[1]["check"]["pass"])
        spec.write_text(plain, encoding="utf-8")
        script.write_text(script.read_text(encoding="utf-8") + "\n# 3\n", encoding="utf-8")
        _, third = bundle.bundle(spec, out)
        self.assertEqual((third["version"], third["previous"]["version"], third["previous"]["build"]), (3, 2, second["build"]))

    def test_versions_from_before_there_was_a_list(self):
        out = self.tmp / "seed"
        (out / "builds").mkdir(parents=True)
        for age, name in enumerate(("newest", "failed", "middle", "agreed")):
            glb = out / "builds" / f"{name}.glb"
            glb.write_bytes(b"x")
            os.utime(glb, (1e9 - age, 1e9 - age))
        history = {"history": [{"round": 2, "build": "agreed", "accepted": True}, {"round": 1, "build": "lost", "accepted": True}]}
        for broken in (None, "{", '[{"build": "x"}]', "{}"):
            if broken:
                (out / "versions.json").write_text(broken, encoding="utf-8")
            listed = bundle.read_versions(out, history, "failed")
            self.assertEqual([(v["version"], v["build"]) for v in listed], [(1, "lost"), (2, "agreed"), (3, "middle"), (4, "newest")])
        accepted_last = {"history": [{"round": 1, "build": "newest", "accepted": True}]}      # by age, and once
        self.assertEqual([v["build"] for v in bundle.read_versions(out, accepted_last, "failed")], ["agreed", "middle", "newest"])
        rows = bundle.version_rows(listed, history, out / "builds")
        self.assertEqual([(v["round"], v["accepted"], v["glb"]) for v in rows],
                         [(1, True, None), (2, True, "builds/agreed.glb"), (None, False, "builds/middle.glb"), (None, False, "builds/newest.glb")])

    def test_a_bundle_from_before_versions(self):
        spec, out = copy_stool(self.tmp / "old" / "stool"), self.tmp / "old_out"
        bundle.bundle(spec, out)
        (out / "versions.json").unlink()
        old = json.loads((out / "model.json").read_text(encoding="utf-8"))
        del old["version"]
        (out / "model.json").write_text(json.dumps(old), encoding="utf-8")
        script = spec.parent / "stool.sculta"
        script.write_text(script.read_text(encoding="utf-8") + "\n# a\n", encoding="utf-8")
        _, d = bundle.bundle(spec, out)
        self.assertEqual((d["version"], d["previous"]["version"], len(d["versions"])), (2, 1, 2))

    def test_bad_spec_refused(self):
        bad = self.tmp / "bad" / "stool"
        spec = copy_stool(bad)
        spec.write_text(spec.read_text(encoding="utf-8").replace("parts: leg_1 leg_2 leg_3", "parts: leg_1 leg_9"), encoding="utf-8")
        with self.assertRaises(ValueError):
            bundle.bundle(spec, self.tmp / "bad_out")

    @unittest.skipUnless(HAVE_NODE, "needs node")
    def test_draws_only_changes_and_drops_shadows_when_slow(self):
        proc = run_node(ROOT / "studio" / "tests" / "draw.mjs", timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(last_json(proc), {
            "first": True, "again": False, "camera": True, "refreshAfterCamera": 1, "material": True,
            "refreshAfterMaterial": 2, "tiny": False, "cleared": True,
            "fast": [True, 0], "uneven": [1, True, 0], "slow": [False, 1], "redrawnAtSwitch": 1, "nowAndThen": [True, 0]})

    @unittest.skipUnless(HAVE_BROWSER, "needs node, studio/node_modules and Chrome")
    def test_viewer_in_browser(self):
        handler = functools.partial(bundle.ViewerHandler, directory=str(self.tmp))
        server = bundle.LocalServer(("127.0.0.1", 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            port = server.server_address[1]
            proc = run_node(E2E, f"http://127.0.0.1:{port}/a/", f"http://127.0.0.1:{port}/b/", timeout=600)
        finally:
            server.shutdown()
            server.server_close()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        r = last_json(proc)
        self.assertEqual(r["errors"], [])
        self.assertEqual((r["title"], r["version"]), ("Low stool", "Version 1"))
        self.assertTrue(r["check"].startswith("Checked"), r["check"])
        self.assertEqual(r["parts"], ["leg_1", "leg_2", "leg_3", "seat"])
        self.assertIn("Legs", r["sidebar"])
        self.assertEqual(r["picked"], "Seat")
        self.assertEqual(r["lostOnce"], {"left": -1, "tries": None})      # a dropped script: loaded again
        self.assertIn("refresh this page", r["lostAlways"])
        self.assertEqual(r["drawnAtRest"], 0)             # an idle page draws nothing
        self.assertEqual(r["touchedAtRest"], 0)           # nor makes the browser repaint its panels
        self.assertGreater(r["drawnTurning"], 0)
        self.assertTrue(r["turned"])

        m = r["measure"]                      # clicked on the seat's top face, 200 mm apart
        self.assertAlmostEqual(m["a_mm"][2], 300, delta=0.1)
        self.assertAlmostEqual(m["b_mm"][2], 300, delta=0.1)
        self.assertAlmostEqual(m["distance_mm"], 200, delta=1.0)

        self.assertEqual(r["groupTitle"], "Legs")
        self.assertIn("You agreed this size earlier", r["agreedNote"])
        q = r["queued"]                       # everything waits for Send, in order
        self.assertEqual((q["sent"], q["button"]), (0, "Send 3 comments to your assistant"))
        self.assertEqual(q["bubbles"], ["1 · Legs", "2 · Seat", "3 · Seat"])
        self.assertEqual(q["records"], r["records"])
        self.assertEqual(q["after"], [0, q["pins"], True])      # the spots stay marked, once each
        self.assertEqual(q["pins"][-1], "3")
        self.assertEqual({x["version"] for x in r["records"]}, {1})
        self.assertEqual([x["kind"] for x in r["records"]], ["change", "keep", "comment"])
        change, keep, comment = r["records"]
        self.assertEqual((change["group"], change["edit"]), ("legs", {"param": "leg_1.diameter", "from": 28, "to": 32}))
        self.assertEqual(keep["edit"], {"param": "seat.edge_fillet", "from": 0, "to": 0})
        self.assertAlmostEqual(comment["point_mm"][2], 300, delta=0.1)
        self.assertEqual(comment["face"], "top")
        spec = load_spec(STOOL / "spec.yaml")
        locked = json.loads((STOOL / "decisions.json").read_text(encoding="utf-8"))["locked"]
        for rec in r["records"]:
            errors, warnings = check_record(rec, spec, build_id(STOOL / "stool.sculta"), locked)
            self.assertEqual(errors, [], rec)
        self.assertTrue(any(w.startswith("agreed: leg_1.diameter") for w in check_record(change, spec, None, locked)[1]))
        self.assertEqual(r["connection"], "Not connected")
        self.assertIn("Saved on this computer", r["lastReply"])
        self.assertEqual(r["claudeBubbles"], 0)    # Studio's notices are never shown as coming from Claude
        self.assertFalse(r["beforeEnabled"])

        rb = r["rebuilt"]                     # only the three legs changed shape
        self.assertEqual(rb["ghosts"], 3)
        self.assertEqual((rb["version"], rb["versions"]), ("Version 2", ["Version 2 now", "Version 1 agreed"]))      # newest first
        self.assertTrue(rb["beforeEnabled"])
        self.assertEqual(rb["key"], "Blue: the previous version")
        self.assertTrue(rb["keyShown"])
        self.assertAlmostEqual(rb["legNow"], 32, delta=0.2)
        self.assertAlmostEqual(rb["legVersion1"], 28, delta=0.2)
        self.assertIn("looking at version 1", rb["hintVersion1"])
        self.assertIn("Go back to Version 2", rb["heldBack"])
        self.assertEqual((rb["queued"], rb["noteKept"]), (0, "looks good"))
        self.assertAlmostEqual(rb["legBack"], 32, delta=0.2)
        self.assertEqual(rb["gripsOnOld"], 0)
        self.assertTrue(rb["tryBack"])
        self.assertIsNone(rb["raceViewing"])


if __name__ == "__main__":
    unittest.main()
