#!/usr/bin/env python3
"""Atelier Studio server (milestone M3): the person's comments reach the AI assistant, and its
answers reach the person, without leaving the viewer.

Usage (<model> is a model name under models/, or the path to its spec.yaml):
  studio.py serve   <model> [--port N] [--no-open] [--as NAME]   bundle the model, serve Studio, open it
  studio.py wait    <model> [--timeout S] [--json] [--as NAME]   block until the person sends something
  studio.py reply   <model> "text" [--ask] [--option LABEL ...] [--about ID]
  studio.py rebuild <model>                          rebuild the bundle; open viewers reload
  studio.py away    <model>                          stopped listening: Studio says so at once
  studio.py status  <model>

The assistant runs `serve` once, then `wait` in the background (or, if nothing wakes it when a
background command ends, `wait --timeout` again and again: see AGENTS.md). `wait` prints what arrived (comments,
size changes, agreed sizes, answers to its questions, and End session) and exits; the assistant handles it,
answers with `reply` (with --ask to show Yes / Not now buttons, or --option for each button),
and runs `wait` again. Nothing is edited until the person answers yes.

--as is what Studio calls the assistant ("Send to Codex"). Claude Code is recognised by itself;
without a name Studio says "your assistant".

Exit codes: wait 0 something arrived, 3 timed out, 2 error (another wait is running).
            rebuild 0 check passed, 1 check failed, 2 error. Others 0 ok, 2 error.

When the person presses End session, the server stops by itself and `wait` prints SESSION ENDED:
don't wait again.

Safety: listens on 127.0.0.1 only and refuses other Host or Origin headers; serves only the
bundle folder; writes only into models/<model>/feedback/ and exports/<model>/session/.
Everything said is kept in exports/<model>/session/events.jsonl (see session.py).
"""
import argparse
import base64
import binascii
import http.server
import json
import os
import re
import signal
import sys
import threading
import time
import webbrowser
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(ROOT / "skill" / "scripts"))
import bundle  # noqa: E402
import session  # noqa: E402
from check_spec import load_spec  # noqa: E402
from feedback import build_id, check_record, save_record  # noqa: E402
from portable import WINDOWS, lock as lock_file, unlock, utf8_output  # noqa: E402

MAX_BODY = 8 << 20                  # a comment with its picture of the view
MAX_PICTURE = 5 << 20
PICTURE_TYPES = {"image/jpeg": (".jpg", b"\xff\xd8\xff"), "image/png": (".png", b"\x89PNG\r\n\x1a\n")}
POLL_SECONDS = 25
CLOSE_SECONDS = 1.5                 # after End session: time for other open tabs to hear it
DEFAULT_OPTIONS = ["Yes", "Not now"]
PYTHON = "python" if WINDOWS else "python3"


# ---------- models ----------
class Model:
    """Where one model's files are. root is the project folder (tests use a temporary one)."""

    def __init__(self, arg):
        p = Path(arg)
        spec = p if p.suffix in (".yaml", ".yml") else ROOT / "models" / str(arg) / "spec.yaml"
        if not spec.is_file():
            raise ValueError(f"no spec at {spec}")
        self.spec = spec.resolve()
        self.dir = self.spec.parent
        self.root = self.dir.parent.parent
        self.name = load_spec(self.spec).get("name") or self.dir.name
        self.bundle_dir = self.root / "exports" / self.name / "studio"

    def context(self):
        """(spec, current build id, locked values), read fresh: the assistant edits these between requests."""
        spec = load_spec(self.spec)
        script = self.dir / f"{self.name}.sculta"
        dec = self.dir / "decisions.json"
        locked = json.loads(dec.read_text(encoding="utf-8")).get("locked", {}) if dec.exists() else {}
        return spec, (build_id(script) if script.exists() else None), locked

    def build(self):
        """The build id the bundle's model.json describes (what a fresh page would load)."""
        try:
            return json.loads((self.bundle_dir / "model.json").read_text(encoding="utf-8")).get("build")
        except (OSError, ValueError):
            return None

    def stamp(self):
        try:
            return str((self.bundle_dir / "model.json").stat().st_mtime_ns)
        except OSError:
            return ""


