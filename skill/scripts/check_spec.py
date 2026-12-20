#!/usr/bin/env python3
"""Check a Sculta build against its spec.yaml (SKILL.md step 3).

Usage: check_spec.py models/<name>/spec.yaml [--script path/to/model.sculta]

Runs `sculta eval --json --critique --scene` (exporting a temporary GLB) and checks:
  - every part is watertight and manifold,
  - every exported part's origin is inside or on its own bounding box (use `pivot`), and the
    export holds nothing but parts (inst() instances can't be checked),
  - spec parts and built parts match one to one,
  - each part's measured size and the overall size are within `tolerance`: box, cup and
    open_box per axis (width x, depth y, height z) unless the part says `rotated: true`
    (boxes only); rod and disc in any order,
  - each cup (diameter, height, wall, bottom_thickness) and open_box (width, depth, height,
    wall, bottom_thickness) has its wall and floor within the script's chord_tolerance + 0.1 mm
    and is open at the top, measured with section() lines added to a temporary copy of the
    script (a second, query-only eval),
  - every spec contact is a flush contact (missing from lint's contact list = a gap),
    touching on the named faces, at the spec inset; top, bottom and inner_bottom (a hollow
    part's measured floor top) must meet at the same height, side is checked by touch only,
  - floor contacts sit at z = 0,
  - no parts intersect unless a contact says `overlap: true`,
  - every part touches something unless it is marked `free_standing: true`,
  - every value locked in decisions.json still holds in the spec and script (decisions.py).

Before building it checks contact faces (top, bottom, side on every shape; inner_bottom on a
cup or open_box; anything else is exit 2) and the spec's provenance (exit 2 if it's wrong): with a `sources:` block,
every value needs a source of given, derived, image or assumed; an `image:` spec must have one;
values read off an image need `scale_from` (a value the user gave, or a reference object in the
image) and a ± percent in the `uncertainty:` block.

An unknown shape, contact part, contact face or inset target is a failure, never a silent pass,
and so is a hollow-part measurement whose Sculta output isn't recognised.
Not checked: edge fillets and other details that don't change the bounding box.
Exit codes: 0 pass, 1 check failed, 2 bad spec or Sculta error.
"""
import argparse
import json
import math
import re
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

SCULTA = ["npx", "-y", "-p", "sculta-3d", "sculta"]
FLUSH = 0.01  # mm: how far apart two faces may be and still count as touching
SOURCES = ("given", "derived", "image", "assumed")
IMAGE_KINDS = ("dimensioned_sketch", "straight_photos", "angled_photo", "technical_drawing",
               "inspiration")
VIEWS = ("front", "back", "left", "right", "top", "iso")
UNIT_PER_M = {"m": 1, "cm": 100, "mm": 1000, "um": 1e6, "in": 1 / 0.0254, "ft": 1 / 0.3048}


# --- spec.yaml -------------------------------------------------------------
# Specs use a small YAML subset: top-level `key: value`, one level of nested
# `key: value` or `- value` lines, scalars and single-line flow maps `{a: 1, b: x}`.
# PyYAML is not assumed to be installed.

def _scalar(text):
    text = text.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        return text[1:-1]
    if text in ("true", "false"):
        return text == "true"
    try:
        return int(text)
    except ValueError:
        pass
    try:
        return float(text)
    except ValueError:
        return text


def _value(text):
    text = text.strip()
    if text.startswith("{"):
        if not text.endswith("}"):
            raise ValueError(f"unclosed flow map: {text}")
        out = {}
        for item in filter(None, (s.strip() for s in text[1:-1].split(","))):
            key, sep, val = item.partition(":")
            if not sep:
                raise ValueError(f"expected key: value in {text}")
            out[key.strip()] = _scalar(val)
        return out
    return _scalar(text)


def _strip_comment(line):
    quote = None
    for i, ch in enumerate(line):
        if quote:
            quote = None if ch == quote else quote
        elif ch in "\"'":
            quote = ch
        elif ch == "#":
            return line[:i]
    return line


