#!/usr/bin/env python3
"""Keep agreed values agreed (SKILL.md step 6): decisions.json's locked values, rounds and diffs.

Usage:
  decisions.py check  models/<name>/spec.yaml            every locked value still holds? (exit 1 if not)
  decisions.py list   models/<name>/spec.yaml            locked values, and what each is now
  decisions.py lock   models/<name>/spec.yaml KEY [VALUE] [--change]   (or KEY KEY ...: each as it is)
  decisions.py unlock models/<name>/spec.yaml KEY
  decisions.py accept models/<name>/spec.yaml [--edit "leg_1.diameter 28 -> 32"] ... [--from-git REV]
  decisions.py diff   models/<name>/spec.yaml [--rev HEAD] [--message]

A KEY is what decisions.json uses:
  <part>.<size>          a spec size (seat.diameter; leg_2.diameter follows same_as to leg_1)
  overall.<size>         the spec's overall sizes
  <part>.inset_from_edge, .inset_to, .inset_x, .inset_y, .max_depth
                         a contact setting of the contact whose `a` is that part
  checks.<key>           a value of the spec's checks block (checks.capacity_ml)
  <name>                 a script setting: a top-level `name = <number or "text">` line in the
                         .sculta script (seat_height, chord_tolerance), or `pivot` for pivot("...")

A spec size and the script setting named after it (seat.thickness, seat_thickness) must agree;
check and the build check report any that don't. accept runs the build check and refuses a build
that was already accepted. lock takes VALUE from the spec or script when it's left out. Changing an agreed value needs
--change, which is only for after the person said yes to the change. accept closes the next round
in history, with the edits given or worked out from git (--from-git HEAD). diff lists every spec
size and script setting that changed since REV (default HEAD); --message prints it as a commit
message (`stool: leg_1.diameter 28 -> 32 mm`).
"""
import argparse
import json
import re
import difflib
import hashlib
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_spec import load_spec  # noqa: E402
from portable import script_bytes, temp_folder, utf8_output  # noqa: E402

SETTING = re.compile(r'^([A-Za-z][A-Za-z0-9_]*)\s*=\s*(-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?|"[^"]*")\s*(?:#.*)?$')
PIVOT = re.compile(r'^pivot\(\s*"([a-z]+)"\s*\)')
CONTACT_KEYS = ("inset_from_edge", "inset_to", "inset_x", "inset_y", "max_depth")


def _num(text):
    return float(text) if any(ch in text for ch in ".eE") else int(text)


def script_settings(text):
    """Top-level literal settings of a Sculta script: {name: number or text}, plus pivot."""
    out = {}
    for line in text.splitlines():
        m = SETTING.match(line)
        if m and not m.group(1).startswith("_"):
            v = m.group(2)
            out[m.group(1)] = v[1:-1] if v.startswith('"') else _num(v)
        m = PIVOT.match(line)
        if m:
            out["pivot"] = m.group(1)
    return out


def values(spec, script_text, expand=True):
    """Every value a lock can name, {key: value}. With expand, a same_as part also has the
    sizes it copies (leg_2.diameter); without, only what it sets itself (for diffs)."""
    out = {f"overall.{k}": v for k, v in (spec.get("overall") or {}).items()}
    parts = spec.get("parts") or {}
    for name, part in parts.items():
        own = part or {}
        src = (parts.get(own.get("same_as")) or {}) if expand else {}
        for k, v in {**src, **own}.items():
            if k not in ("same_as", "shape"):
                out[f"{name}.{k}"] = v
    # a contact setting is <part>.<key>; when a part has it in two contacts, <part>.<face>.<key>
    contacts = spec.get("contacts") or []
    for k in CONTACT_KEYS:
        having = [c for c in contacts if k in c]
        for c in having:
            part, _, face = str(c.get("a", "")).partition(".")
            twice = sum(1 for d in having if str(d.get("a", "")).partition(".")[0] == part) > 1
            out[f"{part}.{face}.{k}" if twice else f"{part}.{k}"] = c[k]
    for k, v in (spec.get("checks") or {}).items():        # checks.capacity_ml and friends
        out[f"checks.{k}"] = v
    for k, v in script_settings(script_text).items():
        out.setdefault(k, v)
    return out


def _same(a, b):
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        return abs(a - b) < 1e-9
    return a == b


