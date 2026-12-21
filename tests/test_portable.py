"""portable.py: the parts that differ on Windows, tested by what they do, on whatever system runs this."""
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "skill" / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(ROOT / "studio"))
import portable  # noqa: E402

TRY_LOCK = """
import sys; sys.path.insert(0, sys.argv[1])
import portable
f = open(sys.argv[2], "a+", encoding="utf-8")
try:
    portable.lock(f, block=False); print("got it")
except BlockingIOError:
    print("taken")
"""
APPEND = """
import sys; sys.path.insert(0, sys.argv[1])
import session
for i in range(25):
    session.append("m", {"who": "claude", "type": "note", "text": "a → b"}, sys.argv[2])
"""


def python(code, *args, **kw):
    return subprocess.run([sys.executable, "-c", code, *map(str, args)], capture_output=True, text=True,
                          encoding="utf-8", timeout=60, **kw)


class PortableTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def test_lock_keeps_other_processes_out_but_lets_them_read(self):
        path = self.tmp / "waiting"
        with open(path, "a+", encoding="utf-8") as f:
            portable.lock(f, block=False)
            f.write("1234")
            f.flush()
            self.assertEqual(path.read_text(encoding="utf-8"), "1234")
            self.assertEqual(python(TRY_LOCK, SCRIPTS, path).stdout.strip(), "taken")
            portable.unlock(f)
            self.assertEqual(python(TRY_LOCK, SCRIPTS, path).stdout.strip(), "got it")

    def test_processes_appending_together_lose_nothing(self):
        import json
        procs = [subprocess.Popen([sys.executable, "-c", APPEND, str(ROOT / "studio" / "server"), str(self.tmp)])
                 for _ in range(3)]
        self.assertEqual([p.wait(timeout=60) for p in procs], [0, 0, 0])
        raw = (self.tmp / "exports" / "m" / "session" / "events.jsonl").read_bytes()
        self.assertNotIn(b"\r", raw)
        events = [json.loads(line) for line in raw.decode("utf-8").splitlines()]
        self.assertEqual([e["seq"] for e in events], list(range(1, 76)))
        self.assertEqual({e["text"] for e in events}, {"a → b"})

    def test_pasted_line_separators_arrive(self):
        sys.path.insert(0, str(ROOT / "studio" / "server"))
        import session
        text = "make it\u2028wider\u2029and\x85taller"
        session.append("m", {"who": "person", "type": "feedback", "text": text}, self.tmp)
        self.assertEqual([e["text"] for e in session.read("m", 0, self.tmp)], [text])

    def test_a_killed_waits_pid_is_forgotten_but_a_running_ones_is_kept(self):
        sys.path.insert(0, str(ROOT / "studio" / "server"))
        import session
        waiting = session.folder("m", self.tmp) / "waiting"
        waiting.write_text(str(os.getpid()), encoding="utf-8")
        with open(waiting, "a+", encoding="utf-8") as f:
            portable.lock(f, block=False)
            session.clear_stale_wait("m", self.tmp)
            self.assertEqual(session.waiting_pid("m", self.tmp), os.getpid())
            portable.unlock(f)
        session.clear_stale_wait("m", self.tmp)
        self.assertIsNone(session.waiting_pid("m", self.tmp))

    def test_a_spec_saved_with_a_byte_order_mark_loads(self):
        from check_spec import load_spec
        spec = self.tmp / "spec.yaml"
        spec.write_bytes(b"\xef\xbb\xbf" + (ROOT / "models" / "stool" / "spec.yaml").read_bytes())
        self.assertEqual(load_spec(spec)["name"], "stool")

    def test_alive_leaves_the_process_running(self):
        p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        try:
            self.assertTrue(portable.alive(p.pid))
            time.sleep(0.3)
            self.assertIsNone(p.poll())
        finally:
            p.kill()
            p.wait()
        self.assertFalse(portable.alive(p.pid))
        self.assertTrue(portable.alive(os.getpid()))
        self.assertFalse(portable.alive(0))

    def test_npx_starts(self):
        proc = subprocess.run([*portable.npx(), "--version"], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_output_is_utf8_on_an_old_code_page(self):
        code = "import sys; sys.path.insert(0, sys.argv[1]); import portable; portable.utf8_output(); print('8 → 9 × 2')"
        proc = python(code, SCRIPTS, env={**os.environ, "PYTHONIOENCODING": "cp1252"})
        self.assertEqual(proc.stdout.strip(), "8 → 9 × 2", proc.stderr)

    def test_replace_while_someone_is_reading(self):
        new, old = self.tmp / "new", self.tmp / "old"
        new.write_text("new", encoding="utf-8")
        old.write_text("old", encoding="utf-8")
        reader = open(old, encoding="utf-8")
        timer = threading.Timer(0.2, reader.close)
        timer.start()
        portable.replace(new, old)
        timer.join()
        self.assertEqual(old.read_text(encoding="utf-8"), "new")

    def test_build_id_ignores_line_endings(self):
        from feedback import build_id
        a, b = self.tmp / "a", self.tmp / "b"
        a.write_bytes(b"x = 1\ny = 2\n")
        b.write_bytes(b"x = 1\r\ny = 2\r\n")
        self.assertEqual(build_id(a), build_id(b))

    def test_a_burst_of_connections_is_never_dropped(self):
        """Opening Studio asks for about 14 files at once; a dropped one leaves the page blank."""
        import functools
        import socket
        import bundle
        (self.tmp / "a.js").write_bytes(b"1")
        httpd = bundle.LocalServer(("127.0.0.1", 0), functools.partial(bundle.ViewerHandler, directory=str(self.tmp)))
        socks = []
        try:                                  # all of them before the server gets to answer any
            for _ in range(60):
                socks.append(socket.create_connection(httpd.server_address, timeout=5))
                socks[-1].sendall(b"GET /a.js HTTP/1.0\r\n\r\n")
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            for s in socks:
                self.assertIn(b"200 OK", s.recv(4096))
            httpd.shutdown()
        finally:
            for s in socks:
                s.close()
            httpd.server_close()

    def test_servers_send_scripts_as_javascript_and_never_share_a_port(self):
        import bundle
        import functools
        for name in ("a.js", "a.mjs", "a.wasm"):
            (self.tmp / name).write_bytes(b"1")
        httpd = bundle.LocalServer(("127.0.0.1", 0), functools.partial(bundle.ViewerHandler, directory=str(self.tmp)))
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            port = httpd.server_address[1]
            types = [urllib.request.urlopen(f"http://127.0.0.1:{port}/{n}").headers["Content-Type"]
                     for n in ("a.js", "a.mjs", "a.wasm")]
            self.assertEqual(types, ["text/javascript", "text/javascript", "application/wasm"])
            with self.assertRaises(OSError):
                bundle.LocalServer(("127.0.0.1", port), bundle.ViewerHandler).server_close()
            other = bundle.on_free_port(lambda p: bundle.LocalServer(("127.0.0.1", p), bundle.ViewerHandler), port)
            self.assertNotEqual(other.server_address[1], port)      # taken: the next free one
            other.server_close()
        finally:
            httpd.shutdown()
            httpd.server_close()


if __name__ == "__main__":
    unittest.main()