def load_spec(path):
    spec, block_key = {}, None
    for n, raw in enumerate(Path(path).read_text().splitlines(), 1):
        line = _strip_comment(raw).rstrip()
        if not line.strip():
            continue
        try:
            if not line[0].isspace():
                key, _, val = line.partition(":")
                key = key.strip()
                spec[key] = _value(val) if val.strip() else None
                block_key = None if val.strip() else key
            elif block_key is None:
                raise ValueError("indented line outside a block")
            elif line.strip().startswith("- "):
                if spec[block_key] is None:
                    spec[block_key] = []
                spec[block_key].append(_value(line.strip()[2:]))
            else:
                if spec[block_key] is None:
                    spec[block_key] = {}
                key, _, val = line.strip().partition(":")
                spec[block_key][key.strip()] = _value(val)
        except (ValueError, TypeError, AttributeError) as e:
            raise ValueError(f"{path}:{n}: {e}") from None
    return spec


# --- provenance ------------------------------------------------------------

def spec_values(spec):
    """Every number in the spec that a source can describe, keyed like decisions.json.

    overall.<key>, <part>.<property> (parts that use same_as have only what they add), and
    <a part>.inset_from_edge for contacts. Returns {key: value}.
    """
    out = {}
    for key, val in (spec.get("overall") or {}).items():
        out[f"overall.{key}"] = val
    for name, part in (spec.get("parts") or {}).items():
        for key, val in (part or {}).items():
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                out[f"{name}.{key}"] = val
    for c in spec.get("contacts") or []:
        if "inset_from_edge" in c:
            out[f"{str(c.get('a', '')).partition('.')[0]}.inset_from_edge"] = c["inset_from_edge"]
    return out


def check_image_box(box):
    """image_box (optional): where the object sits in the image, as fractions of its width and
    height from the top-left corner: { left, top, right, bottom }. Studio uses it to lay the
    photo over the model."""
    if box is None:
        return []
    keys = ("left", "top", "right", "bottom")
    if not isinstance(box, dict) or set(box) != set(keys) or not all(
            isinstance(box[k], (int, float)) and not isinstance(box[k], bool) and 0 <= box[k] <= 1 for k in keys):
        return ["image_box must be { left, top, right, bottom }, each a fraction from 0 to 1 of the image's "
                "width or height, measured from its top-left corner"]
    if not (box["left"] < box["right"] and box["top"] < box["bottom"]):
        return ["image_box: left must be less than right, and top less than bottom"]
    return []


def check_sources(spec, spec_dir):
    """Problems with the spec's sources, image and scale fields, as a list of strings."""
    errors = []
    sources = spec.get("sources")
    image = spec.get("image")
    if image is None and spec.get("image_box") is not None:
        errors.append("image_box is only for a spec made from an image (add image:)")
    if image is not None:
        if not (Path(spec_dir) / str(image)).is_file():
            errors.append(f"image: {image} not found (paths are relative to the spec's folder)")
        if spec.get("image_kind") not in IMAGE_KINDS:
            errors.append(f"image_kind must be one of {', '.join(IMAGE_KINDS)}, "
                          f"not {spec.get('image_kind')!r}")
        if spec.get("image_view") not in VIEWS:
            errors.append(f"image_view must be one of {', '.join(VIEWS)} (the render view closest "
                          f"to the image), not {spec.get('image_view')!r}")
        errors += check_image_box(spec.get("image_box"))
        if sources is None:
            errors.append("a spec made from an image needs a sources: block")
    if sources is None:
        return errors
    if not isinstance(sources, dict):
        return errors + ["sources: must be a block of `<part>.<property>: given|derived|image|assumed` lines"]

    values = spec_values(spec)
    for key in sorted(set(values) - set(sources)):
        errors.append(f"sources: {key} has no source (given, derived, image or assumed)")
    for key, src in sorted(sources.items()):
        if key not in values:
            errors.append(f"sources: {key} is not a value in this spec")
        elif src not in SOURCES:
            errors.append(f"sources: {key} is {src!r}, must be one of {', '.join(SOURCES)}")

    uncertainty = spec.get("uncertainty")
    if uncertainty is not None and not isinstance(uncertainty, dict):
        errors.append("uncertainty: must be a block of `<part>.<property>: <± percent>` lines")
        uncertainty = {}
    uncertainty = uncertainty or {}
    for key, pct in sorted(uncertainty.items()):
        if key not in values:
            errors.append(f"uncertainty: {key} is not a value in this spec")
        elif isinstance(pct, bool) or not isinstance(pct, (int, float)) or pct <= 0:
            errors.append(f"uncertainty: {key} must be a ± percent above 0, not {pct!r}")
    for key in sorted(k for k, src in sources.items() if src == "image" and k in values):
        if key not in uncertainty:
            errors.append(f"uncertainty: {key} comes from the image but has no ± percent")

    if "image" in sources.values():
        scale = spec.get("scale_from")
        if not scale:
            errors.append("values come from the image but nothing sets its scale: add scale_from "
                          "(a value the user gave, or a reference object in the image)")
        elif scale in values and sources.get(scale) != "given":
            errors.append(f"scale_from {scale} must be a value the user gave (source given), "
                          f"not {sources.get(scale)!r}")
    return errors