def do_bundle(model):
    out, data = bundle.bundle(model.spec, model.bundle_dir)
    return out, data


# ---------- HTTP ----------
class Handler(http.server.SimpleHTTPRequestHandler):
    server_version = "AtelierStudio/1"
    extensions_map = bundle.FILE_TYPES

    def __init__(self, request, client_address, server):
        super().__init__(request, client_address, server, directory=str(server.model.bundle_dir))

    def log_message(self, *args):
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        super().end_headers()

    def _allowed(self):
        port = self.server.server_address[1]
        hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        if self.headers.get("Host") not in hosts:
            return False
        origin = self.headers.get("Origin")
        return origin is None or origin in {f"http://{h}" for h in hosts}

    def _json(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if not self._allowed():
            return self._json(403, {"error": "Studio only answers this computer"})
        url = urlparse(self.path)
        if url.path == "/api/session":
            q = parse_qs(url.query)
            try:
                since = int(q.get("since", ["0"])[0])
            except ValueError:
                since = 0
            return self._json(200, self.server.poll(since, q.get("stamp", [""])[0], q.get("wait", ["0"])[0] == "1"))
        if url.path.startswith("/api/") or self._hidden(url.path):
            return self._json(404, {"error": "unknown"})
        return super().do_GET()

    def do_HEAD(self):
        if not self._allowed():
            return self._json(403, {"error": "Studio only answers this computer"})
        if self._hidden(urlparse(self.path).path):
            return self._json(404, {"error": "unknown"})
        return super().do_HEAD()

    @staticmethod
    def _hidden(path):
        """Dot-files and dot-folders are never served, however the path is spelled, nor are Windows'
        device names (opening CON would hang)."""
        return any(seg.startswith(".") or re.fullmatch(r"(?i)(con|prn|aux|nul|conin\$|conout\$|(com|lpt)[0-9¹²³])\s*([.:].*)?", seg) for seg in unquote(path).replace("\\", "/").split("/") if seg)

    def do_POST(self):
        if not self._allowed():
            bundle.discard_body(self, MAX_BODY)
            return self._json(403, {"error": "Studio only answers this computer"})
        if not (self.headers.get("Content-Type") or "").startswith("application/json"):
            bundle.discard_body(self, MAX_BODY)
            return self._json(415, {"error": "send JSON"})
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if not 0 < length <= MAX_BODY:
            bundle.discard_body(self, MAX_BODY)
            return self._json(413, {"error": "too large or empty"})
        try:
            body = json.loads(self.rfile.read(length))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return self._json(400, {"error": "not JSON"})
        route = urlparse(self.path).path
        handlers = {"/api/feedback": self.server.feedback, "/api/answer": self.server.answer,
                    "/api/end": self.server.end}
        if route not in handlers:
            return self._json(404, {"error": "unknown"})
        try:
            return self._json(*handlers[route](body))
        except Exception as e:  # noqa: BLE001 - always answer, never drop the connection
            self.log_error("%s failed: %r", route, e)
            return self._json(500, {"error": "Studio had a problem with that. Try again."})


class StudioServer(bundle.LocalServer):
    daemon_threads = True

    def __init__(self, model, port=0):
        self.model = model
        self.lock = threading.Lock()
        super().__init__(("127.0.0.1", port), Handler)

    def poll(self, since, stamp, wait):
        """Events after `since`; with wait, hold the request until there are some, the
        bundle changes, or POLL_SECONDS pass."""
        m = self.model
        end = time.time() + (POLL_SECONDS if wait else 0)
        first = None
        while True:
            events = session.read(m.name, since, m.root)
            current = m.stamp()
            seen = (session.assistant_state(m.name, m.root), session.cursor(m.name, m.root), session.assistant(m.name, m.root))
            first = first or seen
            if events or (stamp and current and current != stamp) or seen != first or time.time() >= end:
                break
            time.sleep(0.25)
        return {"events": events, "stamp": current, "build": m.build(), "state": seen[0],
                "delivered": seen[1], "assistant": seen[2]}

    def feedback(self, rec):
        """Check and save one record. The viewer may add picture: a data: URL (JPEG or PNG) of
        what the person saw; it's saved beside the record (git-ignored) as its screenshot."""
        m = self.model
        if not isinstance(rec, dict):
            return 400, {"error": "not a record"}
        rec = dict(rec)
        rec.pop("screenshot", None)          # only ever set from a checked picture, below
        picture, err = self._picture(rec.pop("picture", None))
        if err:
            return 400, {"error": err}
        spec, current, locked = m.context()
        errors, warnings = check_record(rec, spec, current, locked)
        if errors:
            return 400, {"error": "This comment doesn't match the model as it is now.", "errors": errors}
        with self.lock:
            # the same comment sent twice (two tabs flushing, a retry after a lost reply) is kept once
            for e in session.read(m.name, 0, m.root):
                if e.get("type") == "feedback" and rec.get("created") and \
                        (e.get("record") or {}).get("created") == rec.get("created") and \
                        (e.get("record") or {}).get("text") == rec.get("text"):
                    return 200, {"id": e["id"], "seq": e["seq"], "warnings": e.get("warnings", []), "duplicate": True}
            rid, path = save_record(m.dir, rec)
            if picture:
                ext, data = picture
                (path.parent / f"{rid}{ext}").write_bytes(data)
                rec["screenshot"] = f"{rid}{ext}"
                path.write_text(json.dumps({**rec, "id": rid}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            event = session.append(m.name, {"who": "person", "type": "feedback", "id": rid,
                                             "file": path.relative_to(m.root).as_posix(), "record": {**rec, "id": rid},
                                             "warnings": warnings}, m.root)
        return 200, {"id": rid, "seq": event["seq"], "warnings": warnings}

    @staticmethod
    def _picture(url):
        if url is None:
            return None, None
        head, sep, b64 = str(url).partition(",")
        kind = head[5:].split(";")[0] if head.startswith("data:") and head.endswith(";base64") else None
        if not sep or kind not in PICTURE_TYPES:
            return None, "the picture must be a JPEG or PNG data: URL"
        try:
            data = base64.b64decode(b64, validate=True)
        except (binascii.Error, ValueError):
            return None, "the picture isn't valid base64"
        ext, magic = PICTURE_TYPES[kind]
        if not data.startswith(magic) or len(data) > MAX_PICTURE:
            return None, "the picture isn't a JPEG or PNG under 5 MB"
        return (ext, data), None

    def answer(self, body):
        m = self.model
        if not isinstance(body, dict):
            return 400, {"error": "not an answer"}
        to, choice = body.get("to"), body.get("choice")
        if not isinstance(to, str) or not isinstance(choice, str):
            return 400, {"error": "not an answer"}
        with self.lock:
            events = session.read(m.name, 0, m.root)
            reply = session.replies(events).get(to)
            if not reply or not reply.get("options"):
                return 400, {"error": "That question isn't open."}
            if choice not in reply["options"]:
                return 400, {"error": "That isn't one of the answers."}
            if to in session.answered(events):
                return 409, {"error": "Already answered."}
            event = session.append(m.name, {"who": "person", "type": "answer", "to": to, "choice": choice}, m.root)
        return 200, {"seq": event["seq"]}


    def end(self, body):
        """The person is done: note it for the assistant, let open pages hear it, then stop serving."""
        m = self.model
        if not isinstance(body, dict) or body.get("model") != m.name:
            return 400, {"error": "not this session"}
        with self.lock:
            event = session.ended(session.read(m.name, 0, m.root))
            if not event:
                event = session.append(m.name, {"who": "person", "type": "end"}, m.root)
                closing = threading.Timer(CLOSE_SECONDS, self.shutdown)
                closing.daemon = True
                closing.start()
        return 200, {"seq": event["seq"]}


def serve(model, port=8765, open_browser=True, ready=None, build=True, assistant=None):
    """Bundle (unless build is False), then serve until interrupted.
    ready(server) is called once it listens (tests use it to learn the port)."""
    if build:
        _, data = do_bundle(model)
        check = data["check"]
        print(f"{'PASS' if check['pass'] else 'FAIL'} {model.name}: build {data['build']}, round {data['round']}")
        for p in check["problems"]:
            print(f"  - {p}")
    httpd = bundle.on_free_port(lambda p: StudioServer(model, p), port)
    real = httpd.server_address[1]
    info = session.folder(model.name, model.root) / "server.json"
    info.write_text(json.dumps({"port": real, "pid": os.getpid()}), encoding="utf-8")
    session.clear_stale_wait(model.name, model.root)
    if assistant or not session.waiting_pid(model.name, model.root):     # no name: don't rename who's listening
        session.set_assistant(model.name, assistant, model.root)
    session.append(model.name, {"who": "studio", "type": "started"}, model.root)
    url = f"http://127.0.0.1:{real}/"
    print(f"Studio for {model.name}: {url}  (Ctrl+C to stop)", flush=True)
    if open_browser:
        webbrowser.open(url)
    if ready:
        ready(httpd)
    try:
        httpd.serve_forever()
        print(f"Studio for {model.name} closed", flush=True)
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
        try:
            if json.loads(info.read_text(encoding="utf-8")).get("pid") == os.getpid():
                info.unlink()
        except (OSError, ValueError):
            pass


# ---------- the assistant's side ----------
def own_name(given=None):
    """What to call the assistant running this: what it says (--as), or Claude inside Claude Code."""
    return session.check_name(given) or ("Claude" if os.environ.get("CLAUDECODE") else None)


def _fmt_point(p):
    return "(" + ", ".join(f"{v:g}" for v in p) + ") mm" if p else ""


def describe(event, replies):
    """One event as the assistant should read it: precise names and numbers."""
    if event.get("type") == "answer":
        q = replies.get(event["to"], {})
        return [f"[answer to {event['to']}] {event['choice']!r}",
                f"  your question: {q.get('text', '?')!r}"]
    if event.get("type") == "end":
        return ["SESSION ENDED: the person pressed End session, and Studio is closing by itself"]
    if event.get("type") != "feedback":
        return []
    r = event.get("record", {})
    where = r.get("part") or "?"
    if r.get("group"):
        where += f" (picked the group {r['group']})"
    head = f"[{event['id']}] {r.get('kind')} on {where}"
    if r.get("face"):
        head += f", {r['face']} at {_fmt_point(r.get('point_mm'))}"
    lines = [head + f" · build {r.get('build')} round {r.get('round')}"]
    if isinstance(r.get("cut"), dict):
        c = r["cut"]
        lines.append(f"  on a cut face: Studio's Cut ({str(c.get('axis')).replace('_', ' ')} at {c.get('at_mm')} mm) "
                     "showed the inside of the part; the point is inside it, not on its surface")
    if r.get("edit"):
        e = r["edit"]
        lines.append(f"  edit: {e.get('param')} {e.get('from')} -> {e.get('to')}")
    if r.get("measure"):
        mm = r["measure"]
        lines.append(f"  measured {mm.get('distance_mm')} mm from {_fmt_point(mm.get('a_mm'))} to {_fmt_point(mm.get('b_mm'))}")
    if r.get("compare"):
        c = r["compare"]
        how = "side by side" if c.get("mode") == "side" else f"faded over the model at {round(100 * (c.get('opacity') or 0))}%"
        lines.append(f"  comparing with the photo ({how})")
    if r.get("live"):
        lv = r["live"]
        lines.append("  tried live: " + ", ".join(f"{k} = {v:g}" for k, v in lv.get("settings", {}).items())
                     + " (script settings)")
        for c in lv.get("changes", []):
            lines.append(f"    which changes {c['param']} {c['from']:g} -> {c['to']:g}")
        if lv.get("drag"):
            d = lv["drag"]
            axis = "z" if d["face"] in ("top", "bottom") else "x" if d["face"] in ("left", "right") else "y"
            lines.append(f"    by dragging {d['part']}'s {d['face']} face from {axis} = {d['from_mm']:g} to {d['to_mm']:g} mm")
    if r.get("photo_point"):
        u, v = r["photo_point"]
        lines.append(f"  photo point: {100 * u:.1f}% across, {100 * v:.1f}% down (from the photo's top-left corner)")
    if (r.get("text") or "").strip():
        lines.append(f"  text: {r['text'].strip()!r}")
    lines += [f"  WARN {w}" for w in event.get("warnings", [])]
    lines.append(f"  record: {event.get('file')}")
    if isinstance(r.get("screenshot"), str) and re.fullmatch(r"r\d+-\d+\.(jpg|png)", r["screenshot"]) and event.get("file"):
        lines.append(f"  picture of their view: {(Path(event['file']).parent / r['screenshot']).as_posix()} (look at it)")
    return lines


def wait(model, timeout=None, as_json=False, out=sys.stdout, assistant=None):
    name, root = model.name, model.root
    lock_path = session.folder(name, root) / "waiting"
    lock = open(lock_path, "a+", encoding="utf-8")
    try:
        lock_file(lock, block=False)
    except BlockingIOError:
        print(f"ERROR another wait is already running (pid {session.waiting_pid(name, root)})", file=out)
        lock.close()
        return 2
    if assistant:                              # without one, keep what serve was told
        session.set_assistant(name, assistant, root)
    lock.seek(0)
    lock.truncate()
    lock.write(str(os.getpid()))
    lock.flush()

    def stop(*_):
        raise KeyboardInterrupt
    old = signal.signal(signal.SIGTERM, stop) if threading.current_thread() is threading.main_thread() else None
    try:
        end = time.time() + timeout if timeout else None
        while True:
            since = session.cursor(name, root)
            everything = session.read(name, 0, root)
            events = [e for e in everything if e["seq"] > since]
            over = session.ended(everything)
            # an End session from before Studio was last started is history, not news
            mine = [e for e in events if e.get("who") == "person" and (e["type"] != "end" or over)]
            if mine:
                break
            if events:                         # only the assistant's or Studio's own lines: skip past them
                session.set_cursor(name, events[-1]["seq"], root)
            if end and time.time() >= end:
                print("TIMEOUT nothing new from Studio; run wait again", file=out)
                return 3
            time.sleep(0.4)
        replies = session.replies(everything)
        if as_json:
            print(json.dumps(mine, ensure_ascii=False, indent=2), file=out)
        else:
            print(f"NEW {len(mine)} from Studio ({name})", file=out)
            for e in mine:
                print("\n".join(describe(e, replies)), file=out)
            if over:
                print("\nFinish what they said yes to, then tell them in the chat, not in Studio. Don't wait again.", file=out)
                session.set_cursor(name, events[-1]["seq"], root)
                return 0
            print(f'\nAnswer in Studio: {PYTHON} studio/server/studio.py reply {name} "..." [--ask]; then wait again'
                  + (f": {PYTHON} studio/server/studio.py wait {name} --timeout {timeout:g}" if timeout else "."), file=out)
        session.set_cursor(name, events[-1]["seq"], root)
        return 0
    except KeyboardInterrupt:
        return 3
    finally:
        session.mark_wait_ended(name, root)
        lock.seek(0)
        lock.truncate()
        unlock(lock)
        lock.close()
        if old is not None:
            signal.signal(signal.SIGTERM, old)


def reply(model, text, ask=False, options=None, about=None):
    text = (text or "").strip()
    if not text:
        raise ValueError("say something")
    opts = list(options or []) or (DEFAULT_OPTIONS if ask else [])
    if len(set(opts)) != len(opts):
        raise ValueError("answer buttons must differ")
    if len(opts) > 3 or any(not o.strip() or len(o) > 32 for o in opts):
        raise ValueError("at most three answer buttons, each 1-32 characters")
    event = {"who": "assistant", "by": session.assistant(model.name, model.root), "type": "reply", "text": text, "options": opts}
    if about:
        event["about"] = about
    return session.append(model.name, event, model.root)


def rebuild(model):
    _, data = do_bundle(model)
    session.append(model.name, {"who": "studio", "type": "rebuilt", "build": data["build"], "round": data["round"],
                                "check": {"pass": data["check"]["pass"], "problems": data["check"]["problems"]}},
                   model.root)
    return data


def status(model):
    name, root = model.name, model.root
    events = session.read(name, 0, root)
    info = session.server_info(name, root)
    open_qs = [e for e in session.replies(events).values() if e.get("options") and e["id"] not in session.answered(events)]
    waiting = [e for e in session.read(name, session.cursor(name, root), root) if e.get("who") == "person"]
    lines = [f"server: {'http://127.0.0.1:%d/' % info['port'] if info else 'not running'}"
             + (" (the person ended the session)" if session.ended(events) else ""),
             f"assistant: {session.assistant_state(name, root)} ({session.assistant(name, root) or 'no name given'})",
             f"not yet read by wait: {len(waiting)}",
             f"open questions: {', '.join(q['id'] for q in open_qs) or 'none'}"]
    return "\n".join(lines)


def main(argv=None):
    utf8_output()
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="command", required=True)
    s = sub.add_parser("serve")
    s.add_argument("model")
    s.add_argument("--port", type=int, default=8765)
    s.add_argument("--no-open", action="store_true")
    w = sub.add_parser("wait")
    w.add_argument("model")
    w.add_argument("--timeout", type=float)
    w.add_argument("--json", action="store_true")
    for c in (s, w):
        c.add_argument("--as", dest="assistant", metavar="NAME", help="what Studio calls you, e.g. Codex")
    r = sub.add_parser("reply")
    r.add_argument("model")
    r.add_argument("text")
    r.add_argument("--ask", action="store_true", help="show Yes / Not now buttons")
    r.add_argument("--option", action="append", help="an answer button (repeat; implies --ask)")
    r.add_argument("--about", help="the comment id this answers, e.g. r3-01")
    for c in ("rebuild", "away", "status"):
        sub.add_parser(c).add_argument("model")
    args = ap.parse_args(argv)
    try:
        model = Model(args.model)
        if args.command == "serve":
            serve(model, args.port, not args.no_open, assistant=own_name(args.assistant))
        elif args.command == "wait":
            known = args.assistant or session.assistant(model.name, model.root)      # what was said beats a guess
            return wait(model, args.timeout, args.json, assistant=own_name(known))
        elif args.command == "reply":
            e = reply(model, args.text, args.ask, args.option, args.about)
            note = f" asking: {' / '.join(e['options'])}" if e["options"] else ""
            print(f"SENT {e['id']}{note}")
            if session.ended(session.read(model.name, 0, model.root)):
                print("NOTE the person has ended the session and won't see this in Studio: tell them in the chat")
        elif args.command == "rebuild":
            data = rebuild(model)
            check = data["check"]
            print(f"{'PASS' if check['pass'] else 'FAIL'} {model.name}: build {data['build']}, round {data['round']}; "
                  "open viewers reload")
            for p in check["problems"]:
                print(f"  - {p}")
            return 0 if check["pass"] else 1
        elif args.command == "away":
            session.mark_away(model.name, model.root)
            print("Studio now shows you as away. What the person sends is kept for the next wait")
        else:
            print(status(model))
    except (OSError, ValueError, RuntimeError) as e:
        print(f"ERROR {e}")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