class Model:
    def __init__(self, spec_path):
        self.spec_path = Path(spec_path)
        self.spec = load_spec(self.spec_path)
        self.dir = self.spec_path.parent
        self.script = self.dir / f"{self.spec.get('name')}.sculta"
        self.decisions_path = self.dir / "decisions.json"
        self.decisions = json.loads(self.decisions_path.read_text(encoding="utf-8")) if self.decisions_path.exists() else {}
        self.decisions.setdefault("locked", {})
        self.decisions.setdefault("history", [])

    def now(self, expand=True):
        return values(self.spec, self.script.read_text(encoding="utf-8") if self.script.exists() else "", expand)

    def save(self):
        self.decisions_path.write_text(json.dumps(self.decisions, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    def next_round(self):
        rounds = [h["round"] for h in self.decisions["history"] if isinstance(h, dict) and isinstance(h.get("round"), int)]
        return max(rounds, default=0) + 1


def mismatches(m):
    """A spec size and the script setting named after it (`seat.thickness` and `seat_thickness`)
    must agree: the checker can't measure everything (hole positions, roundings), so this is what
    keeps the spec, and a lock on it, true to the script."""
    settings, out = script_settings(m.script.read_text(encoding="utf-8")) if m.script.exists() else {}, []
    for name, part in (m.spec.get("parts") or {}).items():
        for key, val in (part or {}).items():
            setting = f"{name}_{key}"
            if setting in settings and isinstance(val, (int, float)) and not isinstance(val, bool) \
                    and isinstance(settings[setting], (int, float)) and not _same(val, settings[setting]):
                out.append(f"{name}.{key} is {val:g} in the spec but the script sets {setting} = {settings[setting]:g}")
    return out


def broken(spec_path):
    """Locked values the spec or script no longer holds, and spec sizes the script contradicts,
    as problem lines (for the build check)."""
    m = Model(spec_path)
    out = mismatches(m)
    if not m.decisions_path.exists():
        return out
    now = m.now()
    for key, agreed in m.decisions["locked"].items():
        if key not in now:
            out.append(f"locked {key} = {agreed} is in neither the spec nor the script any more")
        elif not _same(now[key], agreed):
            out.append(f"locked {key} = {agreed} was agreed, but it is now {now[key]} "
                       "(change it only after the person says yes, then: decisions.py lock --change)")
    return out


def diff(old_values, new_values):
    lines = []
    for key in sorted(set(old_values) | set(new_values)):
        a, b = old_values.get(key), new_values.get(key)
        if key not in old_values:
            lines.append(f"{key} (new) {b}")
        elif key not in new_values:
            lines.append(f"{key} {a} -> (removed)")
        elif not _same(a, b):
            lines.append(f"{key} {a} -> {b}")
    return lines


def _git_show(rev, path):
    root = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=path.parent, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if root.returncode:
        raise ValueError("not in a git repository")
    rel = path.resolve().relative_to(Path(root.stdout.strip()).resolve())
    proc = subprocess.run(["git", "show", f"{rev}:{rel.as_posix()}"], cwd=path.parent, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return proc.stdout if proc.returncode == 0 else None


def values_at(m, rev):
    spec_text = _git_show(rev, m.spec_path)
    if spec_text is None:
        return {}
    with temp_folder() as tmp:      # outside the project, never committed
        path = Path(tmp) / "spec.yaml"
        path.write_text(spec_text, encoding="utf-8")
        old_spec = load_spec(path)
    return values(old_spec, _git_show(rev, m.script) or "", expand=False)


def _with_unit(line, m):
    """`leg_1.diameter 28 -> 32` gets ` mm` when it's a spec size."""
    key = line.split(" ")[0]
    is_size = "." in key and not key.endswith(".inset_to") and re.search(r"-?\d+(\.\d+)?$", line)
    return line + f" {m.spec.get('units', 'mm')}" if is_size else line


def main(argv=None):
    utf8_output()
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("command", choices=("check", "list", "lock", "unlock", "accept", "diff"))
    ap.add_argument("spec", type=Path)
    ap.add_argument("items", nargs="*", metavar="KEY [VALUE] | KEY KEY ...")
    ap.add_argument("--change", action="store_true", help="lock: replace an agreed value (after a yes)")
    ap.add_argument("--edit", action="append", default=[], help="accept: one edit of this round")
    ap.add_argument("--from-git", metavar="REV", help="accept: take the edits from the diff since REV")
    ap.add_argument("--rev", default="HEAD", help="diff: compare with this git revision")
    ap.add_argument("--message", action="store_true", help="diff: print as a commit message")
    ap.add_argument("--no-check", action="store_true", help="accept: skip the build check (tests only)")
    args = ap.parse_args(argv)
    try:
        m = Model(args.spec)
    except (OSError, ValueError) as e:
        print(f"ERROR spec: {e}")
        return 2
    now, locked = m.now(), m.decisions["locked"]
    # lock KEY VALUE, or lock KEY KEY ... (each at its current value)
    items = list(args.items)
    if args.command == "lock" and len(items) > 1 and not (len(items) == 2 and items[1] not in now):
        status = 0
        for key in items:
            status = max(status, main([args.command, str(args.spec), key] + (["--change"] if args.change else [])))
        return status
    args.key = items[0] if items else None
    args.value = items[1] if len(items) > 1 else None

    if args.command == "check":
        problems = broken(args.spec)
        for p in problems:
            print(f"BROKEN {p}")
        if not problems:
            print(f"OK {len(locked)} locked value{'s' if len(locked) != 1 else ''} hold")
        return 1 if problems else 0

    if args.command == "list":
        for key, agreed in locked.items():
            state = "holds" if key in now and _same(now[key], agreed) else f"NOW {now.get(key, '(missing)')}"
            print(f"{key} = {agreed}  {state}")
        if not locked:
            print("nothing locked yet")
        return 0

    if args.command in ("lock", "unlock") and not args.key:
        print(f"ERROR {args.command} needs a KEY")
        return 2

    if args.command == "lock":
        if args.value is None:
            if args.key not in now:
                print(f"ERROR {args.key} is in neither the spec nor the script; give its VALUE")
                return 2
            value = now[args.key]
        else:
            value = args.value
            try:
                value = _num(value)
            except ValueError:
                pass
            if args.key not in now:
                close = difflib.get_close_matches(args.key, now, n=3)
                print(f"ERROR {args.key} is in neither the spec nor the script"
                      + (f"; did you mean {', '.join(close)}?" if close else ""))
                return 2
            if not _same(now[args.key], value):
                print(f"ERROR {args.key} is {now[args.key]} in the spec or script, not {value}: "
                      "make the edit first, then lock it")
                return 2
        if args.key in locked and not _same(locked[args.key], value):  # noqa: E501
            if not args.change:
                print(f"ERROR {args.key} = {locked[args.key]} is agreed; changing it to {value} needs the person's "
                      "yes, then --change")
                return 2
            print(f"CHANGED {args.key} {locked[args.key]} -> {value} (agreed again)")
        elif args.key in locked:
            print(f"OK {args.key} = {value} was already locked")
            return 0
        else:
            print(f"LOCKED {args.key} = {value}")
        locked[args.key] = value
        m.save()
        return 0

    if args.command == "unlock":
        if args.key not in locked:
            print(f"OK {args.key} wasn't locked")
            return 0
        print(f"UNLOCKED {args.key} (was {locked.pop(args.key)})")
        m.save()
        return 0

    if args.command == "accept":
        edits = list(args.edit)
        if args.from_git:
            edits += diff(values_at(m, args.from_git), m.now(expand=False))
        problems = broken(args.spec)
        if problems:
            for p in problems:
                print(f"BROKEN {p}")
            print("ERROR fix or re-agree the broken values before accepting the round")
            return 1
        build = hashlib.sha1(script_bytes(m.script)).hexdigest()[:12] if m.script.exists() else None
        done = [h for h in m.decisions["history"] if isinstance(h, dict) and build and h.get("build") == build]
        if done:
            print(f"ERROR this build was already accepted as round {done[-1]['round']}: nothing to accept")
            return 1
        if not args.no_check:                   # the round must pass the build check (step 3)
            proc = subprocess.run([sys.executable, str(Path(__file__).with_name("check_spec.py")), str(args.spec)],
                                  capture_output=True, text=True, encoding="utf-8", errors="replace")
            if proc.returncode:
                print(proc.stdout.strip())
                print("ERROR the build check fails: fix the model before accepting the round")
                return 1
        rnd = m.next_round()
        entry = {"round": rnd, "edits": edits, "accepted": True}
        if m.script.exists():                  # which build was accepted, so Studio can show it again
            entry["build"] = hashlib.sha1(script_bytes(m.script)).hexdigest()[:12]
        m.decisions["history"].append(entry)
        m.save()
        print(f"ACCEPTED round {rnd}: {'; '.join(edits) or 'no edits'}")
        return 0

    lines = diff(values_at(m, args.rev), m.now(expand=False))
    if args.message:
        print(f"{m.spec.get('name')}: " + (", ".join(_with_unit(x, m) for x in lines) or "no value changes"))
    else:
        for x in lines:
            mark = "  (agreed)" if x.split(" ")[0] in locked else ""
            print(_with_unit(x, m) + mark)
        if not lines:
            print(f"no value changes since {args.rev}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