def group_members(spec):
    """{group: [parts]} from the spec's groups block (parts are space-separated)."""
    return {g: str((v or {}).get("parts", "")).split() for g, v in (spec.get("groups") or {}).items()
            if isinstance(v, dict)}


def check_groups(spec):
    """Problems with the spec's groups block, as a list of strings.

    Groups are for people: they fold parts together in Studio and let a comment address a whole
    group. The built parts stay flat and named, so groups never change what is checked.
    """
    groups = spec.get("groups")
    if groups is None:
        return []
    if not isinstance(groups, dict):
        return ["groups: must be a block of `<group>: { title: ..., parts: <part> <part> ... }` lines"]
    parts = spec.get("parts") or {}
    errors, seen = [], {}
    for g, v in groups.items():
        if not isinstance(v, dict):
            errors.append(f"groups: {g} must be {{ title: ..., parts: ... }}")
            continue
        members = str(v.get("parts", "")).split()
        if len(members) < 2:
            errors.append(f"groups: {g} needs at least two parts (space-separated)")
        if g in parts:
            errors.append(f"groups: {g} has the same name as a part")
        for m in members:
            if m not in parts:
                errors.append(f"groups: {g} lists {m!r}, which is not a part")
            elif m in seen:
                errors.append(f"groups: {m} is in both {seen[m]} and {g}")
            else:
                seen[m] = g
    return errors


def source_summary(spec):
    sources = spec.get("sources")
    if not isinstance(sources, dict):
        return None
    counts = ", ".join(f"{sum(v == s for v in sources.values())} {s}" for s in SOURCES)
    scale = f"; scale from {spec['scale_from']}" if spec.get("scale_from") else ""
    return f"sources: {counts}{scale}"


# --- checks ----------------------------------------------------------------

SHAPE_SIZES = {"disc": ("diameter", "diameter", "thickness"),
               "rod": ("diameter", "diameter", "length"),
               "box": ("width", "depth", "height"),
               "cup": ("diameter", "diameter", "height"),
               "open_box": ("width", "depth", "height")}
PER_AXIS = ("box", "cup", "open_box")           # sizes are x, y, z unless the part is rotated
HOLLOW = {"cup": ("wall", "bottom_thickness"), "open_box": ("wall", "bottom_thickness")}
FACES = ("top", "bottom", "side")               # every shape; side is checked by touch only
HOLLOW_FACES = ("inner_bottom",)                # cup and open_box: the top of the floor inside


def resolve(name, part, parts, seen=None):
    """The part with same_as followed (what it adds kept on top), or an error string."""
    seen = seen or {name}
    if "same_as" not in part:
        return part
    ref = part["same_as"]
    if ref in seen or ref not in parts:
        return f"same_as {ref!r} is not a usable spec part"
    base = resolve(ref, parts[ref] or {}, parts, seen | {ref})
    if isinstance(base, str):
        return base
    return {**base, **{k: v for k, v in part.items() if k != "same_as"}}


def expected_size(name, part, parts):
    """Spec dimensions for a part as (x, y, z sizes, per_axis), or an error string.

    Boxes, cups and open boxes are compared axis by axis (width x, depth y, height z) unless
    the part says rotated: true; rods and discs (and rotated boxes) as an unordered triple.
    """
    part = resolve(name, part, parts)
    if isinstance(part, str):
        return part
    shape = part.get("shape")
    keys = SHAPE_SIZES.get(shape)
    if keys is None:
        return f"can't check size of shape {shape!r} (known: {', '.join(SHAPE_SIZES)})"
    missing = [k for k in keys + HOLLOW.get(shape, ()) if k not in part]
    if missing:
        return f"shape {shape} needs {', '.join(sorted(set(missing)))}"
    return [float(part[k]) for k in keys], shape in PER_AXIS and part.get("rotated") is not True


