"""Studio server (milestone M3): comments are checked and saved, Claude's wait/reply see them,
answers come back once, the server only answers this computer, and one full round works in
the browser (studio/tests/loop.e2e.mjs; skipped without node, studio/node_modules or Chrome).
Run: python3 -m unittest discover tests
"""
import base64
import contextlib
import http.client
import io
import json
import os
import sys
import tempfile
import threading
import traceback
import time
import unittest
from unittest import mock
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STOOL = ROOT / "models" / "stool"
sys.path.insert(0, str(ROOT / "studio" / "server"))
sys.path.insert(0, str(ROOT / "studio"))
sys.path.insert(0, str(ROOT / "skill" / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))
import decisions  # noqa: E402
import session  # noqa: E402
import studio  # noqa: E402
from feedback import build_id  # noqa: E402
from support import HAVE_BROWSER, last_json, remove_tree, run_node  # noqa: E402
from test_studio import copy_stool  # noqa: E402

LOOP = ROOT / "studio" / "tests" / "loop.e2e.mjs"
QUEUE = ROOT / "studio" / "tests" / "queue.e2e.mjs"


def record(build, **kw):
    rec = {"schema": "atelier.feedback/1", "model": "stool", "build": build, "round": 3, "kind": "comment",
           "part": "seat", "group": None, "face": "top", "point_mm": [0, 120, 300], "normal": [0, 0, 1],
           "camera": None, "text": "a bit rounder at the edge", "edit": None, "measure": None,
           "screenshot": None, "created": "2026-12-21T00:00:00Z"}
    return {**rec, **kw}


class ServerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.spec = copy_stool(self.tmp / "models" / "stool")
        self.model = studio.Model(self.spec)
        self.build = build_id(self.spec.parent / "stool.sculta")
        # a stand-in bundle: the HTTP side needs only model.json to exist
        self.model.bundle_dir.mkdir(parents=True)
        (self.model.bundle_dir / "model.json").write_text("{}", encoding="utf-8")
        (self.model.bundle_dir / "index.html").write_text("<!DOCTYPE html><title>t</title>", encoding="utf-8")
        self.httpd = studio.StudioServer(self.model, 0)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        remove_tree(self.tmp)

    def req(self, method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {"Host": f"127.0.0.1:{self.port}", **(headers or {})}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            h.setdefault("Content-Type", "application/json")
        c.request(method, path, data, h)
        r = c.getresponse()
        raw = r.read()
        c.close()
        try:
            return r.status, json.loads(raw)
        except json.JSONDecodeError:
            return r.status, raw

    def wait(self, **kw):
        buf = io.StringIO()
        code = studio.wait(self.model, out=buf, **kw)
        return code, buf.getvalue()

    def test_feedback_saved_and_handed_to_claude(self):
        status, body = self.req("POST", "/api/feedback", record(self.build))
        self.assertEqual((status, body["id"]), (200, "r3-01"))
        saved = json.loads((self.spec.parent / "feedback" / "r3-01.json").read_text(encoding="utf-8"))
        self.assertEqual((saved["id"], saved["text"]), ("r3-01", "a bit rounder at the edge"))
        code, text = self.wait(timeout=2)
        self.assertEqual(code, 0)
        self.assertIn("[r3-01] comment on seat, top at (0, 120, 300) mm", text)
        self.assertIn("text: 'a bit rounder at the edge'", text)
        self.assertIn("record: models/stool/feedback/r3-01.json", text)
        self.assertEqual(self.wait(timeout=0.5)[0], 3)          # each thing is handed over once

    def test_a_batch_arrives_together(self):
        jpeg = b"\xff\xd8\xff\xe0" + b"0" * 64
        url = "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()
        recs = [record(self.build, created=f"t{i}", text=f"comment {i}", version=4) for i in range(4)]
        recs[1]["part"] = "leg_9"
        recs[2]["picture"] = url
        status, body = self.req("POST", "/api/batch", {"records": [*recs, "junk", recs[0]]})
        self.assertEqual(status, 200)
        r = body["results"]
        self.assertEqual([x["ok"] for x in r], [True, False, True, True, False, True])
        self.assertEqual([x.get("id") for x in r], ["r3-01", None, "r3-02", "r3-03", None, "r3-01"])
        self.assertTrue(any("leg_9" in e for e in r[1]["errors"]))
        self.assertEqual((r[5]["duplicate"], r[5]["seq"]), (True, 1))
        self.assertEqual((self.spec.parent / "feedback" / "r3-02.jpg").read_bytes(), jpeg)
        self.assertEqual({e["batch"]["of"] for e in session.read("stool", 0, self.tmp)}, {3})
        code, text = self.wait(timeout=2)
        self.assertEqual(code, 0)
        self.assertIn("NEW 3 from Studio (stool), sent together", text)
        self.assertIn("version 4", text)
        self.assertIn("rebuild once", text)
        status, again = self.req("POST", "/api/batch", {"records": [recs[0], recs[2]]})       # a retry
        self.assertTrue(all(x["duplicate"] for x in again["results"]))
        self.assertEqual(self.wait(timeout=0.5)[0], 3)
        for bad in ([], {}, {"records": []}, {"records": "x"}, {"records": [1] * 201}):
            self.assertEqual(self.req("POST", "/api/batch", bad)[0], 400, bad)
        self.assertEqual(self.req("POST", "/api/batch", {"records": [record(self.build, created="t9", text="one")]})[0], 200)
        self.assertNotIn("sent together", self.wait(timeout=2)[1])

    def test_a_batch_may_be_bigger_than_a_comment(self):
        big = {"text": "x" * (9 << 20)}
        for _ in range(5):                       # always answered, never a dropped connection
            self.assertEqual(self.req("POST", "/api/feedback", big)[0], 413)
        self.assertEqual(self.req("POST", "/api/batch", {"records": [{"text": "x" * (45 << 20)}]})[0], 413)
        self.assertEqual(self.req("POST", "/api/batch", {"records": [big]})[1]["results"][0]["ok"], False)

    def test_wait_holds_back_half_a_batch(self):
        def half(n):
            return {"who": "person", "type": "feedback", "id": f"r3-0{n}", "record": record(self.build), "batch": {"id": "b", "of": 2}}
        session.append("stool", half(1), self.tmp)
        self.assertEqual(self.wait(timeout=0.5)[0], 3)
        threading.Timer(0.8, lambda: session.append("stool", half(2), self.tmp)).start()
        self.assertIn("NEW 2 from Studio (stool), sent together", self.wait(timeout=4)[1])
        session.append("stool", {**half(3), "batch": {"id": "lost", "of": 2}}, self.tmp)       # its other half never comes
        with mock.patch.object(studio, "BATCH_SECONDS", 1):
            self.assertIn("NEW 1", self.wait(timeout=4)[1])

    def test_picture_of_the_view_is_saved_beside_the_record(self):
        jpeg = b"\xff\xd8\xff\xe0" + b"0" * 64
        url = "data:image/jpeg;base64," + base64.b64encode(jpeg).decode()
        status, body = self.req("POST", "/api/feedback", {**record(self.build), "picture": url})
        self.assertEqual(status, 200)
        folder = self.spec.parent / "feedback"
        self.assertEqual((folder / "r3-01.jpg").read_bytes(), jpeg)
        saved = json.loads((folder / "r3-01.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["screenshot"], "r3-01.jpg")
        self.assertNotIn("picture", saved)
        _, text = self.wait(timeout=2)
        self.assertIn("picture of their view: models/stool/feedback/r3-01.jpg", text)
        for bad in ("data:image/gif;base64,R0lGOD", "data:image/jpeg;base64,!!!",
                    "data:image/jpeg;base64," + base64.b64encode(b"not a jpeg").decode()):
            self.assertEqual(self.req("POST", "/api/feedback", {**record(self.build), "picture": bad})[0], 400, bad)
        self.assertEqual(sorted(p.name for p in folder.iterdir()), ["r3-01.jpg", "r3-01.json"])

    def test_review_fixes(self):
        (self.model.bundle_dir / ".secret").write_text("no", encoding="utf-8")
        for path in ("/.secret", "/%2Esecret", "/%2esecret"):
            self.assertEqual(self.req("GET", path)[0], 404, path)
        self.assertEqual(self.req("HEAD", "/.secret")[0], 404)
        # a screenshot path can't be smuggled in: only a checked picture sets it
        status, body = self.req("POST", "/api/feedback", {**record(self.build), "screenshot": "/Users/x/.ssh/id_rsa"})
        self.assertEqual(status, 200)
        self.assertIsNone(json.loads((self.spec.parent / "feedback" / "r3-01.json").read_text(encoding="utf-8")).get("screenshot"))
        # the same comment twice is kept once
        status, again = self.req("POST", "/api/feedback", {**record(self.build), "screenshot": None})
        self.assertEqual((status, again["id"], again.get("duplicate")), (200, "r3-01", True))
        self.assertEqual(sorted(p.name for p in (self.spec.parent / "feedback").iterdir()), ["r3-01.json"])
        # malformed answers get a refusal, not a dropped connection
        q = studio.reply(self.model, "OK?", ask=True)
        for bad in ({"to": [q["id"]], "choice": "Yes"}, {"to": q["id"], "choice": {"a": 1}}, ["x"]):
            self.assertEqual(self.req("POST", "/api/answer", bad)[0], 400, bad)
        # the poll says which build the bundle holds
        (self.model.bundle_dir / "model.json").write_text('{"build": "abc123"}', encoding="utf-8")
        self.assertEqual(self.req("GET", "/api/session?since=0")[1]["build"], "abc123")

    def test_change_to_agreed_size_carries_warnings(self):
        rec = record(self.build, kind="change", part="leg_2", face="side", point_mm=[104, -60, 140], normal=[1, 0, 0],
                     edit={"param": "leg_2.diameter", "from": 28, "to": 32}, text="")
        status, body = self.req("POST", "/api/feedback", rec)
        self.assertEqual(status, 200)
        self.assertTrue(any(w.startswith("agreed: leg_1.diameter") for w in body["warnings"]))
        _, text = self.wait(timeout=2)
        self.assertIn("edit: leg_2.diameter 28 -> 32", text)
        self.assertIn("WARN agreed", text)
        self.assertIn("WARN shared", text)

    def test_bad_record_refused_and_not_saved(self):
        status, body = self.req("POST", "/api/feedback", record(self.build, part="leg_9"))
        self.assertEqual(status, 400)
        self.assertTrue(any("leg_9" in e for e in body["errors"]))
        self.assertFalse((self.spec.parent / "feedback").exists())
        self.assertEqual(session.read("stool", 0, self.tmp), [])

    def test_stale_record_is_saved_with_a_warning(self):
        status, body = self.req("POST", "/api/feedback", record("000000000000"))
        self.assertEqual(status, 200)
        self.assertTrue(body["warnings"][0].startswith("stale"))

    def test_question_and_answer(self):
        q = studio.reply(self.model, "Make all three legs 32 mm?", ask=True)
        self.assertEqual(q["options"], ["Yes", "Not now"])
        self.assertEqual(self.req("POST", "/api/answer", {"to": q["id"], "choice": "Maybe"})[0], 400)
        self.assertEqual(self.req("POST", "/api/answer", {"to": "c999", "choice": "Yes"})[0], 400)
        self.assertEqual(self.req("POST", "/api/answer", {"to": q["id"], "choice": "Yes"})[0], 200)
        self.assertEqual(self.req("POST", "/api/answer", {"to": q["id"], "choice": "Not now"})[0], 409)
        with self.assertRaises(ValueError):
            studio.reply(self.model, "Which?", options=["a", "b", "c", "d"])
        with self.assertRaises(ValueError):
            studio.reply(self.model, "Which?", options=["Yes", "Yes"])
        plain = studio.reply(self.model, "Noted.")
        self.assertEqual(self.req("POST", "/api/answer", {"to": plain["id"], "choice": "Yes"})[0], 400)
        code, text = self.wait(timeout=2)
        self.assertEqual(code, 0)
        self.assertIn(f"[answer to {q['id']}] 'Yes'", text)
        self.assertIn("your question: 'Make all three legs 32 mm?'", text)

    def test_a_torn_line_does_not_swallow_the_next_comment(self):
        self.req("POST", "/api/feedback", record(self.build))
        with open(session.folder("stool", self.tmp) / "events.jsonl", "a", encoding="utf-8") as f:
            f.write('{"seq": 2, "who": "per')
        self.assertEqual(self.req("POST", "/api/feedback", record(self.build, text="second"))[0], 200)
        self.assertEqual([(e["seq"], e["record"]["text"]) for e in session.read("stool", 0, self.tmp)],
                         [(1, "a bit rounder at the edge"), (3, "second")])

    def test_a_comment_already_here_is_not_refused_later(self):
        self.req("POST", "/api/feedback", record(self.build))
        self.spec.write_text(self.spec.read_text(encoding="utf-8").replace("seat", "top"), encoding="utf-8")     # its part is gone
        status, body = self.req("POST", "/api/feedback", record(self.build))
        self.assertEqual((status, body.get("duplicate")), (200, True))
        self.assertEqual(self.req("POST", "/api/feedback", record(self.build, text="new"))[0], 400)

    def test_a_batch_that_fails_halfway_leaves_nothing_behind(self):
        batch = {"records": [record(self.build, text=t) for t in ("one", "two", "three")]}
        with mock.patch.object(studio, "save_record", side_effect=self.failing_on(3)):
            self.assertEqual(self.req("POST", "/api/batch", batch)[0], 500)
        self.assertEqual(list((self.spec.parent / "feedback").iterdir()), [])
        self.assertEqual(self.req("POST", "/api/batch", batch)[0], 200)
        self.assertEqual(sorted(p.name for p in (self.spec.parent / "feedback").iterdir()), ["r3-01.json", "r3-02.json", "r3-03.json"])

    @staticmethod
    def failing_on(n, real=studio.save_record):
        calls = []

        def save(*args):
            calls.append(1)
            if len(calls) == n:
                raise OSError("disk full")
            return real(*args)
        return save

    def test_a_model_keeps_its_port(self):
        self.assertEqual(session.home_port("stool", 8765, self.tmp), 8765)
        self.assertEqual(session.home_port("mug", 8765, self.tmp), 8766)
        self.assertEqual([session.home_port(m, 8765, self.tmp) for m in ("mug", "stool")], [8766, 8765])

    def test_session_poll(self):
        studio.reply(self.model, "Hello")
        status, body = self.req("GET", "/api/session?since=0")
        self.assertEqual(status, 200)
        self.assertEqual([e["text"] for e in body["events"]], ["Hello"])
        self.assertEqual(body["state"], "away")
        # a waiting poll returns as soon as something is said
        threading.Timer(0.5, lambda: studio.reply(self.model, "Again")).start()
        t = time.time()
        _, body = self.req("GET", f"/api/session?since=1&wait=1&stamp={body['stamp']}")
        self.assertLess(time.time() - t, 5)
        self.assertEqual([e["text"] for e in body["events"]], ["Again"])

    def test_end_session(self):
        self.assertEqual(self.req("POST", "/api/end", {"model": "mug"})[0], 400)
        self.assertEqual(self.req("POST", "/api/feedback", record(self.build))[0], 200)
        self.assertEqual(self.req("POST", "/api/end", {"model": "stool"}), (200, {"seq": 2}))
        self.assertEqual(self.req("POST", "/api/end", {"model": "stool"}), (200, {"seq": 2}))   # once is enough
        code, text = self.wait(timeout=2)
        self.assertEqual(code, 0)
        self.assertLess(text.index("a bit rounder"), text.index("SESSION ENDED"))   # what they sent comes first
        self.assertIn("Don't wait again", text)
        time.sleep(studio.CLOSE_SECONDS + 1)
        with self.assertRaises(OSError):                        # it stopped answering by itself
            c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=1)
            c.request("GET", "/index.html", headers={"Host": f"127.0.0.1:{self.port}"})
            c.getresponse()

    def test_an_old_end_is_history(self):
        session.append("stool", {"who": "person", "type": "end"}, self.tmp)
        self.assertIsNotNone(session.ended(session.read("stool", 0, self.tmp)))
        session.append("stool", {"who": "studio", "type": "started"}, self.tmp)
        self.assertIsNone(session.ended(session.read("stool", 0, self.tmp)))
        self.assertEqual(self.wait(timeout=0.5)[0], 3)          # nothing new for Claude

    def test_state_follows_wait(self):
        self.assertEqual(session.assistant_state("stool", self.tmp), "away")
        th = threading.Thread(target=self.wait, kwargs={"timeout": 3})
        th.start()
        time.sleep(0.5)
        self.assertEqual(session.assistant_state("stool", self.tmp), "listening")
        self.assertEqual(self.wait(timeout=0.2)[0], 2)          # only one wait at a time
        th.join()
        self.assertEqual(session.assistant_state("stool", self.tmp), "busy")

    def test_only_this_computer(self):
        self.assertEqual(self.req("GET", "/index.html")[0], 200)
        self.assertEqual(self.req("GET", "/index.html", headers={"Host": "example.com"})[0], 403)
        self.assertEqual(self.req("POST", "/api/feedback", record(self.build),
                                  headers={"Origin": "http://example.com"})[0], 403)
        self.assertEqual(self.req("POST", "/api/feedback", record(self.build),
                                  headers={"Content-Type": "text/plain"})[0], 415)
        for _ in range(10):                      # a big refused comment still gets its answer
            self.assertEqual(self.req("POST", "/api/feedback", {"text": "x" * (2 << 20)},
                                      headers={"Content-Type": "text/plain"})[0], 415)
        status, _ = self.req("GET", "/../models/stool/spec.yaml")
        self.assertEqual(status, 404)
        self.assertEqual(self.req("GET", "/api/nothing")[0], 404)


@unittest.skipUnless(HAVE_BROWSER, "needs node, studio/node_modules and Chrome")
class FullRoundTest(unittest.TestCase):
    """The done-when for M3: one full round on the stool without leaving the viewer."""

    def test_round_in_the_browser(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            spec = copy_stool(tmp / "models" / "stool")
            model = studio.Model(spec)
            studio.do_bundle(model)
            ready = threading.Event()
            box = {}

            def started(httpd):
                box["httpd"] = httpd
                ready.set()
            session.append("stool", {"who": "person", "type": "end"}, tmp)      # the last session's end
            session.set_cursor("stool", 1, tmp)
            serving = threading.Thread(target=studio.serve, args=(model, 0, False, started, False, "Claude"), daemon=True)
            serving.start()
            self.assertTrue(ready.wait(10))
            claude = threading.Thread(target=self.play_claude, args=(model, spec, box), daemon=True)
            claude.start()
            port = box["httpd"].server_address[1]
            proc = run_node(LOOP, f"http://127.0.0.1:{port}/", timeout=600)
            box["httpd"].shutdown()
            claude.join(5)
            if os.environ.get("CI"):
                print(f"rebuilt in {box.get('rebuild_seconds', -1):.1f} s with the page open", flush=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            r = last_json(proc)
            self.assertEqual((r["errors"], box.get("errors", [])), ([], []), proc.stderr)      # the page, Claude
            self.assertEqual(r["connection"], "Connected to Claude")
            self.assertEqual(r["queue"]["three"], [["The legs look a bit thin", "a bit rouner", "paint it blue"], "Send 3 comments to Claude"])
            self.assertEqual(r["queue"]["after"], [["The legs look a bit thin", "a bit rounder"], "Send 2 comments to Claude"])
            self.assertEqual(r["youBubbles"], 2)
            self.assertIn("32 mm", r["question"])
            self.assertEqual(r["pills"], ["Yes, all 3", "Not now"])
            self.assertEqual(r["outbox"], 0)
            a = r["after"]
            self.assertNotEqual(a["build"], r["build"])
            self.assertEqual((a["version"], a["draft"]), ("Version 2", ["Seat", "half a thou"]))
            self.assertEqual(a["ghosts"], 3)
            self.assertTrue(a["beforeOn"])
            self.assertTrue(a["check"].startswith("Checked"), a["check"])
            self.assertEqual(a["pills"], 0)
            self.assertEqual(a["chose"], ["You chose “Yes, all 3”"])
            self.assertIn("The legs look a bit thin", a["thread"])        # the thread survives the reload
            self.assertTrue(r["done"].startswith("Done"))
            e = r["end"]                                                  # End session
            self.assertEqual(e["staleEnd"], 0)                            # last time's end doesn't close this one
            self.assertEqual(e["notes"], ["You've typed a note but haven't sent it."])
            self.assertEqual(e["kept"], [False, "half a thought"])
            self.assertFalse(e["quiet"])
            self.assertEqual(e["plain"], ["Keep working", "End session"])
            self.assertEqual(e["queued"], [["1 comment in your queue hasn't been sent to Claude yet."], ["Keep working", "End without sending", "Send and end"]])
            buf = io.StringIO()                                           # Send and end: it came first, then the end
            self.assertEqual(studio.wait(model, timeout=5, out=buf), 0)
            self.assertLess(buf.getvalue().index("'one last thing'"), buf.getvalue().index("SESSION ENDED"))
            self.assertIn("You can close this tab now.", e["page"])
            self.assertTrue(e["serverGone"])
            self.assertTrue(e["stillThere"])
            serving.join(5)
            self.assertFalse(serving.is_alive())
            self.assertIsNone(session.server_info("stool", tmp))
        finally:
            remove_tree(tmp)

    def test_queue_in_the_browser(self):
        """Refusals, pictures too big to send, Agree, a refresh, and ending without sending."""
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(remove_tree, tmp)
        model = studio.Model(copy_stool(tmp / "models" / "stool"))
        studio.do_bundle(model)
        ready, box = threading.Event(), {}
        threading.Thread(target=studio.serve, args=(model, 0, False, lambda h: (box.update(h=h), ready.set()), False, "Claude"),
                         daemon=True).start()
        self.assertTrue(ready.wait(10))
        try:
            proc = run_node(QUEUE, f"http://127.0.0.1:{box['h'].server_address[1]}/", timeout=600)
        finally:
            box["h"].shutdown()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        r = last_json(proc)
        self.assertEqual(r["errors"], [])
        self.assertEqual(r["empty"], ["Send to Claude", True])
        self.assertEqual(r["agree"], {"tag": ["Queued"], "button": 0, "send": "Send 1 comment to Claude", "edit": 0, "back": [1, [], True]})
        self.assertEqual(r["cancelled"], ["rounder please"])
        self.assertEqual(r["emptied"], [1, ["rounder please"]])
        self.assertEqual(r["several"], {
            "three": ["3 parts", ["leg_1", "leg_2", "seat"], 0, False], "two": ["2 parts", ["leg_2", "seat"], 0, False], "one": "Leg 2",
            "newLine": ["same colour\nplease", []],
            "queued": ["", [["same colour\nplease", "leg_2", ["leg_2", "seat"], "comment"]], "1 · Leg 2, Seat"],
            "edited": [["same colour"], 0], "group": ["4 parts", ["leg_1", "leg_2", "leg_3", "seat"]], "plain": "Leg 1"})
        self.assertEqual((r["refused"]["left"], r["refused"]["send"]), (["thinner"], "Send 1 comment to Claude"))
        self.assertIn("wasn't sent", r["refused"]["why"])
        self.assertEqual(r["refused"]["end"], [0, "Send and end", True])
        self.assertEqual(r["tooBig"], {"tries": [2, 0], "left": []})
        self.assertEqual(r["lost"], {"outbox": ["first"], "queue": ["meanwhile"],
                                     "after": {"queue": ["meanwhile, edited", "gone"], "problems": 1}})
        self.assertEqual(r["side"], {"rows": 0, "button": "Expand all", "versions": [True, False, False]})
        self.assertEqual(r["kept"], {"versions": True, "parts": False, "queue": ["keep this one"], "title": "Legs", "size": "length", "to": "280",
                                     "note": "a little lon", "sizeShown": True, "folded": [0, "Expand all"], "expanded": [3, "Collapse all"]})
        self.assertEqual(r["end"]["notes"], ["1 comment in your queue hasn't been sent to Claude yet."])
        self.assertEqual(r["end"]["buttons"], ["Keep working", "End without sending", "Send and end"])
        self.assertIn("1 comment you didn't send is still in this browser", r["end"]["page"])
        self.assertEqual(r["end"]["queue"], ["keep this one"])
        events = [e for e in session.read("stool", 0, tmp) if e["who"] == "person"]
        self.assertEqual([(e["type"], (e.get("record") or {}).get("text")) for e in events],
                         [("feedback", "same colour"), ("feedback", "rounder please"), ("feedback", "one"), ("feedback", "two"), ("feedback", "first"), ("end", None)])
        self.assertIn("comment on 2 parts picked together: leg_2, seat", "\n".join(studio.describe(events[0], {})))
        self.assertTrue(events[1]["record"]["screenshot"])
        self.assertIsNone(events[2]["record"].get("screenshot"))
        self.assertEqual(events[2]["batch"], events[3]["batch"])

    def play_claude(self, model, spec, box):
        errors = box.setdefault("errors", [])
        try:
            buf = io.StringIO()
            if studio.wait(model, timeout=400, out=buf) != 0 or "leg_1.diameter 28 -> 32" not in buf.getvalue() \
                    or "NEW 2 from Studio (stool), sent together" not in buf.getvalue() or "'a bit rounder'" not in buf.getvalue():
                errors.append("wait 1: " + buf.getvalue())
                return
            studio.reply(model, "I can make all three legs 32 mm across, from 28 mm. You agreed 28 mm, so I'm "
                         "checking first.", options=["Yes, all 3", "Not now"], about="r3-01")
            buf = io.StringIO()
            if studio.wait(model, timeout=400, out=buf) != 0 or "'Yes, all 3'" not in buf.getvalue():
                errors.append("wait 2: " + buf.getvalue())
                return
            script = spec.parent / "stool.sculta"
            script.write_text(script.read_text(encoding="utf-8").replace("leg_diameter = 28", "leg_diameter = 32"), encoding="utf-8")
            spec.write_text(spec.read_text(encoding="utf-8").replace("diameter: 28", "diameter: 32"), encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()):
                relocked = decisions.main(["lock", str(spec), "leg_1.diameter", "32", "--change"])
            if relocked != 0:
                errors.append("lock --change refused")
            started = time.monotonic()
            data = studio.rebuild(model)
            box["rebuild_seconds"] = time.monotonic() - started
            if not data["check"]["pass"]:
                errors.append(f"rebuild: {data['check']['problems']}")
            studio.reply(model, "Done. Legs are now 32 mm. Checked: everything still touches, nothing floats.")
        except Exception as e:  # noqa: BLE001 - reported to the test
            errors.append(repr(e) + "\n" + traceback.format_exc())


if __name__ == "__main__":
    unittest.main()
