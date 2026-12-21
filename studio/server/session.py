"""The conversation between a person in Atelier Studio and the AI assistant, kept as files.

Everything goes through exports/<model>/session/ (git-ignored), so the server, `wait` and
`reply` can each run on their own, and nothing is lost when one of them isn't running:

  events.jsonl   one JSON event per line, numbered by `seq` (1, 2, ...). Never rewritten.
  claude.cursor  the last seq that `wait` handed over (named before other assistants were supported)
  assistant      what the assistant is called ("Claude", "Codex"); empty when nobody said
  waiting        the pid of the running `wait` (locked while it runs)
  last_wait      when the last `wait` ended, so Studio can say whether the assistant is around
  server.json    {"port", "pid"} of the running server
  port           the port this model's Studio opens on, whenever it's free

Events:
  {"who": "person", "type": "feedback", "id": "r3-01", "file": ..., "record": {...}, "warnings": [...]}
         (sent with others: "batch": {"id": ..., "of": how many events it has})
  {"who": "person", "type": "answer", "to": "c7", "choice": "Yes"}
  {"who": "assistant", "by": "Codex", "type": "reply", "id": "c7", "text": ..., "options": ["Yes", "Not now"], "about": "r3-01"}
         (by: null when it has no name; older sessions say "who": "claude" and have no by)
  {"who": "person", "type": "end"}                       (pressed End session; the server then stops)
  {"who": "studio", "type": "started"}                   (a server started: an earlier end is history)
  {"who": "studio", "type": "rebuilt", "build": ..., "version": ..., "round": ..., "check": {"pass": ..., "problems": [...]}}
Each also carries "seq" and "at" (UTC, ISO 8601).
"""
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT / "skill" / "scripts"))
from portable import alive, lock, read_text, replace, unlock  # noqa: E402

BUSY_SECONDS = 15 * 60        # after a wait ends, the assistant counts as "here" this long (it's working)


def folder(model, root=ROOT):
    d = Path(root) / "exports" / model / "session"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def append(model, event, root=ROOT):
    """Add one event; returns it with its seq. Safe across processes."""
    return append_many(model, [event], root)[0]


def append_many(model, events, root=ROOT):
    """Add events with nothing in between; returns them with their seqs. Safe across processes."""
    out = []
    path = folder(model, root) / "events.jsonl"
    with open(path, "a+", encoding="utf-8", newline="\n") as f:
        lock(f)
        try:
            f.seek(0)
            text = f.read()
            seq = sum(1 for line in text.split("\n") if line.strip()) + 1
            torn = text and not text.endswith("\n")       # a write that stopped halfway: start a new line after it
            for n, event in enumerate(events, seq):
                event = {"seq": n, "at": _now(), **event}
                if event.get("type") == "reply":
                    event.setdefault("id", f"c{n}")
                out.append(event)
            f.write(("\n" if torn else "") + "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in out))
            f.flush()
        finally:
            unlock(f)
    return out


def home_port(model, first, root=ROOT):
    """The port this model's Studio opens on, the same every time: a browser keeps unsent comments for
    one address, port included. A new model gets the first from `first` that no other model has."""
    def kept(p):
        try:
            return int(read_text(p).strip())
        except (OSError, ValueError):
            return None
    mine = folder(model, root) / "port"
    port = kept(mine)
    if not port:
        taken = {kept(p) for p in (Path(root) / "exports").glob("*/session/port")}
        port = next(p for p in range(first, first + 1000) if p not in taken)
        mine.write_text(str(port), encoding="utf-8")
    return port


def arriving(events, seconds):
    """True while a batch among these is still being written: some of its events aren't here yet. After
    `seconds` they aren't coming (something stopped halfway), and what's here has to do."""
    here, of = {}, {}
    since = datetime.fromtimestamp(time.time() - seconds, timezone.utc).isoformat(timespec="seconds")
    for e in events:
        b = e.get("batch")
        if isinstance(b, dict) and str(e.get("at")) >= since:
            here[b.get("id")] = here.get(b.get("id"), 0) + 1
            of[b.get("id")] = b.get("of")
    return any(isinstance(of[i], int) and here[i] < of[i] for i in here)


def read(model, since=0, root=ROOT):
    path = folder(model, root) / "events.jsonl"
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").split("\n"):    # not splitlines(): pasted text can hold U+2028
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
        return int(read_text(p).strip() or 0)
    except (FileNotFoundError, ValueError):
        return 0


def set_cursor(model, seq, root=ROOT):
    p = folder(model, root) / "claude.cursor"
    tmp = p.with_suffix(".tmp")
    tmp.write_text(str(seq), encoding="utf-8")
    replace(tmp, p)


def waiting_pid(model, root=ROOT):
    p = folder(model, root) / "waiting"
    try:
        pid = int(p.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None
    return pid if alive(pid) else None


def clear_stale_wait(model, root=ROOT):
    """Forget the pid of a wait that was killed: its number may belong to another program by now."""
    with open(folder(model, root) / "waiting", "a+", encoding="utf-8") as f:
        try:
            lock(f, block=False)
        except BlockingIOError:
            return                           # a wait really is running
        try:
            f.seek(0)
            f.truncate()
        finally:
            unlock(f)


def assistant_state(model, root=ROOT):
    """'listening' (a wait is running), 'busy' (one ended recently) or 'away'."""
    if waiting_pid(model, root):
        return "listening"
    try:
        last = float((folder(model, root) / "last_wait").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "away"
    return "busy" if time.time() - last < BUSY_SECONDS else "away"


def check_name(name):
    """The name as Studio shows it. Plain characters only, and short: it goes into the page's buttons."""
    name = (name or "").strip()
    if name and not re.fullmatch(r"\w[\w .+-]{0,19}", name):
        raise ValueError("the assistant's name must be 1-20 letters, digits, spaces or . + -")
    return name


def assistant(model, root=ROOT):
    """What the assistant is called, or None."""
    try:
        return check_name(read_text(folder(model, root) / "assistant")) or None
    except (FileNotFoundError, ValueError):
        return None


def set_assistant(model, name, root=ROOT):
    """serve and wait can both say it at the same moment. Only a label: failing to keep it stops neither."""
    name = check_name(name)
    if name == (assistant(model, root) or ""):
        return
    p = folder(model, root) / "assistant"
    tmp = p.with_suffix(f".{os.getpid()}.tmp")
    try:
        tmp.write_text(name, encoding="utf-8")
        replace(tmp, p)
    except OSError:
        pass


def mark_wait_ended(model, root=ROOT):
    (folder(model, root) / "last_wait").write_text(str(time.time()), encoding="utf-8")


def mark_away(model, root=ROOT):
    """The assistant has stopped listening: say so now, not when BUSY_SECONDS have passed."""
    (folder(model, root) / "last_wait").unlink(missing_ok=True)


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
        info = json.loads((folder(model, root) / "server.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return info if isinstance(info, dict) and alive(int(info.get("pid", 0))) else None