def resolved_shape(part, parts):
    while "same_as" in part and part["same_as"] in parts:
        part = parts[part["same_as"]]
    return part.get("shape")


def known_faces(shape):
    return FACES + (HOLLOW_FACES if shape in HOLLOW else ())


def check_faces(spec):
    """Problems with contact faces and part flags, found before building, as a list of strings.

    A face must be one the part's shape has: top, bottom and side for every shape, and
    inner_bottom for cup and open_box. A floor contact stands on a part's top or bottom.
    """
    parts = spec.get("parts") or {}
    errors = []
    for name, part in parts.items():
        if not isinstance(part, dict):
            continue
        rot = part.get("rotated")
        if rot is not None and not isinstance(rot, bool):
            errors.append(f"{name}: rotated must be true or false, not {rot!r}")
        elif rot and resolved_shape(part, parts) in HOLLOW:
            errors.append(f"{name}: a {resolved_shape(part, parts)} can't be rotated: its floor and "
                          "walls are measured along z, open at the top")
    for c in spec.get("contacts") or []:
        if not isinstance(c, dict):
            errors.append(f"contacts: {c!r} must be {{ a: <part>.<face>, b: <part>.<face> }}")
            continue
        floor = c.get("b") == "floor"
        for end in ("a", "b"):
            if end == "b" and floor:
                continue
            part, _, face = str(c.get(end, "")).partition(".")
            if part not in parts:
                continue                    # reported after the build as an unknown part
            shape = resolved_shape(parts[part] or {}, parts)
            label = f"contact {c.get('a')} on {c.get('b')}"
            if not face:
                if not floor:
                    errors.append(f"{label}: {part} needs a face ({', '.join(known_faces(shape))})")
            elif floor and face not in ("top", "bottom"):
                errors.append(f"{label}: a part stands on the floor by its top or bottom, not {face!r}")
            elif face not in known_faces(shape):
                errors.append(f"{label}: {part} ({shape}) has no face {face!r}; known: "
                              f"{', '.join(known_faces(shape))}")
    return errors


def face_z(built, part, face, hollow=None):
    """Height of a part's face, or None for a face only checked by touch (side)."""
    if face == "inner_bottom":
        return (hollow or {}).get(part, {}).get("inner_bottom")
    return {"top": built[part]["bbox_max"][2], "bottom": built[part]["bbox_min"][2]}.get(face)


# --- hollow shapes (cup, open_box) -------------------------------------------
# Sculta prints query results only as text (eval --json's `text` field), e.g.
#   query: section(body, z=50.000): loops=2 area=857.6171 perim=492.4381 xy=[..]..[..] size=[..]
# so the checker adds section() lines to a temporary copy of the script and parses them.

SECTION_RE = re.compile(r"^query: section\((\w+), z=(-?[\d.]+)\): loops=(\d+) area=(-?[\d.eE+-]+) "
                        r"perim=(-?[\d.eE+-]+)")
FLOOR_STEP = 0.05     # mm between the sections that find a floor's top
WALL_AT = (0.15, 0.3, 0.45, 0.6, 0.75)   # wall sections, as fractions of the height above the floor
WALL_MARGIN = 0.1     # mm added to the script's chord_tolerance for wall and floor checks


def chord_tolerance(script_text):
    m = re.search(r"^chord_tolerance\s*=\s*([\d.]+)", script_text, re.M)
    return float(m.group(1)) if m else 0.2


