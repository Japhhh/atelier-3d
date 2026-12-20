"""Studio's live viewing tools (roadmap stage 4) in the browser (studio/tests/live.e2e.mjs; skipped
without node, studio/node_modules or Chrome): Cut slices the model with a section plane, hides
what's on the far side from clicks, fills cut faces and lets them be picked and measured; Size
puts a familiar object beside the model that never counts as a part. Run: python3 -m unittest discover tests
"""
import functools
import http.server
import json
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "studio"))
sys.path.insert(0, str(ROOT / "skill" / "scripts"))
import bundle  # noqa: E402
import check_spec as cs  # noqa: E402
from feedback import build_id, check_record  # noqa: E402
from test_studio import HAVE_BROWSER, copy_stool  # noqa: E402

E2E = ROOT / "studio" / "tests" / "live.e2e.mjs"


def overlaps(a, b):
    """Do two boxes ({min, max} in mm) share any volume?"""
    return all(a["min"][i] < b["max"][i] and b["min"][i] < a["max"][i] for i in range(3))


@unittest.skipUnless(HAVE_BROWSER, "needs node, studio/node_modules and Chrome")
class LiveStudioTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.spec = copy_stool(cls.tmp / "models" / "stool")
        cls.out, cls.data = bundle.bundle(cls.spec, cls.tmp / "a")
        handler = functools.partial(bundle.ViewerHandler, directory=str(cls.out))
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            proc = subprocess.run(["node", str(E2E), f"http://127.0.0.1:{server.server_address[1]}/"],
                                  capture_output=True, text=True, timeout=180, cwd=ROOT / "studio")
        finally:
            server.shutdown()
            server.server_close()
        cls.proc = proc
        cls.r = json.loads(proc.stdout.strip().splitlines()[-1]) if proc.stdout.strip() else {}

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def test_ran_cleanly(self):
        self.assertEqual(self.proc.returncode, 0, self.proc.stderr)
        # the viewer's api/session poll gets 404s from this read-only preview server: expected
        self.assertEqual([e for e in self.r["errors"] if "404" not in e], [])
        self.assertEqual(self.r["model"], {"min": [-150, -150, 0], "max": [150, 150, 300]})
        self.assertEqual(self.r["before"]["seat"], "seat")

    def test_cut_on(self):
        c = self.r["cutOn"]
        self.assertTrue(c["barShown"] and c["btnOn"])
        self.assertEqual((c["state"]["axis"], c["state"]["caps"], c["state"]["clipped"]), ("z", 4, True))
        self.assertEqual(c["label"], "Cut at 150 mm up")        # starts half way up
        self.assertEqual((c["at"], c["label150"]), (150, "Cut at 150 mm up"))

    def test_cut_hides_what_is_above(self):
        a = self.r["above"]
        self.assertNotEqual(a["under"]["part"], "seat")         # the seat is cut away: nothing to pick there
        self.assertEqual(a["title"], "Leg 2")                    # so the click changed nothing
        for leg, hit in self.r["below"].items():                 # below the cut, picking still works
            self.assertEqual((hit["part"], hit["cutFace"]), (leg, False), leg)

    def test_cut_faces_pick_and_measure(self):
        f = self.r["face"]
        for leg in ("leg_1", "leg_2", "leg_3"):
            self.assertEqual((f[leg]["part"], f[leg]["cutFace"]), (leg, True), leg)
        self.assertEqual(f["title"], "Leg 1")
        self.assertIn("the cut face, 150 mm up", f["where"])
        m = f["measure"]                                        # both ends on the cut face
        self.assertAlmostEqual(m["distance_mm"], 20, delta=0.5)
        self.assertAlmostEqual(m["a_mm"][2], 150, delta=0.1)
        self.assertAlmostEqual(m["b_mm"][2], 150, delta=0.1)
        # a comment on the cut face is an ordinary record on that part, at the cut
        (rec,) = self.r["records"]
        self.assertEqual((rec["kind"], rec["part"], rec["face"], rec["normal"]), ("comment", "leg_1", "top", [0, 0, 1]))
        self.assertAlmostEqual(rec["point_mm"][2], 150, delta=0.1)
        spec = cs.load_spec(self.spec)
        self.assertEqual(check_record(rec, spec, build_id(self.spec.parent / "stool.sculta"))[0], [])

    def test_cut_directions(self):
        d = self.r["dirs"]
        self.assertEqual(d, {"x": "Cut 150 mm from the left", "x100": "Cut 100 mm from the left",
                             "y": "Cut 150 mm from the front", "flip": True, "z": "Cut at 150 mm up"})

    def test_cut_off_restores(self):
        self.assertEqual(self.r["cutOff"], {"state": None, "clipped": False, "barShown": False, "seat": "seat"})

    def test_size_reference(self):
        ref, model = self.r["ref"], self.r["model"]
        first = ref["first"]
        self.assertEqual((first["kind"], first["defaultKind"], first["label"]), ("hand", "hand", "A hand, 19 cm"))
        self.assertTrue(first["barShown"] and first["labelShown"])
        self.assertEqual(ref["titleAfterClick"], "Leg 3")       # clicking it selects nothing
        self.assertIsNone(ref["measure"])                       # nor measures it
        sizes = {"coin": ("A coin, 2.4 cm across", (24, 24, 2)), "phone": ("A phone, 15 cm", (72, 150, 8)),
                 "hand": ("A hand, 19 cm", (None, 190, None)), "paper": ("A4 paper, 21 × 30 cm", (210, 297, 0.6)),
                 "person": ("A person, 1.75 m tall", (None, None, 1750))}
        for kind, (label, size) in sizes.items():
            k = ref["kinds"][kind]
            self.assertEqual((k["kind"], k["label"], k["labels"]), (kind, label, 1), kind)
            box = k["box"]
            got = [box["max"][i] - box["min"][i] for i in range(3)]
            for i, want in enumerate(size):
                if want is not None:
                    self.assertAlmostEqual(got[i], want, delta=max(1.5, want * 0.02), msg=(kind, i, got))
            self.assertFalse(overlaps(box, model), kind)           # beside the model, not in it
            self.assertGreater(box["min"][0], model["max"][0], kind)
            self.assertAlmostEqual(box["min"][2], 0, delta=0.1, msg=kind)   # standing on the floor
            self.assertTrue(k["under"]["onRef"], kind)              # the click went through it...
            self.assertIsNone(k["under"]["part"], kind)             # ...and found no part
        self.assertEqual(self.r["refOff"], {"state": None, "labels": 0, "barShown": False})


if __name__ == "__main__":
    unittest.main()
