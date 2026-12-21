#!/usr/bin/env python3
"""Check and save Atelier feedback records (SKILL.md step 5; Studio sends these).

Usage:
  feedback.py check models/<name>/spec.yaml record.json [record.json ...]
  feedback.py save  models/<name>/spec.yaml record.json|-        (writes feedback/<id>.json)
  feedback.py build models/<name>/spec.yaml                       (prints the current build id)

A record is one comment on one model, in the format "atelier.feedback/1":
  model, build, round, kind (comment | measure | change | keep | compare), part, group, parts (when
  several were picked with Shift: all of them, `part` first; comment and compare only), face,
  point_mm, normal, camera, text, edit {param, from, to}, measure {a_mm, b_mm, distance_mm},
  screenshot, created; and when sent while comparing with the photo, compare {mode: side | over,
  opacity} and photo_point [across, down] (fractions of the photo from its top-left corner);
  and when the person tried sizes live in Studio, live {settings: {script setting: value},
  changes: [{param, from, to}], drag {part, face, from_mm, to_mm} when it was set by dragging a
  face's handle}: what they set and every promised size it changed; and cut {axis, at_mm} when
  they clicked a face made by Studio's Cut (inside the part, not its surface).

Errors (exit 2) make a record unusable: wrong format, unknown model or part, an edit naming a
size the part doesn't have, a change with no new size, a measurement that doesn't add up.
Warnings (exit 0) are things Claude must raise with the person before acting:
  - stale:   made on an older build of the script, so the part may have moved since,
  - agreed:  the edit touches a value locked in decisions.json,
  - shared:  the part copies its sizes from another (same_as), so the edit changes every copy,
  - moved:   edit.from no longer matches the spec.
"""
import argparse
import hashlib
import json
import math
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_spec import group_members, load_spec  # noqa: E402
from portable import script_bytes, utf8_output  # noqa: E402

SCHEMA = "atelier.feedback/1"
KINDS = ("comment", "measure", "change", "keep", "compare")
FACES = ("top", "bottom", "side")


def build_id(script):
    """The id of a build: the first 12 hex digits of the script's SHA-1."""
    return hashlib.sha1(script_bytes(script)).hexdigest()[:12]


def _vec3(v):
    return isinstance(v, list) and len(v) == 3 and all(
        isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) for x in v)


def _number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def resolve(parts, name):
    """(sizes, source part) for a part, following same_as. Sizes the part sets itself win."""
    own = parts.get(name) or {}
    src = own.get("same_as")
    if src in parts:
        return {**parts[src], **{k: v for k, v in own.items() if k != "same_as"}}, src
    return own, None