def hollow_queries(spec, built):
    """{part: {"floor": [z...], "wall": [z...], "rim": z}} for every built cup and open_box."""
    parts = spec.get("parts") or {}
    plan = {}
    for name in sorted(set(parts) & set(built)):
        part = resolve(name, parts[name] or {}, parts)
        if isinstance(part, str) or part.get("shape") not in HOLLOW:
            continue
        try:
            bt = float(part["bottom_thickness"])
        except (KeyError, TypeError, ValueError):
            continue                        # expected_size reports the missing size
        lo, hi = built[name]["bbox_min"][2], built[name]["bbox_max"][2]
        top = min(hi - lo - FLOOR_STEP, 2 * bt + 2)
        floor = [lo + (k + 0.5) * FLOOR_STEP for k in range(max(1, int(top / FLOOR_STEP)))]
        wall = [lo + bt + (hi - lo - bt) * f for f in WALL_AT]
        plan[name] = {"floor": floor, "wall": wall, "rim": hi - FLOOR_STEP / 2}
    return plan


def parse_sections(text):
    """[(part, z, loops, area, perim)] from Sculta's eval text."""
    out = []
    for line in text.splitlines():
        m = SECTION_RE.match(line.strip())
        if m:
            out.append((m.group(1), float(m.group(2)), int(m.group(3)), float(m.group(4)), float(m.group(5))))
    return out


def measure_hollow(spec, built, plan, sections, tol):
    """Check each hollow part's floor, walls and open top from its sections.

    Returns (fails, notes, {part: {"inner_bottom": z}}). The floor's top is the first section
    with a hole in it (loops 2 or more). A wall's thickness is 2 * area / perimeter of a
    section that is one plain ring (loops 2): exact for an even wall of any outline, and for
    faceted circles it gives the facets' own thickness.
    """
    parts = spec.get("parts") or {}
    fails, notes, hollow = [], [], {}
    by_part = {}
    for p, z, loops, area, perim in sections:
        by_part.setdefault(p, []).append((z, loops, area, perim))
    for name, q in sorted(plan.items()):
        part = resolve(name, parts[name], parts)
        want_bt, want_wall = float(part["bottom_thickness"]), float(part["wall"])
        got = by_part.get(name, [])
        want_n = len(q["floor"]) + len(q["wall"]) + 1
        if len(got) != want_n:
            fails.append(f"{name}: can't check wall or bottom_thickness: Sculta gave {len(got)} of "
                         f"{want_n} section results in a form the checker knows (expected lines like "
                         "'query: section(part, z=..): loops=.. area=.. perim=..'); check by hand "
                         "with section() and update check_spec.py")
            continue
        got.sort()
        at = {round(z, 4): (loops, area, perim) for z, loops, area, perim in got}
        sec = lambda z: at.get(round(z, 4)) or min(got, key=lambda g: abs(g[0] - z))[1:]
        lo = built[name]["bbox_min"][2]
        prev, floor_top = None, None
        for z in q["floor"]:
            loops = sec(z)[0]
            if loops >= 2:
                floor_top = (z + prev) / 2 if prev is not None else lo
                break
            prev = z
        if floor_top is None:
            fails.append(f"{name}: bottom_thickness more than {q['floor'][-1] - lo:.2f} vs spec "
                         f"{want_bt:g} (no hole inside it that low: floor too thick, or not hollow)")
        else:
            hollow[name] = {"inner_bottom": floor_top}
            bt = floor_top - lo
            if abs(bt - want_bt) > tol:
                fails.append(f"{name}: bottom_thickness (floor) {bt:.2f} vs spec {want_bt:g} "
                             f"(off {bt - want_bt:+.2f} mm)")
        walls, skipped = [], []
        for z in q["wall"]:
            loops, area, perim = sec(z)
            if loops == 2 and perim > 0:
                walls.append((z, 2 * area / perim))
            else:
                skipped.append(f"z {z:.1f} ({loops} loop{'' if loops == 1 else 's'})")
        if not walls:
            fails.append(f"{name}: can't check wall: no section between floor and rim is one plain "
                         f"ring ({', '.join(skipped)}); check it by hand with section()")
        for z, w in walls:
            if abs(w - want_wall) > tol:
                fails.append(f"{name}: wall {w:.2f} at z {z:.1f} vs spec {want_wall:g} "
                             f"(off {w - want_wall:+.2f} mm)")
        if sec(q["rim"])[0] < 2:
            fails.append(f"{name}: not open at the top (the section just under its top has no hole)")
        if walls:
            lo_w, hi_w = f"{min(w for _, w in walls):.2f}", f"{max(w for _, w in walls):.2f}"
            note = (f"{name}: wall {lo_w if lo_w == hi_w else lo_w + '-' + hi_w} "
                    f"measured at {len(walls)} heights")
            if skipped:
                note += f" (skipped {', '.join(skipped)}: not a plain ring)"
            if floor_top is not None:
                note += f", bottom_thickness {floor_top - lo:.2f}"
            notes.append(note + f"; tolerance {tol:g} mm")
    return fails, notes, hollow


