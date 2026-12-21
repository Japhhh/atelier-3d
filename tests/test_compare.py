"""Comparing a model with its photo (milestone M4): image_box in the spec, compare records, what
Claude's wait prints for them, and both compare modes in the browser (studio/tests/compare.e2e.mjs;
skipped without node, studio/node_modules or Chrome). The "photo" is a Sculta render of the
stool, made at test time, so no downloaded image is needed. Run: python3 -m unittest discover tests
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
sys.path.insert(0, str(ROOT / "studio" / "server"))
sys.path.insert(0, str(ROOT / "skill" / "scripts"))
import bundle  # noqa: E402
import check_spec as cs  # noqa: E402
import pngbox  # noqa: E402
import studio  # noqa: E402
from feedback import build_id, check_record  # noqa: E402
from test_studio import HAVE_BROWSER, copy_stool  # noqa: E402

E2E = ROOT / "studio" / "tests" / "compare.e2e.mjs"
SOURCES = """sources:
  overall.height: given
  overall.width: given
  overall.depth: given
  seat.diameter: given
  seat.thickness: given
  seat.edge_fillet: given
  leg_1.diameter: given
  leg_1.length: given
  leg_1.inset_from_edge: given
  leg_2.inset_from_edge: given
  leg_3.inset_from_edge: given
"""


def stool_with_photo(dest):
    """A stool spec made "from a photo": its own iso render, with the object's box measured."""
    spec = copy_stool(dest)
    photo = spec.parent / "reference" / "photo.png"
    photo.parent.mkdir()
    subprocess.run([*cs.SCULTA, "eval", "--scene", "--view", "iso", "--size", "800", "--render", str(photo),
                    str(spec.parent / "stool.sculta")], capture_output=True, check=True)
    box = pngbox.object_box(photo)
    spec.write_text(spec.read_text() + "image: reference/photo.png\nimage_kind: straight_photos\nimage_view: iso\n"
                    f"image_box: {{ left: {box['left']}, top: {box['top']}, right: {box['right']}, "
                    f"bottom: {box['bottom']} }}\n" + SOURCES)
    return spec, box


class ImageBoxTest(unittest.TestCase):
    def test_good_and_bad_boxes(self):
        self.assertEqual(cs.check_image_box(None), [])
        self.assertEqual(cs.check_image_box({"left": 0.1, "top": 0.1, "right": 0.9, "bottom": 0.95}), [])
        for bad in ({"left": 0.1, "top": 0.1, "right": 0.9}, {"left": 0.1, "top": 0.1, "right": 1.2, "bottom": 0.9},
                    {"left": 0.8, "top": 0.1, "right": 0.2, "bottom": 0.9}, "0.1 0.1 0.9 0.9"):
            self.assertTrue(cs.check_image_box(bad), bad)

    def test_box_needs_an_image(self):
        spec = {"image_box": {"left": 0.1, "top": 0.1, "right": 0.9, "bottom": 0.9}}
        self.assertTrue(any("only for a spec made from an image" in e for e in cs.check_sources(spec, ".")))


class CompareRecordTest(unittest.TestCase):
    spec = {"name": "mug", "image": "reference/mug.jpg", "parts": {"body": {"shape": "rod", "diameter": 80, "length": 95}}}

    def rec(self, **kw):
        return {"schema": "atelier.feedback/1", "model": "mug", "build": "abc", "round": 1, "kind": "compare",
                "part": None, "text": "handle sits higher in the photo", **kw}

    def test_good(self):
        for extra in ({}, {"compare": {"mode": "side"}, "photo_point": [0.5, 0.25]},
                      {"compare": {"mode": "over", "opacity": 0.5}, "part": "body"}):
            self.assertEqual(check_record(self.rec(**extra), self.spec)[0], [], extra)

    def test_bad(self):
        for extra, words in (({"compare": {"mode": "beside"}}, "compare.mode"),
                             ({"compare": {"mode": "over", "opacity": 2}}, "opacity"),
                             ({"photo_point": [0.5, 1.5]}, "photo_point"),
                             ({"photo_point": [0.5]}, "photo_point"),
                             ({"text": ""}, "needs text")):
            errors = check_record(self.rec(**extra), self.spec)[0]
            self.assertTrue(any(words in e for e in errors), (extra, errors))

    def test_no_photo_nothing_to_compare(self):
        spec = {k: v for k, v in self.spec.items() if k != "image"}
        self.assertTrue(any("nothing to compare" in e for e in check_record(self.rec(), spec)[0]))

    def test_wait_describes_it(self):
        e = {"type": "feedback", "id": "r1-01", "file": "models/mug/feedback/r1-01.json", "warnings": [],
             "record": self.rec(compare={"mode": "over", "opacity": 0.5}, photo_point=[0.42, 0.31])}
        text = "\n".join(studio.describe(e, {}))
        self.assertIn("comparing with the photo (faded over the model at 50%)", text)
        self.assertIn("photo point: 42.0% across, 31.0% down", text)


class CompareStudioTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.spec, cls.box = stool_with_photo(cls.tmp / "models" / "stool")
        cls.out, cls.data = bundle.bundle(cls.spec, cls.tmp / "a")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def test_bundle_carries_the_box(self):
        self.assertTrue(self.data["check"]["pass"], self.data["check"]["problems"])
        self.assertEqual(self.data["image"], {"file": "photo.png", "kind": "straight_photos", "view": "iso", "box": self.box})
        self.assertTrue((self.out / "photo.png").is_file())
        # the measured box is the stool, not the whole picture
        self.assertGreater(self.box["left"], 0.05)
        self.assertLess(self.box["right"], 0.95)

    @unittest.skipUnless(HAVE_BROWSER, "needs node, studio/node_modules and Chrome")
    def test_compare_in_browser(self):
        handler = functools.partial(bundle.ViewerHandler, directory=str(self.out))
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            proc = subprocess.run(["node", str(E2E), f"http://127.0.0.1:{server.server_address[1]}/"],
                                  capture_output=True, text=True, timeout=180, cwd=ROOT / "studio")
        finally:
            server.shutdown()
            server.server_close()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        r = json.loads(proc.stdout.strip().splitlines()[-1])
        # the viewer's api/session poll gets 404s from this read-only preview server: expected
        self.assertEqual([e for e in r["errors"] if "404" not in e], [])
        self.assertTrue(r["photoEnabled"])

        s = r["side"]
        self.assertLessEqual(s["photoRight"], s["half"] + 1)        # the photo stays in the left half
        self.assertEqual(s["title"], "Your photo")
        self.assertFalse(s["segShown"])                             # no part: no Change size
        self.assertIn("50% across, 25% down", s["label"])
        self.assertFalse(s["pinAfterSend"])

        o = r["over"]
        box, sb, rect = self.box, o["fit"]["s"], o["fit"]["r"]
        self.assertAlmostEqual(o["opacity"], 0.5)
        # the photo's object box lands on the model's outline, within a few pixels of its centre
        cx = rect["x"] + (box["left"] + box["right"]) / 2 * rect["w"]
        cy = rect["y"] + (box["top"] + box["bottom"]) / 2 * rect["h"]
        self.assertAlmostEqual(cx, (sb["x0"] + sb["x1"]) / 2, delta=2)
        self.assertAlmostEqual(cy, (sb["y0"] + sb["y1"]) / 2, delta=2)
        self.assertAlmostEqual((box["bottom"] - box["top"]) * rect["h"], sb["y1"] - sb["y0"], delta=0.15 * (sb["y1"] - sb["y0"]))
        wc = o["withCut"]                                       # Cut's bar lifts the view: the photo follows
        self.assertAlmostEqual(wc["r"]["y"] + (box["top"] + box["bottom"]) / 2 * wc["r"]["h"], (wc["s"]["y0"] + wc["s"]["y1"]) / 2, delta=2)
        self.assertAlmostEqual(o["moved"]["x"] - rect["x"], 40, delta=2)
        self.assertAlmostEqual(o["moved"]["y"] - rect["y"], 25, delta=2)
        self.assertAlmostEqual(o["refit"]["x"], rect["x"], delta=1)
        self.assertTrue(o["segShown"])
        self.assertEqual(o["kindLabel"], "Compare")

        self.assertEqual(r["off"], {"sideShown": False, "barShown": False, "title": "Seat", "kindLabel": "Comment"})
        side, over = r["records"]
        self.assertEqual((side["kind"], side["part"], side["compare"]), ("compare", None, {"mode": "side"}))
        for got, want in zip(side["photo_point"], (0.5, 0.25)):     # where it was clicked, to the pixel
            self.assertAlmostEqual(got, want, delta=0.005)
        self.assertEqual((over["kind"], over["part"], over["compare"], over["photo_point"]),
                         ("compare", "seat", {"mode": "over", "opacity": 0.5}, None))
        spec = cs.load_spec(self.spec)
        for rec in r["records"]:
            self.assertEqual(check_record(rec, spec, build_id(self.spec.parent / "stool.sculta"))[0], [], rec)
        self.assertIn("1 · Photo", r["thread"])
        self.assertIn("Compared with the photo, at the spot you pointed to", r["thread"])


class MugPhotoTest(unittest.TestCase):
    """models/mug is measured from a real (public-domain) photo: it passes and Studio gets the photo."""

    def test_mug_bundles_with_its_photo(self):
        with tempfile.TemporaryDirectory() as tmp:
            out, data = bundle.bundle(ROOT / "models" / "mug" / "spec.yaml", Path(tmp) / "mug")
            self.assertTrue(data["check"]["pass"], data["check"]["problems"])
            self.assertEqual((data["image"]["file"], data["image"]["view"]), ("photo.jpg", "front"))
            self.assertEqual(data["image"]["box"], {"left": 0.282, "top": 0.102, "right": 0.922, "bottom": 0.928})
            self.assertTrue((out / "photo.jpg").is_file())


if __name__ == "__main__":
    unittest.main()