def check_record(rec, spec, current_build=None, locked=None):
    """Return (errors, warnings) for one record."""
    errors, warnings = [], []
    parts = spec.get("parts") or {}
    locked = locked or {}
    if not isinstance(rec, dict):
        return ["record is not a JSON object"], []

    if rec.get("schema") != SCHEMA:
        errors.append(f"schema must be {SCHEMA!r}, not {rec.get('schema')!r}")
    if rec.get("model") != spec.get("name"):
        errors.append(f"model {rec.get('model')!r} is not this spec's model {spec.get('name')!r}")
    kind = rec.get("kind")
    if kind not in KINDS:
        errors.append(f"kind must be one of {', '.join(KINDS)}, not {kind!r}")
    if not isinstance(rec.get("round"), int) or isinstance(rec.get("round"), bool) or rec["round"] < 1:
        errors.append("round must be a whole number from 1")
    if not isinstance(rec.get("text", ""), str):
        errors.append("text must be a string")

    part = rec.get("part")
    if part is not None and part not in parts:
        errors.append(f"part {part!r} is not in the spec (parts: {', '.join(sorted(parts))})")
    group = rec.get("group")
    if group is not None:
        members = group_members(spec)
        if group not in members:
            errors.append(f"group {group!r} is not in the spec (groups: {', '.join(sorted(members)) or 'none'})")
        elif part is not None and part not in members[group]:
            errors.append(f"part {part!r} is not in group {group!r}")
    several = rec.get("parts")
    if several is not None:
        if not isinstance(several, list) or len(several) < 2 or not all(isinstance(p, str) for p in several) \
                or len(set(several)) != len(several):
            errors.append("parts must be a list of two or more different part names")
        else:
            errors += [f"part {p!r} is not in the spec" for p in several if p not in parts]
            if several[0] != part or group is not None:
                errors.append("parts starts with `part`, and has no group")
            if kind not in ("comment", "compare"):
                errors.append(f"a {kind} is about one part, not several")
    if rec.get("face") is not None and rec.get("face") not in FACES:
        errors.append(f"face must be one of {', '.join(FACES)} or null, not {rec.get('face')!r}")
    for key in ("point_mm", "normal"):
        if rec.get(key) is not None and not _vec3(rec[key]):
            errors.append(f"{key} must be three numbers or null")
    if rec.get("normal") is not None and _vec3(rec["normal"]) and \
            abs(math.hypot(*rec["normal"]) - 1) > 0.05:
        errors.append("normal must be a unit vector")
    camera = rec.get("camera")
    if camera is not None and not (isinstance(camera, dict) and _vec3(camera.get("position_mm"))
                                   and _vec3(camera.get("target_mm"))):
        errors.append("camera needs position_mm and target_mm, three numbers each")

    errors += _check_compare(rec, spec)
    errors += _check_live(rec.get("live"))
    drag = (rec.get("live") or {}).get("drag") if isinstance(rec.get("live"), dict) else None
    if isinstance(drag, dict) and isinstance(drag.get("part"), str) and drag["part"] not in parts:
        errors.append(f"live.drag.part {drag['part']!r} is not in the spec")
    cut = rec.get("cut")
    if cut is not None and not (isinstance(cut, dict) and cut.get("axis") in ("across", "front_to_back", "side_to_side")
                                and _number(cut.get("at_mm"))):
        errors.append("cut must be {axis: across | front_to_back | side_to_side, at_mm}: the cut face that was clicked")
    shot = rec.get("screenshot")
    if shot is not None and not (isinstance(shot, str) and re.fullmatch(r"r\d+-\d+\.(jpg|png)", shot)):
        errors.append("screenshot must be null or a picture's file name in feedback/ (r3-01.jpg)")

    if kind in ("comment", "compare") and not (rec.get("text") or "").strip():
        errors.append(f"a {kind} needs text")
    if kind in ("change", "keep"):
        errors += _check_edit(rec, kind, parts, locked, warnings)
    elif rec.get("edit") is not None:
        errors.append(f"only change and keep records carry an edit, not {kind}")
    if kind == "measure":
        errors += _check_measure(rec.get("measure"))

    build = rec.get("build")
    if not isinstance(build, str) or not build:
        errors.append("build is missing (the id of the build the person was looking at)")
    elif current_build and build != current_build:
        warnings.append(f"stale: made on build {build}, the script is now {current_build}; "
                        "check the comment still applies before acting on it")
    return errors, warnings


def _check_edit(rec, kind, parts, locked, warnings):
    edit = rec.get("edit")
    if not isinstance(edit, dict):
        return [f"a {kind} needs an edit {{param, from, to}}"]
    param = edit.get("param")
    name, _, prop = str(param).partition(".")
    if not prop:
        return [f"edit.param must be <part>.<size>, not {param!r}"]
    if name not in parts:
        return [f"edit.param {param}: {name!r} is not in the spec"]
    if rec.get("part") not in (None, name):
        return [f"edit.param {param} is not on the clicked part {rec.get('part')!r}"]
    sizes, src = resolve(parts, name)
    current = sizes.get(prop)
    if not _number(current):
        known = ", ".join(k for k, v in sizes.items() if _number(v))
        return [f"edit.param {param}: {name} has no size {prop!r} (sizes: {known})"]
    errors = []
    old, new = edit.get("from"), edit.get("to")
    if not _number(old):
        errors.append("edit.from must be a number")
    elif abs(old - current) > 1e-9:
        warnings.append(f"moved: edit.from is {old:g} but the spec now says {param} = {current:g}")
    if kind == "change":
        if not _number(new) or new <= 0:
            errors.append("a change needs edit.to, a size above 0 mm")
        elif _number(old) and new == old:
            errors.append("edit.to is the same as edit.from: nothing to change")
    elif _number(new) and _number(old) and new != old:
        errors.append("a keep record's edit.to must equal edit.from")

    owner = src if src and prop not in (parts.get(name) or {}) else name
    if owner != name:
        copies = sorted(p for p, v in parts.items() if (v or {}).get("same_as") == owner)
        warnings.append(f"shared: {name} copies its sizes from {owner}; changing {param} changes "
                        f"{owner}.{prop} for {', '.join([owner] + copies)} unless {name} gets its own size")
    for key in dict.fromkeys((param, f"{owner}.{prop}")):
        if key in locked and kind == "change":
            warnings.append(f"agreed: {key} = {locked[key]} is locked in decisions.json; "
                            "ask before changing it")
        elif key in locked and kind == "keep":
            warnings.append(f"agreed: {key} = {locked[key]} is already locked")
    return errors