def run_hollow(spec, built, script):
    """Measure cups and open boxes with a temporary copy of the script. (fails, notes, hollow)."""
    plan = hollow_queries(spec, built)
    if not plan:
        return [], [], {}
    if script is None:
        return [f"{n}: can't check wall or bottom_thickness without the script" for n in plan], [], {}
    text = Path(script).read_text()
    lines = [f"_atelier_q{i} = section({name}, {z:.4f})"
             for i, (name, z) in enumerate((n, z) for n, q in plan.items()
                                            for z in q["floor"] + q["wall"] + [q["rim"]])]
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / Path(script).name
        copy.write_text(text + "\n\n# check_spec.py: hollow-shape sections\n" + "\n".join(lines) + "\n")
        proc = subprocess.run([*SCULTA, "eval", "--json", str(copy)], capture_output=True, text=True)
    try:
        out = json.loads(proc.stdout).get("text", "")
    except (json.JSONDecodeError, AttributeError):
        out = ""
    tol = chord_tolerance(text) + WALL_MARGIN
    return measure_hollow(spec, built, plan, parse_sections(out), tol)


def glb_origins(path, unit_per_m):
    """World origin of each named mesh node in a GLB, in model units and Sculta's Z-up axes.

    Returns {name: (x, y, z) or error string}. glTF is metres and Y-up: Sculta (x, y, z) is
    written as (x, z, -y). Only translations are followed; a rotation, scale or matrix on the
    way down is reported as uncheckable rather than guessed at.
    """
    data = Path(path).read_bytes()
    gltf = json.loads(data[20:20 + struct.unpack("<I", data[12:16])[0]])
    nodes = gltf.get("nodes", [])
    origins = {}

    def walk(i, offset, problem):
        node = nodes[i]
        if "matrix" in node or node.get("rotation", [0, 0, 0, 1]) != [0, 0, 0, 1] \
                or node.get("scale", [1, 1, 1]) != [1, 1, 1]:
            problem = problem or f"node {node.get('name', i)!r} has a rotation, scale or matrix"
        t = node.get("translation", [0, 0, 0])
        offset = [offset[k] + t[k] for k in range(3)]
        if "mesh" in node:
            x, y, z = offset
            origins[node.get("name", f"node_{i}")] = problem or tuple(
                v * unit_per_m for v in (x, -z, y))
        for child in node.get("children", []):
            walk(child, offset, problem)

    for scene in gltf.get("scenes", []):
        for i in scene.get("nodes", []):
            walk(i, [0, 0, 0], None)
    return origins


def check_origins(built, origins):
    fails = []
    for name, p in sorted(built.items()):
        o = origins.get(name)
        if o is None:
            fails.append(f"{name}: not found in the GLB export")
        elif isinstance(o, str):
            fails.append(f"{name}: can't check origin ({o})")
        elif any(not (p["bbox_min"][k] - FLUSH <= o[k] <= p["bbox_max"][k] + FLUSH) for k in range(3)):
            fails.append(f"{name}: origin ({o[0]:.4g}, {o[1]:.4g}, {o[2]:.4g}) is outside the part; "
                         f"use pivot(\"base\"), or put its pivot((x, y, z)) on or inside the part")
    return fails


