"""The conversation between a person in Atelier Studio and Claude, kept as files.

Everything goes through exports/<model>/session/ (git-ignored), so the server, `wait` and
`reply` can each run on their own, and nothing is lost when one of them isn't running:

  events.jsonl   one JSON event per line, numbered by `seq` (1, 2, ...). Never rewritten.
  claude.cursor  the last seq that `wait` handed to Claude
  waiting        the pid of the running `wait` (locked while it runs)
  last_wait      when the last `wait` ended, so Studio can say whether Claude is around
  server.json    {"port", "pid"} of the running server

Events:
  {"who": "person", "type": "feedback", "id": "r3-01", "file": ..., "record": {...}, "warnings": [...]}
  {"who": "person", "type": "answer", "to": "c7", "choice": "Yes"}
  {"who": "claude", "type": "reply", "id": "c7", "text": ..., "options": ["Yes", "Not now"], "about": "r3-01"}
  {"who": "person", "type": "end"}                       (pressed End session; the server then stops)
  {"who": "studio", "type": "started"}                   (a server started: an earlier end is history)
  {"who": "studio", "type": "rebuilt", "build": ..., "round": ..., "check": {"pass": ..., "problems": [...]}}
Each also carries "seq" and "at" (UTC, ISO 8601).
"""
import fcntl
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
BUSY_SECONDS = 15 * 60        # after a wait ends, Claude counts as "here" this long (it's working)


def folder(model, root=ROOT):
    d = Path(root) / "exports" / model / "session"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def append(model, event, root=ROOT):
    """Add one event; returns it with its seq. Safe across processes."""
    path = folder(model, root) / "events.jsonl"
    with open(path, "a+", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            f.seek(0)
            seq = sum(1 for line in f if line.strip()) + 1
            event = {"seq": seq, "at": _now(), **event}
            if event.get("type") == "reply":
                event.setdefault("id", f"c{seq}")
            f.write(json.dumps(event, ensure_ascii=False) + "\n")
            f.flush()
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)
    return event


def read(model, since=0, root=ROOT):
    path = folder(model, root) / "events.jsonl"
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            try:
                e = json.loads(line)
            except json.JSONDecodeError:
                continue                     # a line still being written
            if e.get("seq", 0) > since:
                out.append(e)
    return out


def size(model, root=ROOT):
    path = folder(model, root) / "events.jsonl"
    return path.stat().st_size if path.exists() else 0


def cursor(model, root=ROOT):
    p = folder(model, root) / "claude.cursor"
    try:
        return int(p.read_text().strip() or 0)
    except (OSError, ValueError):
        return 0


def set_cursor(model, seq, root=ROOT):
    p = folder(model, root) / "claude.cursor"
    tmp = p.with_suffix(".tmp")
    tmp.write_text(str(seq))
    tmp.replace(p)


def _alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def waiting_pid(model, root=ROOT):
    p = folder(model, root) / "waiting"
    try:
        pid = int(p.read_text().strip())
    except (OSError, ValueError):
        return None
    return pid if _alive(pid) else None


def claude_state(model, root=ROOT):
    """'listening' (a wait is running), 'busy' (one ended recently) or 'away'."""
    if waiting_pid(model, root):
        return "listening"
    try:
        last = float((folder(model, root) / "last_wait").read_text())
    except (OSError, ValueError):
        return "away"
    return "busy" if time.time() - last < BUSY_SECONDS else "away"


def mark_wait_ended(model, root=ROOT):
    (folder(model, root) / "last_wait").write_text(str(time.time()))


def replies(events):
    return {e["id"]: e for e in events if e.get("type") == "reply"}


def answered(events):
    return {e["to"] for e in events if e.get("type") == "answer"}


def ended(events):
    """The end event if the person ended the session and Studio hasn't been started since."""
    last = next((e for e in reversed(events) if e.get("type") in ("end", "started")), None)
    return last if last and last["type"] == "end" else None


def server_info(model, root=ROOT):
    try:
        info = json.loads((folder(model, root) / "server.json").read_text())
    except (OSError, ValueError):
        return None
    return info if isinstance(info, dict) and _alive(int(info.get("pid", 0))) else None