def _check_compare(rec, spec):
    errors = []
    cmp, point = rec.get("compare"), rec.get("photo_point")
    if (cmp is not None or point is not None or rec.get("kind") == "compare") and not spec.get("image"):
        return ["this model wasn't made from a photo, so there is nothing to compare with"]
    if cmp is not None:
        if not isinstance(cmp, dict) or cmp.get("mode") not in ("side", "over"):
            errors.append("compare.mode must be side or over")
        elif cmp.get("opacity") is not None and not (_number(cmp["opacity"]) and 0 <= cmp["opacity"] <= 1):
            errors.append("compare.opacity must be a number from 0 to 1")
    if point is not None and not (isinstance(point, list) and len(point) == 2
                                  and all(_number(v) and 0 <= v <= 1 for v in point)):
        errors.append("photo_point must be two fractions from 0 to 1 (across, down)")
    return errors


DRAG_FACES = ("top", "bottom", "left", "right", "front", "back")


def _check_live(live):
    if live is None:
        return []
    if not isinstance(live, dict) or not isinstance(live.get("settings"), dict) or not live["settings"]:
        return ["live needs settings {name: value}: what the person set"]
    if not all(isinstance(k, str) and _number(v) for k, v in live["settings"].items()):
        return ["live.settings values must be numbers"]
    changes = live.get("changes", [])
    if not isinstance(changes, list) or not all(
            isinstance(c, dict) and isinstance(c.get("param"), str) and _number(c.get("from")) and _number(c.get("to"))
            for c in changes):
        return ["live.changes must be a list of {param, from, to}"]
    drag = live.get("drag")       # a drag handle in Studio set this try: which face, from where to where
    if drag is not None and not (isinstance(drag, dict) and isinstance(drag.get("part"), str) and drag["part"]
                                 and drag.get("face") in DRAG_FACES and _number(drag.get("from_mm")) and _number(drag.get("to_mm"))):
        return ["live.drag must be {part, face (" + ", ".join(DRAG_FACES) + "), from_mm, to_mm}"]
    return []


def _check_measure(m):
    if not isinstance(m, dict) or not _vec3(m.get("a_mm")) or not _vec3(m.get("b_mm")) \
            or not _number(m.get("distance_mm")):
        return ["a measure needs measure {a_mm, b_mm, distance_mm}"]
    d = math.dist(m["a_mm"], m["b_mm"])
    if abs(d - m["distance_mm"]) > 0.05:
        return [f"measure.distance_mm {m['distance_mm']:g} doesn't match its points ({d:.2f} mm)"]
    return []


def next_id(folder, round_no):
    taken = {p.stem for p in Path(folder).glob(f"r{round_no}-*.json")}
    n = 1
    while f"r{round_no}-{n:02d}" in taken:
        n += 1
    return f"r{round_no}-{n:02d}"


def save_record(folder, rec):
    """Write a checked record to <folder>/feedback/r<round>-NN.json; returns (id, path).
    Callers that save from several threads must hold one lock around this."""
    out_dir = Path(folder) / "feedback"
    out_dir.mkdir(exist_ok=True)
    rec = {**rec, "id": next_id(out_dir, rec["round"])}
    out = out_dir / f"{rec['id']}.json"
    out.write_text(json.dumps(rec, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return rec["id"], out


def _context(spec_path):
    spec = load_spec(spec_path)
    folder = Path(spec_path).parent
    script = folder / f"{spec.get('name')}.sculta"
    decisions = folder / "decisions.json"
    locked = json.loads(decisions.read_text(encoding="utf-8")).get("locked", {}) if decisions.exists() else {}
    return spec, folder, (build_id(script) if script.exists() else None), locked


def _read(path):
    text = sys.stdin.read() if str(path) == "-" else Path(path).read_text(encoding="utf-8")
    return json.loads(text)


def main(argv=None):
    utf8_output()
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("command", choices=("check", "save", "build"))
    ap.add_argument("spec", type=Path)
    ap.add_argument("records", nargs="*")
    args = ap.parse_args(argv)
    try:
        spec, folder, current, locked = _context(args.spec)
    except (OSError, ValueError) as e:
        print(f"ERROR spec: {e}")
        return 2
    if args.command == "build":
        if not current:
            print(f"ERROR no script {spec.get('name')}.sculta next to the spec")
            return 2
        print(current)
        return 0
    if not args.records or (args.command == "save" and len(args.records) != 1):
        print("ERROR give one record to save, or one or more to check")
        return 2

    status = 0
    for path in args.records:
        try:
            rec = _read(path)
        except (OSError, ValueError) as e:
            print(f"ERROR {path}: {e}")
            status = 2
            continue
        errors, warnings = check_record(rec, spec, current, locked)
        label = rec.get("id") if isinstance(rec, dict) and rec.get("id") else path
        for e in errors:
            print(f"ERROR {label}: {e}")
        for w in warnings:
            print(f"WARN {label}: {w}")
        if errors:
            status = 2
            continue
        if args.command == "save":
            _, out = save_record(folder, rec)
            print(f"SAVED {out}")
        else:
            print(f"OK {label}")
    return status


if __name__ == "__main__":
    sys.exit(main())