def check(spec, result, origins=None, script=None, notes=None):
    """Every failed check as a list of strings. script (the .sculta file) is needed to measure
    cups and open boxes; notes, if given, collects lines worth showing on a pass too."""
    fails = []
    notes = [] if notes is None else notes
    tol = float(spec.get("tolerance", 1.0))
    spec_parts = spec.get("parts") or {}
    built = result["parts"]
    lint = result.get("lint") or {}

    for name, p in sorted(built.items()):
        if not p["watertight"] or p["non_manifold_edges"] or p["non_manifold_verts"]:
            fails.append(f"{name}: not watertight (watertight={p['watertight']}, "
                         f"non-manifold edges={p['non_manifold_edges']}, verts={p['non_manifold_verts']})")
    if origins is not None:
        fails += check_origins(built, origins)
        # Sculta's eval --json lists only real parts; inst() instances show up only in the export.
        for name in sorted(set(origins) - set(built)):
            fails.append(f"{name}: in the export but not a part (an inst() instance?), so it can't "
                         "be checked; build it as a named part")
    for name in sorted(set(built) - set(spec_parts)):
        fails.append(f"{name}: built but not in spec")
    for name in sorted(set(spec_parts) - set(built)):
        fails.append(f"{name}: in spec but not built")

    for name in sorted(set(spec_parts) & set(built)):
        want = expected_size(name, spec_parts[name], spec_parts)
        if isinstance(want, str):
            fails.append(f"{name}: {want}")
            continue
        want, per_axis = want
        got = built[name]["size"]
        if per_axis:
            keys = SHAPE_SIZES[resolved_shape(spec_parts[name], spec_parts)]
            for key, axis, w, g in zip(keys, "xyz", want, got):
                if abs(w - g) > tol:
                    fails.append(f"{name}: {key} ({axis}) {g:g} vs spec {w:g} (off {g - w:+g} mm)"
                                 + ("; if it's turned on purpose, add rotated: true"
                                    if all(abs(x - y) <= tol for x, y in zip(sorted(want), sorted(got)))
                                    else ""))
        else:
            for w, g in zip(sorted(want), sorted(got)):
                if abs(w - g) > tol:
                    fails.append(f"{name}: size {g:g} vs spec {w:g} (off {g - w:+g} mm)")

    hollow_fails, hollow_notes, hollow = run_hollow(spec, built, script)
    fails += hollow_fails
    notes += hollow_notes

    overall = spec.get("overall") or {}
    if built and overall:
        lo = [min(p["bbox_min"][i] for p in built.values()) for i in range(3)]
        hi = [max(p["bbox_max"][i] for p in built.values()) for i in range(3)]
        for key, axis in (("width", 0), ("depth", 1), ("height", 2)):
            if key in overall:
                got = hi[axis] - lo[axis]
                if abs(got - overall[key]) > tol:
                    fails.append(f"overall {key}: {got:g} vs spec {overall[key]:g} "
                                 f"(off {got - overall[key]:+g} mm)")

    kinds = {frozenset((c["a"], c["b"])): c for c in lint.get("contacts", [])}
    declared, touched = set(), set()
    for c in spec.get("contacts") or []:
        a, _, a_face = str(c.get("a", "")).partition(".")
        b, _, b_face = str(c.get("b", "")).partition(".")
        label = f"{c.get('a')} on {c.get('b')}"
        if a not in built or (b != "floor" and b not in built):
            fails.append(f"{label}: unknown part")
            continue
        if b == "floor":
            z = face_z(built, a, a_face or "bottom")
            if z is None:
                fails.append(f"{label}: can't check floor contact on face {a_face!r}")
            elif abs(z) > FLUSH:
                fails.append(f"{label}: not on floor ({a}.{a_face or 'bottom'} at z {z:g})")
            else:
                touched.add(a)
            continue
        pair = frozenset((a, b))
        declared.add(pair)
        found = kinds.get(pair)
        want_kind = "Intersecting" if c.get("overlap") else "FlushContact"
        if found is None:
            fails.append(f"{label}: no contact (lint lists no contact between {a} and {b}: there's a gap)")
        elif found["kind"] != want_kind:
            fails.append(f"{label}: {found['kind']} (min distance {found['min_distance']:.3f} mm), "
                         f"spec wants {want_kind}")
        else:
            touched |= {a, b}
        za, zb = face_z(built, a, a_face, hollow), face_z(built, b, b_face, hollow)
        if "side" in (a_face, b_face):
            notes.append(f"{label}: checked by touch only, not by height (a side face)")
        elif "inner_bottom" in (a_face, b_face) and None in (za, zb):
            fails.append(f"{label}: can't check its height: the floor of "
                         f"{a if a_face == 'inner_bottom' else b} wasn't measured")
        elif a_face not in FACES + HOLLOW_FACES or b_face not in FACES + HOLLOW_FACES:
            fails.append(f"{label}: unknown face (known: {', '.join(FACES + HOLLOW_FACES)})")
        if not c.get("overlap") and za is not None and zb is not None and abs(za - zb) > FLUSH:
            fails.append(f"{label}: {a}.{a_face} at z {za:.4g} but {b}.{b_face} at z {zb:.4g}"
                         + (" (it floats above the floor inside)" if "inner_bottom" in (a_face, b_face)
                            and za > zb else ""))
        if "inset_from_edge" in c:
            fails += check_inset(c, label, a, b, built, spec_parts, tol)

    for pair, found in kinds.items():
        touched |= pair
        if found["kind"] == "Intersecting" and pair not in declared:
            fails.append(f"{' and '.join(sorted(pair))}: intersect, and the spec doesn't say they overlap")
    for name in sorted(set(built) - touched):
        if not (spec_parts.get(name) or {}).get("free_standing"):
            fails.append(f"{name}: touches nothing")
    return fails


