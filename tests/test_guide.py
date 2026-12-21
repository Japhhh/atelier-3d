"""The first-run guide: greets somebody new once, moves on when they do each step, survives the reload
after Claude's change, never sends anything or covers what it points at, and comes back with the ? button."""
import functools
import tempfile
import threading
import unittest
from pathlib import Path

from support import HAVE_BROWSER, STUDIO, bundle, last_json, remove_tree, run_node
from test_studio import copy_stool

CLEAR = {"inside": True, "toolbar": False, "target": False}


@unittest.skipUnless(HAVE_BROWSER, "needs node, studio/node_modules and Chrome")
class GuideTest(unittest.TestCase):
    def test_guide(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(remove_tree, tmp)
        out, _ = bundle.bundle(copy_stool(tmp / "models" / "stool"), tmp / "b")
        server = bundle.LocalServer(("127.0.0.1", 0), functools.partial(bundle.ViewerHandler, directory=str(out)))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            proc = run_node(STUDIO / "tests" / "guide.e2e.mjs", f"http://127.0.0.1:{server.server_address[1]}/", timeout=600)
        finally:
            server.shutdown()
            server.server_close()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        r = last_json(proc)
        self.assertEqual(r["errors"], [])
        self.assertEqual(r["first"], [1, CLEAR])
        self.assertEqual(r["nothingPicked"][0], 2)
        self.assertIn("Pick a part", r["nothingPicked"][1])
        self.assertEqual(r["picked"], [2, "Seat", CLEAR])
        self.assertEqual(r["sentNothing"], 0)
        self.assertEqual(r["reloaded"], 2)
        self.assertEqual((r["queued"][0], r["queued"][2]), (3, CLEAR))
        self.assertIn("until you press Send", r["queued"][1])
        self.assertEqual((r["sent"][0], r["sent"][2]), (4, CLEAR))
        self.assertIn("isn't connected right now", r["sent"][1])         # no promises without Claude there
        self.assertEqual(r["updated"], [5, "That's the new version", CLEAR])
        self.assertEqual(r["touchedAtRest"], 0)
        self.assertEqual(r["done"], [None, True, 0])
        self.assertIsNone(r["nextTime"])
        self.assertEqual(r["again"], [1, "guide"])
        self.assertEqual(r["escaped"], [None, "guide-btn"])
        self.assertEqual(r["small"], [[n, CLEAR] for n in (1, 2, 3, 4, 5)])
        self.assertIsNone(r["closed"])
        self.assertEqual(r["connLines"], 1)


if __name__ == "__main__":
    unittest.main()