def check_inset(c, label, a, b, built, spec_parts, tol):
    if resolved_shape(spec_parts.get(b, {}), spec_parts) != "disc":
        return [f"{label}: can't check inset_from_edge unless {b} is a disc"]
    to = c.get("inset_to")
    if to not in ("outer_face", "center"):
        return [f"{label}: inset_to must be outer_face or center, not {to!r}"]
    centre = lambda p: [(built[p]["bbox_min"][i] + built[p]["bbox_max"][i]) / 2 for i in (0, 1)]
    (ax, ay), (bx, by) = centre(a), centre(b)
    rim = (built[b]["size"][0] + built[b]["size"][1]) / 4
    got = rim - math.hypot(ax - bx, ay - by)
    if to == "outer_face":
        got -= (built[a]["size"][0] + built[a]["size"][1]) / 4
    want = float(c["inset_from_edge"])
    if abs(got - want) > tol:
        return [f"{label}: inset_from_edge ({to}) {got:.2f} vs spec {want:g} (off {got - want:+.2f} mm)"]
    return []


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("spec", type=Path)
    ap.add_argument("--script", type=Path, help="default: <spec dir>/<name>.sculta")
    args = ap.parse_args(argv)
    try:
        spec = load_spec(args.spec)
    except (OSError, ValueError) as e:
        print(f"ERROR spec: {e}")
        return 2
    problems = check_sources(spec, args.spec.parent) + check_groups(spec) + check_faces(spec)
    if problems:
        for problem in problems:
            print(f"ERROR spec: {problem}")
        return 2
    script = args.script or args.spec.parent / f"{spec.get('name')}.sculta"
    unit = spec.get("units", "mm")
    if unit not in UNIT_PER_M:
        print(f"ERROR spec: units must be one of {', '.join(UNIT_PER_M)}, not {unit!r}")
        return 2
    with tempfile.TemporaryDirectory() as tmp:
        glb = Path(tmp) / "check.glb"
        proc = subprocess.run([*SCULTA, "eval", "--json", "--critique", "--scene", "--out", str(glb),
                               str(script)], capture_output=True, text=True)
        try:
            result = json.loads(proc.stdout)
        except json.JSONDecodeError:
            result = {}
        if not result.get("parts") or not glb.exists():
            print(f"ERROR sculta exit {proc.returncode}: "
                  f"{result.get('error') or proc.stderr.strip() or proc.stdout.strip() or 'no GLB written'}")
            return 2
        origins = glb_origins(glb, UNIT_PER_M[unit])
    notes = []
    fails = check(spec, result, origins, script, notes)
    from decisions import broken            # agreed values must still hold (decisions.json)
    fails += broken(args.spec)
    if proc.returncode:
        fails.insert(0, f"sculta eval exit {proc.returncode} (3 = strict manifold check failed)")
    print(f"{'PASS' if not fails else 'FAIL'} {spec.get('name')}: {len(result['parts'])} parts")
    for f in fails:
        print(f"  - {f}")
    for note in notes:
        print(f"  note: {note}")
    if source_summary(spec):
        print(f"  {source_summary(spec)}")
    for line in (result.get("lint") or {}).get("text", "").splitlines():
        if line.startswith("contacts:"):
            print(f"  {line}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
