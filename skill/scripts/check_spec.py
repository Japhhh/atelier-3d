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
    script (a second, query-only eval); each side (+x, -x, +y, -y) is measured on its own
    through its middle, and the floor's top is where a section gains a loop or loses a tenth
    of its area (so drain holes through the floor don't hide it),
  - holes: (per part, a same_as part inherits): through holes, plus the part's openings, equal
    Sculta's genus; blind holes (from top or bottom) end at `depth` (sections just inside and just
    past their end) and, if given, have `diameter` (from the section areas); with `axis` on a
    box part, through holes must be open end to end (no other part within 1 mm of their ends),
  - openings: (a cut-out through one wall of a cup or open_box, sizes named from the part's own
    properties; a same_as part inherits them unless it lists its own; one reaching the top is a
    notch in the rim, which adds no genus and is checked only below; several on one wall are
    each measured in their own stretch of it; mm constants follow the spec's units): through at its centre height, open just inside its top and bottom edges and
    closed just past them (chord_tolerance + 0.1 mm), width and offset along the wall within
    `tolerance` (from the area the cut takes out of a slice of that wall),
  - overlap contacts: `max_depth` limits the overlap's depth (its height for a top/bottom
    contact, else its thinner flat size), and a part overlapping a
    cup or open_box must stay clear of its inside (clearance() to the inside, modelled as an
    envelope inside the wall minus the part, from mid-floor to one wall below the rim),
  - checks: capacity (ml) of a cup or open_box, filled to fill_below_rim under its top, from
    the same inside model's volume,
  - every spec contact is a flush contact (missing from lint's contact list = a gap),
    touching on the named faces, at the spec inset (inset_from_edge under a disc or on a cup's
    inner_bottom; inset_x / inset_y to the inner walls on an open_box's inner_bottom); top,
    bottom and inner_bottom (a hollow part's measured floor top) must meet at the same height,
    side is checked by touch only; two parts in a flush contact must touch over at least 10%
    of the smaller face unless the contact says `edge: true`,
  - floor contacts sit at z = 0,
  - no parts intersect unless a contact says `overlap: true`,
  - every part touches something unless it is marked `free_standing: true`,
  - every value locked in decisions.json still holds in the spec and script (decisions.py).

Before building it checks the parts block (every entry a { } block, no same_as loops, numeric
wall and bottom_thickness on a cup or open_box), contact faces (top, bottom, side on every shape; inner_bottom on a
cup or open_box; anything else is exit 2), the holes, openings and checks blocks, and the
spec's provenance (exit 2 if it's wrong): with a `sources:` block,
every value needs a source of given, derived, image or assumed; an `image:` spec must have one;
values read off an image need `scale_from` (a value the user gave, or a reference object in the
image) and a ± percent in the `uncertainty:` block.

An unknown shape, contact part, contact face or inset target is a failure, never a silent pass,
and so is a hollow-part measurement whose Sculta output isn't recognised.
Not checked: edge fillets and other details that don't change the bounding box, the diameter
and position of through holes (only that nothing blocks them, with `axis`), and where an opening sits other than its height, wall and
offset along it. The inside model assumes straight walls (a cup's outside a cylinder, an
open_box's a box with outside corner radii up to ~3 walls); anything else fails as "can't check".
Exit codes: 0 pass, 1 check failed, 2 bad spec or Sculta error.
"""
import argparse
import json
import math
import re
import struct
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from portable import npx, temp_folder, utf8_output  # noqa: E402

SCULTA = [*npx(), "-y", "-p", "sculta-3d@0.4.7", "sculta"]
FLUSH = 0.01  # mm: how far apart two faces may be and still count as touching
CHORD_DEFAULT = 0.2   # mm: chord_tolerance when the script sets none
TOLERANCE = 1.0       # mm: size tolerance when the spec sets none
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
    for n, raw in enumerate(Path(path).read_text(encoding="utf-8-sig").splitlines(), 1):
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

    overall.<key>, <part>.<property> (parts that use same_as have only what they add),
    <a part>.inset_from_edge / max_depth / inset_x / inset_y for contacts (<a part>.<face>.<key>
    when that part has the same setting in two contacts, as in decisions.py), and checks.<key>.
    Returns {key: value}.
    """
    out = {}
    for key, val in (spec.get("overall") or {}).items():
        out[f"overall.{key}"] = val
    for name, part in (spec.get("parts") or {}).items():
        for key, val in (part.items() if isinstance(part, dict) else ()):
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                out[f"{name}.{key}"] = val
    contacts = [c for c in spec.get("contacts") or [] if isinstance(c, dict)]
    for key in CONTACT_NUMBERS:
        having = [c for c in contacts if key in c]
        for c in having:
            part, _, face = str(c.get("a", "")).partition(".")
            twice = sum(1 for d in having if str(d.get("a", "")).partition(".")[0] == part) > 1
            out[f"{part}.{face}.{key}" if twice else f"{part}.{key}"] = c[key]
    for key, val in (spec.get("checks") or {}).items() if isinstance(spec.get("checks"), dict) else ():
        if _is_num(val):
            out[f"checks.{key}"] = val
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
    if not isinstance(part, dict):
        return f"{name} is not a {{ ... }} block"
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
    """The shape a part has once same_as is followed; None for a loop or a non-block entry."""
    seen = set()
    while isinstance(part, dict) and "same_as" in part and part["same_as"] in parts:
        if part["same_as"] in seen:
            return None
        seen.add(part["same_as"])
        part = parts[part["same_as"]]
    return part.get("shape") if isinstance(part, dict) else None


def check_parts(spec):
    """Problems with the parts block itself, found before building: entries that aren't
    { ... } blocks, same_as that loops or names no part, and a cup or open_box whose wall or
    bottom_thickness is missing or not a number."""
    parts = spec.get("parts")
    if parts is None:
        return []
    if not isinstance(parts, dict):
        return ["parts: must be a block of `<part>: { shape: ..., <sizes> }` lines"]
    errors = []
    for name, part in parts.items():
        if not isinstance(part, dict):
            errors.append(f"{name}: must be a {{ shape: ..., <sizes> }} block (or {{ same_as: <part> }}), "
                          f"not {part!r}")
            continue
        r = resolve(name, part, parts)
        if isinstance(r, str):
            errors.append(f"{name}: {r} (it names no part, or the same_as chain loops back)")
            continue
        if r.get("shape") in HOLLOW:
            for key in HOLLOW[r["shape"]]:
                if key not in r:
                    errors.append(f"{name}: a {r['shape']} needs {key} (mm)")
                elif not _is_num(r[key]) or r[key] <= 0:
                    errors.append(f"{name}: {key} must be a number of mm above 0, not {r[key]!r}")
    return errors


def known_faces(shape):
    return FACES + (HOLLOW_FACES if shape in HOLLOW else ())


def check_faces(spec):
    """Problems with contact faces and part flags, found before building, as a list of strings.

    A face must be one the part's shape has: top, bottom and side for every shape, and
    inner_bottom for cup and open_box. A floor contact stands on a part's top or bottom.
    """
    errors = check_parts(spec)
    if errors:
        return errors                       # the checks below assume well-formed parts
    parts = spec.get("parts") or {}
    for name, part in parts.items():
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
    return errors + check_features(spec)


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
SECTION_SIZE_RE = re.compile(r"^query: section\((\w+), z=(-?[\d.]+)\): loops=(\d+) .*?"
                             r"size=\[(-?[\d.eE+-]+),\s*(-?[\d.eE+-]+)\]")
FLOOR_STEP = 0.05     # mm between the sections that find a floor's top
FLOOR_DROP = 0.1      # the floor's top: a section 10% smaller than the one under it (or with more loops)
WALL_AT = (0.15, 0.3, 0.45, 0.6, 0.75, 0.9)   # wall sections, as fractions of the height above the floor
WALL_STRIP = 2.0      # mm: width of the strip through the middle of each side that measures that side's wall
WALL_MARGIN = 0.1     # mm added to the script's chord_tolerance for wall and floor checks
FLOOR_SEARCH = 2.0    # mm above twice the bottom_thickness that the floor's top is looked for


def chord_tolerance(script_text):
    m = re.search(r"^chord_tolerance\s*=\s*([\d.]+)", script_text, re.M)
    return float(m.group(1)) if m else CHORD_DEFAULT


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
        top = min(hi - lo - FLOOR_STEP, 2 * bt + FLOOR_SEARCH)
        floor = [lo + (k + 0.5) * FLOOR_STEP for k in range(max(1, int(top / FLOOR_STEP)))]
        wall = [lo + bt + (hi - lo - bt) * f for f in WALL_AT]
        plan[name] = {"floor": floor, "wall": wall, "rim": hi - FLOOR_STEP / 2,
                      "strips": wall_strips(name, built[name])}
    return plan


def wall_strips(name, p):
    """[(side, helper, source)]: the part cut down to a narrow strip from its middle out
    through the middle of each side (+x, -x, +y, -y). A section of a strip at a wall height is
    that side's wall alone, and its size along the strip is the wall's thickness there."""
    lo, hi = p["bbox_min"], p["bbox_max"]
    out = []
    for side, (axis, sign) in WALLS.items():
        other = 1 - axis
        mid = [(lo[k] + hi[k]) / 2 for k in range(3)]
        size, at = [0.0, 0.0, hi[2] - lo[2] + 2], [0.0, 0.0, mid[2]]
        a0, a1 = (mid[axis], hi[axis] + 1) if sign > 0 else (lo[axis] - 1, mid[axis])
        size[axis], at[axis] = a1 - a0, (a0 + a1) / 2
        size[other], at[other] = min(WALL_STRIP, (hi[other] - lo[other]) / 10), mid[other]
        helper = f"_atelier_ws_{name}_{'xy'[axis]}{'p' if sign > 0 else 'm'}"
        out.append((side, helper, f"{name} | intersect(box({size[0]:.4f}, {size[1]:.4f}, {size[2]:.4f}, "
                                  f"at=({at[0]:.4f}, {at[1]:.4f}, {at[2]:.4f})))"))
    return out


def parse_sections(text):
    """[(part, z, loops, area, perim)] from Sculta's eval text."""
    out = []
    for line in text.splitlines():
        m = SECTION_RE.match(line.strip())
        if m:
            out.append((m.group(1), float(m.group(2)), int(m.group(3)), float(m.group(4)), float(m.group(5))))
    return out


def parse_section_sizes(text):
    """{(part, z rounded to 3): (loops, x size, y size)} from Sculta's eval text."""
    out = {}
    for line in text.splitlines():
        m = SECTION_SIZE_RE.match(line.strip())
        if m:
            out[(m.group(1), round(float(m.group(2)), 3))] = (int(m.group(3)), float(m.group(4)), float(m.group(5)))
    return out


def measure_hollow(spec, built, plan, sections, tol, sizes=None):
    """Check each hollow part's floor, walls and open top from its sections.

    Returns (fails, notes, {part: {"inner_bottom": z, "wall": mm, "sides": {side: mm}}}).
    The floor's top is the first section with more loops than the one under it, or with a
    tenth less area (a floor with drain holes already has holes in it: the cavity shows as the
    area dropping to the wall's ring). A wall's average thickness is 2 * area / perimeter of a
    section that is one plain ring (loops 2): exact for an even wall of any outline, and for
    faceted circles it gives the facets' own thickness. Each side's own thickness (+x, -x, +y,
    -y) comes from sections of a narrow strip through the middle of that side (sizes, from
    parse_section_sizes), so a cavity pushed off centre fails on its thin side.
    """
    sizes = sizes or {}
    parts = spec.get("parts") or {}
    fails, notes, hollow = [], [], {}
    by_part = {}
    for p, z, loops, area, perim in sections:
        by_part.setdefault(p, []).append((z, loops, area, perim))
    for name, q in sorted(plan.items()):
        part = resolve(name, parts[name], parts)
        want_bt, want_wall = float(part["bottom_thickness"]), float(part["wall"])
        planned = q["floor"] + q["wall"] + [q["rim"]]
        got = [g for g in by_part.get(name, []) if any(abs(g[0] - z) < 0.0006 for z in planned)]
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
            loops, area, _ = sec(z)
            if prev is not None and (loops > prev[1] or area < prev[2] * (1 - FLOOR_DROP)):
                floor_top = (z + prev[0]) / 2
                break
            prev = (z, loops, area)
        if floor_top is None and sec(q["floor"][0])[0] >= 2 and not holes_entry(spec, name):
            floor_top = lo                  # open from the very bottom: no floor at all
        if floor_top is None:
            fails.append(f"{name}: bottom_thickness more than {q['floor'][-1] - lo:.2f} vs spec "
                         f"{want_bt:g} (no cavity starts inside it that low: floor too thick, or not hollow)")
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
        sides, unmeasured = {}, []
        for side, helper, _ in q.get("strips", []):
            got_side = [(z, sizes[(helper, round(z, 3))]) for z in q["wall"] if (helper, round(z, 3)) in sizes]
            ws = [(z, sx if side[1] == "x" else sy) for z, (loops, sx, sy) in got_side if loops == 1]
            if not ws:
                unmeasured.append(side)
                continue
            sides[side] = sum(w for _, w in ws) / len(ws)
            z, w = min(ws, key=lambda g: g[1]) if min(w for _, w in ws) < want_wall else max(ws, key=lambda g: g[1])
            if abs(w - want_wall) > tol:
                fails.append(f"{name}: wall on its {side} side {w:.2f} at z {z:.1f} vs spec {want_wall:g} "
                             f"(off {w - want_wall:+.2f} mm; measured through the middle of that side)")
        if q.get("strips") and unmeasured:
            (fails if len(unmeasured) == len(q["strips"]) else notes).append(
                f"{name}: can't measure the wall on its {', '.join(unmeasured)} side"
                f"{'' if len(unmeasured) == 1 else 's'} on its own (no single wall piece through the "
                "middle of that side at any wall height: an opening there?)")
        notched = any(o.get("part") == name and is_notch(o, part, built[name]) for o in opening_list(spec))
        rim_loops, rim_area, _ = sec(q["rim"])
        # a notch leaves the rim a C (one loop): open if no more area than the plain-ring walls
        open_c = notched and rim_loops == 1 and walls and \
            rim_area <= max(sec(z)[1] for z, _ in walls) * 1.05
        if rim_loops < 2 and not open_c:
            fails.append(f"{name}: not open at the top (the section just under its top has no hole)")
        if walls and name in hollow:
            hollow[name]["wall"] = sum(w for _, w in walls) / len(walls)
            hollow[name]["sides"] = sides
        if walls:
            lo_w, hi_w = f"{min(w for _, w in walls):.2f}", f"{max(w for _, w in walls):.2f}"
            note = (f"{name}: wall {lo_w if lo_w == hi_w else lo_w + '-' + hi_w} "
                    f"measured at {len(walls)} heights")
            if skipped:
                note += f" (skipped {', '.join(skipped)}: not a plain ring)"
            if floor_top is not None:
                note += f", bottom_thickness {floor_top - lo:.2f}"
            if sides:
                note += "; each side " + ", ".join(f"{k} {v:.2f}" for k, v in sides.items())
            notes.append(note + f"; tolerance {tol:g} mm")
    return fails, notes, hollow


# --- holes, openings, overlaps and capacity ----------------------------------
# Optional spec blocks, all checked with Sculta's own numbers:
#   holes:     <part>: <n>  or  <part>: { through: n, blind: n, depth: <prop>, diameter: <prop>, from: top|bottom }
#              through holes are checked against the part's genus (Sculta's eval --json
#              `genus`, `g=` in its text); blind holes with sections just above and below their
#              bottom. A same_as part uses its source part's entry unless it has its own.
#   openings:  - { part: <cup|open_box>, on: +x|-x|+y|-y, width: <prop>, height: <prop>,
#                centre_height: <prop>, centre_offset: <prop> }
#              a cut-out through one wall; values are names of that part's own properties
#              (so each number lives once, in parts, with its source). Each opening also
#              counts as one hole through the part (genus).
#   checks:    { capacity_part: <cup|open_box>, capacity_ml: n, capacity_tolerance_ml: n,
#                fill_below_rim: mm }
# and two contact settings: `max_depth: <mm>` on an `overlap: true` contact, and `inset_x`,
# `inset_y` on a contact standing on an open_box's inner_bottom.

WALLS = {"+x": (0, 1), "-x": (0, -1), "+y": (1, 1), "-y": (1, -1)}
HOLE_KEYS = ("through", "blind", "depth", "diameter", "from", "axis")
PROBE_PAST = 1.0      # mm: a through hole's probe runs this far past each end of the hole
OPENING_KEYS = ("part", "on", "width", "height", "centre_height", "centre_offset")
CHECK_KEYS = ("capacity_part", "capacity_ml", "capacity_tolerance_ml", "fill_below_rim")
CONTACT_NUMBERS = ("inset_from_edge", "max_depth", "inset_x", "inset_y")
CLEARANCE_RE = re.compile(r"^query: clearance\((\w+), (\w+)\): (CLEAR|CONTACT|INTERSECTING)\b.*?"
                          r"min_dist=(-?[\d.eE+-]+)")
ENV_INSET = 0.75      # a hollow part's inside is modelled as an envelope this many walls in from its
                      # outside, minus the part: it lies inside the wall, so envelope - part = the inside
ENV_SEGS = 256
ENV_CORNER = 0.8      # an open_box envelope's corners are rounded this many walls: then it fits
                      # inside the wall for square corners and outside corner radii up to ~3.3 walls


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def holes_entry(spec, name):
    """{through, blind, depth, diameter, from} for a part (following same_as), or None."""
    holes = spec.get("holes") if isinstance(spec.get("holes"), dict) else {}
    parts = spec.get("parts") or {}
    seen = set()
    while name and name not in seen:
        seen.add(name)
        if name in holes:
            e = holes[name]
            return {"through": e} if _is_num(e) else dict(e)
        name = (parts.get(name) or {}).get("same_as")
    return None


def opening_list(spec):
    """The openings block with same_as followed: a part that copies another and has no openings
    of its own gets a copy of each of its source's (as holes: does). A list of opening dicts."""
    openings = [o for o in (spec.get("openings") if isinstance(spec.get("openings"), list) else [])
                if isinstance(o, dict)]
    parts = spec.get("parts") or {}
    own = {o.get("part") for o in openings}
    out = list(openings)
    for name in parts:
        src, seen = name, set()
        while src not in own and src not in seen and isinstance(parts.get(src), dict):
            seen.add(src)
            src = parts[src].get("same_as")
        if src != name and src in own:
            out += [{**o, "part": name} for o in openings if o.get("part") == src]
    return out


def is_notch(o, part, p):
    """True when an opening reaches the part's top (a notch in the rim, not a hole through the
    wall: it adds no genus and leaves the rim a C rather than a ring)."""
    try:
        top = float(part[o["centre_height"]]) + float(part[o["height"]]) / 2
    except (KeyError, TypeError, ValueError):
        return False
    return top >= p["size"][2] - WALL_MARGIN


def capacity_part(spec):
    """The part a capacity check is for: checks.capacity_part, or the only cup/open_box."""
    checks = spec.get("checks") or {}
    parts = spec.get("parts") or {}
    if checks.get("capacity_part"):
        return checks["capacity_part"]
    hollow = [n for n, p in parts.items() if isinstance(p, dict) and resolved_shape(p, parts) in HOLLOW]
    return hollow[0] if len(hollow) == 1 else None


def check_features(spec):
    """Problems with the holes, openings and checks blocks and the contact settings that go
    with them (max_depth, inset_x, inset_y), found before building, as a list of strings."""
    parts = spec.get("parts") or {}
    errors = []

    def prop(part, key, label, required=True):
        """A value that must name a number in the part (following same_as)."""
        val = part.get(key)
        r = resolve(part["_name"], parts[part["_name"]] or {}, parts)
        if val is None:
            if required:
                errors.append(f"{label}: needs {key} (the name of one of the part's sizes)")
        elif not isinstance(val, str) or isinstance(r, str) or not _is_num(r.get(val)):
            errors.append(f"{label}: {key} must name one of {part['_name']}'s sizes "
                          f"(e.g. {key}: opening_{key}), not {val!r}")

    holes = spec.get("holes")
    if holes is not None and not isinstance(holes, dict):
        errors.append("holes: must be a block of `<part>: <through holes>` or "
                      "`<part>: { through: n, blind: n, depth: <size>, diameter: <size> }` lines")
        holes = {}
    for name, e in (holes or {}).items():
        label = f"holes: {name}"
        if name not in parts:
            errors.append(f"{label}: not a part")
            continue
        if _is_num(e):
            e = {"through": e}
        if not isinstance(e, dict):
            errors.append(f"{label}: must be a number of through holes or {{ through: n, blind: n, ... }}")
            continue
        for k in sorted(set(e) - set(HOLE_KEYS)):
            errors.append(f"{label}: unknown key {k!r} (known: {', '.join(HOLE_KEYS)})")
        for k in ("through", "blind"):
            if k in e and not (isinstance(e[k], int) and not isinstance(e[k], bool) and e[k] >= 0):
                errors.append(f"{label}: {k} must be a whole number of holes, not {e[k]!r}")
        if "axis" in e:
            if e["axis"] not in ("x", "y", "z"):
                errors.append(f"{label}: axis must be x, y or z (the way the through holes run), not {e['axis']!r}")
            elif not (isinstance(e.get("through"), int) and e["through"] > 0):
                errors.append(f"{label}: axis is for through holes (add through: n)")
            elif resolved_shape(parts[name], parts) != "box":
                errors.append(f"{label}: axis (checking the holes are open end to end) works on a box part only")
        if e.get("from", "top") not in ("top", "bottom"):
            errors.append(f"{label}: from must be top or bottom (where blind holes start), not {e['from']!r}")
        if isinstance(e.get("blind"), int) and e["blind"] > 0:
            prop({**e, "_name": name}, "depth", label)
            prop({**e, "_name": name}, "diameter", label, required=False)
        elif "depth" in e or "diameter" in e:
            errors.append(f"{label}: depth and diameter are for blind holes (add blind: n)")

    openings = spec.get("openings")
    if openings is not None and not isinstance(openings, list):
        errors.append("openings: must be a list of `- { part: ..., on: +x, width: ..., height: ..., "
                      "centre_height: ... }` lines")
        openings = []
    for i, o in enumerate(openings or [], 1):
        label = f"openings {i}"
        if not isinstance(o, dict):
            errors.append(f"{label}: must be {{ part: ..., on: ..., width: ..., height: ..., centre_height: ... }}")
            continue
        for k in sorted(set(o) - set(OPENING_KEYS)):
            errors.append(f"{label}: unknown key {k!r} (known: {', '.join(OPENING_KEYS)})")
        name = o.get("part")
        if name not in parts:
            errors.append(f"{label}: part {name!r} is not a part")
            continue
        shape = resolved_shape(parts[name] or {}, parts)
        if shape not in HOLLOW:
            errors.append(f"{label}: {name} is a {shape}; openings are cut-outs in the wall of a "
                          f"cup or open_box")
        if o.get("on") not in WALLS:
            errors.append(f"{label}: on must be one of {', '.join(WALLS)} (the wall it goes through), "
                          f"not {o.get('on')!r}")
        for k in ("width", "height", "centre_height"):
            prop({**o, "_name": name}, k, label)
        prop({**o, "_name": name}, "centre_offset", label, required=False)

    checks = spec.get("checks")
    if checks is not None:
        if not isinstance(checks, dict):
            errors.append("checks: must be { capacity_ml: ..., capacity_tolerance_ml: ..., fill_below_rim: ... }")
            checks = {}
        for k in sorted(set(checks) - set(CHECK_KEYS)):
            errors.append(f"checks: unknown key {k!r} (known: {', '.join(CHECK_KEYS)})")
        if set(checks) & set(CHECK_KEYS):
            for k in ("capacity_ml", "capacity_tolerance_ml", "fill_below_rim"):
                if not _is_num(checks.get(k)) or checks[k] < 0 or (k == "capacity_ml" and checks[k] <= 0):
                    errors.append(f"checks: {k} must be a number"
                                  + (" above 0" if k == "capacity_ml" else " (0 or more)")
                                  + f", not {checks.get(k)!r}")
            name = capacity_part(spec)
            if name is None:
                errors.append("checks: say which part holds the capacity (capacity_part: <cup or open_box>)")
            elif name not in parts or resolved_shape(parts[name] or {}, parts) not in HOLLOW:
                errors.append(f"checks: capacity_part {name!r} must be a cup or open_box part")

    for c in spec.get("contacts") or []:
        if not isinstance(c, dict):
            continue                                   # check_faces reports it
        label = f"contact {c.get('a')} on {c.get('b')}"
        for k in ("max_depth", "inset_x", "inset_y"):
            if k in c and (not _is_num(c[k]) or c[k] < 0 or (k == "max_depth" and c[k] <= 0)):
                errors.append(f"{label}: {k} must be a number of mm"
                              + (" above 0" if k == "max_depth" else " (0 or more)") + f", not {c[k]!r}")
        if "edge" in c and not isinstance(c["edge"], bool):
            errors.append(f"{label}: edge must be true or false, not {c['edge']!r}")
        elif c.get("edge") and (c.get("overlap") or c.get("b") == "floor"):
            errors.append(f"{label}: edge: true is for two parts that touch along an edge (not overlap: true or the floor)")
        if "max_depth" in c and c.get("overlap") is not True:
            errors.append(f"{label}: max_depth is for a contact with overlap: true")
        if "inset_x" in c or "inset_y" in c:
            b, _, b_face = str(c.get("b", "")).partition(".")
            if b_face != "inner_bottom" or resolved_shape(parts.get(b) or {}, parts) != "open_box":
                errors.append(f"{label}: inset_x and inset_y are for a part standing on an "
                              f"open_box's inner_bottom (distance to its inner walls)")
            elif "inset_from_edge" in c:
                errors.append(f"{label}: use inset_x and inset_y, not inset_from_edge, inside an open_box")
    return errors


def _envelope(name, part, p, top):
    """Sculta source for a solid filling a hollow part from mid-floor to z top, its sides inside
    the wall (ENV_INSET walls in from the outside); minus the part it is the part's inside."""
    lo, hi = p["bbox_min"], p["bbox_max"]
    w, bt = float(part["wall"]), float(part["bottom_thickness"])
    cx, cy = (lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2
    z0 = lo[2] + bt / 2
    h = top - z0
    if h <= 0:
        return None
    if part["shape"] == "cup":
        r = (p["size"][0] + p["size"][1]) / 4 - ENV_INSET * w
        return f"cyl({r:.4f}, {h:.4f}, segs={ENV_SEGS}, at=({cx:.4f}, {cy:.4f}, 0), z0={z0:.4f})"
    return (f"box({p['size'][0] - 2 * ENV_INSET * w:.4f}, {p['size'][1] - 2 * ENV_INSET * w:.4f}, {h:.4f}, "
            f"at=({cx:.4f}, {cy:.4f}, 0), z0={z0:.4f}) | bevel(vertical, {ENV_CORNER * w:.4f}, segs=8)")


def feature_queries(spec, built, ct):
    """(script lines, plan) for blind holes, openings, overlaps and capacity."""
    parts = spec.get("parts") or {}
    m = ct + WALL_MARGIN
    lines, plan = [], {"holes": {}, "openings": [], "overlaps": [], "cavities": {}, "capacity": None}
    r3 = lambda z: round(z, 3)

    for name in sorted(set(parts) & set(built)):
        e = holes_entry(spec, name)
        part = resolve(name, parts[name] or {}, parts)
        if not e or not e.get("blind") or isinstance(part, str) or not _is_num(part.get(e.get("depth"))):
            continue
        d = float(part[e["depth"]])
        lo, hi = built[name]["bbox_min"][2], built[name]["bbox_max"][2]
        s = -1 if e.get("from", "top") == "top" else 1
        start = hi if s < 0 else lo
        zc, zb = r3(start + s * (d - m)), r3(start + s * (d + m))
        plan["holes"][name] = {"in": zc, "below": zb, "depth": d, "n": e["blind"],
                               "diameter": part.get(e.get("diameter")), "from": e.get("from", "top")}
        lines += [f"_atelier_h_{name}_in = section({name}, {zc})", f"_atelier_h_{name}_out = section({name}, {zb})"]

    openings = opening_list(spec)
    for i, o in enumerate(openings):
        name = o.get("part")
        if name not in built:
            continue
        part = resolve(name, parts[name] or {}, parts)
        p = built[name]
        lo, hi = p["bbox_min"], p["bbox_max"]
        axis, sign = WALLS[o["on"]]
        other = 1 - axis
        w = float(part["wall"])
        width, height = float(part[o["width"]]), float(part[o["height"]])
        off = float(part[o["centre_offset"]]) if o.get("centre_offset") else 0.0
        c = lo[2] + float(part[o["centre_height"]])
        a0, a1 = (hi[axis] - 1.5 * w, hi[axis] + 1) if sign > 0 else (lo[axis] - 1, lo[axis] + 1.5 * w)
        mid = (lo[other] + hi[other]) / 2 + off
        # other openings on this wall at overlapping heights: stop the slice halfway to them,
        # so their cut-outs aren't counted in this one's width
        left, right = lo[other] - 1, hi[other] + 1
        for j, n in enumerate(openings):
            if j == i or n.get("part") != name or n.get("on") != o["on"]:
                continue
            try:
                nw, nh = float(part[n["width"]]), float(part[n["height"]])
                nc = lo[2] + float(part[n["centre_height"]])
                nmid = (lo[other] + hi[other]) / 2 + (float(part[n["centre_offset"]]) if n.get("centre_offset") else 0.0)
            except (KeyError, TypeError, ValueError):
                continue
            if abs(nc - c) >= (nh + height) / 2 + m:
                continue                               # above or below this one: no overlap
            if nmid > mid:
                right = min(right, (mid + width / 2 + nmid - nw / 2) / 2)
            else:
                left = max(left, (mid - width / 2 + nmid + nw / 2) / 2)

        def clip(o0, o1):
            size, at = [0, 0, 0], [0, 0, (lo[2] + hi[2]) / 2]
            size[axis], at[axis] = a1 - a0, (a0 + a1) / 2
            size[other], at[other] = o1 - o0, (o0 + o1) / 2
            size[2] = hi[2] - lo[2] + 2
            return (f"{name} | intersect(box({size[0]:.4f}, {size[1]:.4f}, {size[2]:.4f}, "
                    f"at=({at[0]:.4f}, {at[1]:.4f}, {at[2]:.4f})))")
        inner = max(height / 2 - m, 0)
        zs = [r3(c), r3(c - inner), r3(c + inner), r3(c - height / 2 - m), r3(c + height / 2 + m)]
        lines += [f"_atelier_o{i} = {clip(left, right)}",
                  f"_atelier_oh{i} = {clip(mid, right)}"]
        lines += [f"_atelier_q_o{i}_{k} = section(_atelier_o{i}, {z})" for k, z in enumerate(zs)]
        lines += [f"_atelier_q_oh{i}_{k} = section(_atelier_oh{i}, {z})" for k, z in enumerate(zs)]
        plan["openings"].append({"i": i, "part": name, "on": o["on"], "zs": zs, "wall": w, "width": width,
                                 "height": height, "offset": off, "centre_height": float(part[o["centre_height"]]),
                                 "notch": is_notch(o, part, p)})

    def cavity(name, top, tag):
        part = resolve(name, parts[name] or {}, parts)
        env = _envelope(name, part, built[name], top)
        if env is None:
            return None
        lines.append(f"atelier_{tag}_{name} = {env} | cut({name})")
        return f"atelier_{tag}_{name}"

    for i, c in enumerate(spec.get("contacts") or []):
        if not isinstance(c, dict) or c.get("overlap") is not True:
            continue
        a, b = str(c.get("a", "")).partition(".")[0], str(c.get("b", "")).partition(".")[0]
        if a not in built or b not in built:
            continue
        faces = {str(c.get(e, "")).partition(".")[2] for e in ("a", "b")}
        item = {"label": f"{c.get('a')} on {c.get('b')}", "a": a, "b": b, "max_depth": c.get("max_depth"),
                "inside": [], "upright": bool(faces & {"top", "bottom", "inner_bottom"})}
        if "max_depth" in c:
            lines.append(f"atelier_ov{i} = {a} | intersect({b})")
            item["overlap_part"] = f"atelier_ov{i}"
        for hol, oth in ((a, b), (b, a)):
            if resolved_shape(parts.get(hol) or {}, parts) not in HOLLOW or \
                    resolved_shape(parts.get(oth) or {}, parts) in HOLLOW:
                continue
            if hol not in plan["cavities"]:
                w = float(resolve(hol, parts[hol], parts)["wall"])
                plan["cavities"][hol] = cavity(hol, built[hol]["bbox_max"][2] - w, "inside")
            if plan["cavities"][hol]:
                lines.append(f"_atelier_c{i}_{hol} = clearance({oth}, {plan['cavities'][hol]})")
            item["inside"].append((oth, hol, plan["cavities"][hol]))
        plan["overlaps"].append(item)

    checks = spec.get("checks") or {}
    if "capacity_ml" in checks:
        name = capacity_part(spec)
        if name in built:
            # a hair under the rim even when full to it: an envelope flush with the top confuses the boolean
            top = built[name]["bbox_max"][2] - max(float(checks["fill_below_rim"]), 2 * FLUSH)
            plan["capacity"] = {"part": name, "helper": cavity(name, top, "fill"), "ml": float(checks["capacity_ml"]),
                                "tol": float(checks["capacity_tolerance_ml"]),
                                "below": float(checks["fill_below_rim"])}
    return lines, plan


# --- through holes open end to end -------------------------------------------
# holes: <box part>: { through: n, axis: x|y|z } adds a check that nothing blocks the holes:
# the part's bounding box minus the part is its holes (a plain block has nothing else there);
# stretched along the axis to run PROBE_PAST beyond each face, it must stay clear of every
# other part. The genus check already counts the holes; the probe must be that many pieces.

def hole_probe_queries(spec, built):
    """(script lines, plan) for through holes with an axis."""
    parts = spec.get("parts") or {}
    lines, plan = [], []
    if not built:
        return lines, plan
    far = max(p["bbox_max"][0] for p in built.values()) + 40
    for name in sorted(set(parts) & set(built)):
        e = holes_entry(spec, name)
        if not e or e.get("axis") not in ("x", "y", "z") or not e.get("through"):
            continue
        p = built[name]
        k = "xyz".index(e["axis"])
        c = [(p["bbox_min"][j] + p["bbox_max"][j]) / 2 for j in range(3)]
        sz = p["size"]
        f = (sz[k] + 2 * PROBE_PAST) / sz[k]
        sc = [1.0, 1.0, 1.0]
        sc[k] = f
        tag = f"atelier_hp_{name}"
        # the bounding box (plus a marker cube, so it is never empty) minus the part
        lines.append(f"{tag} = box({sz[0]:.4f}, {sz[1]:.4f}, {sz[2]:.4f}, "
                     f"at=({c[0]:.4f}, {c[1]:.4f}, {c[2]:.4f})) | add(box(1, 1, 1, at=({far:.4f}, 0, 0))) "
                     f"| cut({name}) | move({-c[0]:.4f}, {-c[1]:.4f}, {-c[2]:.4f}) "
                     f"| scale({sc[0]:.4f}, {sc[1]:.4f}, {sc[2]:.4f}) | move({c[0]:.4f}, {c[1]:.4f}, {c[2]:.4f})")
        others = sorted(set(built) - {name})
        lines += [f"_atelier_hpc_{name}_{j} = clearance({tag}, {o})" for j, o in enumerate(others)]
        plan.append({"part": name, "tag": tag, "n": e["through"], "axis": e["axis"], "others": others})
    return lines, plan


def measure_hole_probes(plan, qparts, clearances):
    fails, notes = [], []
    for item in plan:
        name, label = item["part"], f"{item['part']}: through holes along {item['axis']}"
        q = qparts.get(item["tag"])
        if not q or not isinstance(q.get("components"), int):
            fails.append(f"{label}: can't check they're open end to end: Sculta gave no result")
            continue
        if q["components"] != item["n"] + 1:            # + the marker cube
            notes.append(f"{label}: not checked open end to end: the part's bounding box minus the part is "
                         f"{q['components'] - 1} pieces, not its {item['n']} holes (rounded or cut edges?)")
            continue
        blocked = [o for o in item["others"]
                   if (item["tag"], o) not in clearances or clearances[(item["tag"], o)][0] != "CLEAR"
                   or clearances[(item["tag"], o)][1] <= FLUSH]
        missing = [o for o in blocked if (item["tag"], o) not in clearances]
        if missing:
            fails.append(f"{label}: can't check they're open end to end (no clearance result for "
                         f"{', '.join(missing)})")
        elif blocked:
            fails.append(f"{label}: {', '.join(blocked)} block{'s' if len(blocked) == 1 else ''} a hole "
                         f"(within {PROBE_PAST:g} mm of one of its ends, or across it)")
        else:
            notes.append(f"{label}: all {item['n']} open end to end (nothing within {PROBE_PAST:g} mm of their ends)")
    return fails, notes


# --- contact area ------------------------------------------------------------
# Lint's FlushContact only says two parts touch somewhere: a gusset turned so it meets the arm
# along an edge touches too. For each flush contact between two parts the checker measures the
# touching area: part a moved CONTACT_PUSH towards b, intersected with b, has volume
# area * push. Each part's own face is the part cut to a slab FACE_DEPTH deep on its side of the
# contact plane (volume / depth: its average cross-section there). A contact must cover
# MIN_CONTACT of the smaller face unless it says edge: true. A part that reaches the plane only
# by an edge has a face of almost nothing there, so each face counts as at least MIN_CONTACT of
# the part's bounding-box footprint on the plane.
# Every intersect also takes a 1 mm marker cube far from the model, so an empty result (Sculta
# rolls the whole eval back on one) is the marker alone.

CONTACT_PUSH = 0.05   # mm
FACE_DEPTH = 1.0      # mm (or half the part's size across the plane, if that is less)
MIN_CONTACT = 0.1     # of the smaller face


def contact_area_queries(spec, built, flush_pairs=None):
    """(script lines, plan) measuring the touching area of each flush part-to-part contact.
    plan: [{label, a, b, axis, ...} or {label, skip: reason}]."""
    lines, plan = [], []
    if not built:
        return lines, plan
    far = max(p["bbox_max"][0] for p in built.values()) + 20
    marker = f"box(1, 1, 1, at=({far:.4f}, 0, 0))"
    lines.append(f"_atelier_mark = {marker}")
    for i, c in enumerate(spec.get("contacts") or []):
        if not isinstance(c, dict) or c.get("overlap") or c.get("b") == "floor":
            continue
        a, _, fa = str(c.get("a", "")).partition(".")
        b, _, fb = str(c.get("b", "")).partition(".")
        if a not in built or b not in built:
            continue
        if flush_pairs is not None and frozenset((a, b)) not in flush_pairs:
            continue                        # no contact or the wrong kind: reported already
        label = f"{c.get('a')} on {c.get('b')}"
        A, B = built[a], built[b]
        axis = plane = sa = None
        if {fa, fb} & {"top", "bottom", "inner_bottom"}:
            axis = 2
            if fa in ("top", "bottom"):
                sa = 1 if fa == "bottom" else -1
                plane = A["bbox_min"][2] if fa == "bottom" else A["bbox_max"][2]
            elif fb in ("top", "bottom"):
                sa = -1 if fb == "bottom" else 1
                plane = B["bbox_min"][2] if fb == "bottom" else B["bbox_max"][2]
        else:
            found = []
            for k in range(3):
                if abs(A["bbox_min"][k] - B["bbox_max"][k]) <= FLUSH:
                    found.append((k, 1, A["bbox_min"][k]))
                if abs(A["bbox_max"][k] - B["bbox_min"][k]) <= FLUSH:
                    found.append((k, -1, A["bbox_max"][k]))
            if len(found) == 1:
                axis, sa, plane = found[0]
        if axis is None:
            plan.append({"label": label, "skip": "the faces that meet aren't flat on a bounding-box side "
                         "of either part (or it touches on more than one), so the checker can't find the plane"})
            continue
        depth = {p: min(FACE_DEPTH, built[p]["size"][axis] / 2) for p in (a, b)}
        push = min(CONTACT_PUSH, min(depth.values()) / 10)
        lo = [min(A["bbox_min"][k], B["bbox_min"][k]) - 1 for k in range(3)]
        hi = [max(A["bbox_max"][k], B["bbox_max"][k]) + 1 for k in range(3)]

        def slab(sign, t):
            size = [hi[k] - lo[k] for k in range(3)]
            at = [(hi[k] + lo[k]) / 2 for k in range(3)]
            size[axis], at[axis] = t, plane + sign * t / 2
            return f"box({size[0]:.4f}, {size[1]:.4f}, {size[2]:.4f}, at=({at[0]:.4f}, {at[1]:.4f}, {at[2]:.4f}))"
        move = [0.0, 0.0, 0.0]
        move[axis] = -sa * push
        tag = f"atelier_ca{i}"
        lines += [f"{tag} = {a} | move({move[0]:.4f}, {move[1]:.4f}, {move[2]:.4f}) | add(_atelier_mark) "
                  f"| intersect({b} | add(_atelier_mark))",
                  f"{tag}_a = {a} | add(_atelier_mark) | intersect({slab(sa, depth[a])} | add(_atelier_mark))",
                  f"{tag}_b = {b} | add(_atelier_mark) | intersect({slab(-sa, depth[b])} | add(_atelier_mark))"]
        plan.append({"label": label, "a": a, "b": b, "axis": axis, "plane": plane, "push": push,
                     "depth": depth, "tag": tag, "edge": c.get("edge") is True,
                     "box": {p: math.prod(built[p]["size"][k] for k in range(3) if k != axis) for p in (a, b)}})
    if not plan:
        return [], []
    return lines, plan


def measure_contact_areas(plan, qparts):
    """(fails, notes) for the contact-area plan, from the query eval's parts."""
    fails, notes = [], []
    for item in plan:
        label = item["label"]
        if "skip" in item:
            notes.append(f"{label}: touching area not measured: {item['skip']}")
            continue
        vols = [qparts.get(t, {}).get("volume") for t in (item["tag"], item["tag"] + "_a", item["tag"] + "_b")]
        if not all(_is_num(v) for v in vols):
            fails.append(f"{label}: can't measure the touching area: Sculta gave no result for it")
            continue
        touch, face_a, face_b = [max(v - 1.0, 0.0) for v in vols]        # less the 1 mm^3 marker
        touch /= item["push"]
        face_a /= item["depth"][item["a"]]
        face_b /= item["depth"][item["b"]]
        # a part that reaches the plane only by an edge has almost no face there: its face is
        # then at least a tenth of its bounding box's footprint on the plane
        faces = [max(f, MIN_CONTACT * item["box"][p]) for f, p in ((face_a, item["a"]), (face_b, item["b"]))]
        smaller = min(faces)
        share = touch / smaller if smaller > 0 else 0.0
        where = "xyz"[item["axis"]]
        text = (f"{label}: they touch over {touch:.1f} mm² ({share:.0%} of the smaller face, {smaller:.1f} mm², "
                f"across {where} {item['plane']:.4g})")
        if share < MIN_CONTACT and not item["edge"]:
            fails.append(text + ": only along an edge or at a point, not face to face (turned or flipped?); "
                         "if that's meant, add edge: true to the contact")
        else:
            notes.append(text + (" (edge: true)" if item["edge"] else ""))
    return fails, notes


def parse_clearances(text):
    """{(a, b): (kind, min_dist)} from Sculta's eval text."""
    out = {}
    for line in text.splitlines():
        m = CLEARANCE_RE.match(line.strip())
        if m:
            out[(m.group(1), m.group(2))] = (m.group(3), float(m.group(4)))
    return out


def check_genus(spec, built, notes=None):
    """Through holes (and openings) per part against Sculta's genus. A list of failures; passes
    are added to notes when it's given."""
    parts = spec.get("parts") or {}
    fails, notes = [], [] if notes is None else notes
    openings = {}
    for o in opening_list(spec):
        name = o.get("part")
        part = resolve(name, parts.get(name) or {}, parts) if name in parts else None
        if isinstance(part, dict) and name in built and is_notch(o, part, built[name]):
            continue                                   # a notch in the rim adds no hole
        openings[name] = openings.get(name, 0) + 1
    for name in sorted(set(parts) & set(built)):
        e = holes_entry(spec, name)
        if e is None and name not in openings:
            continue
        want = int((e or {}).get("through", 0)) + openings.get(name, 0)
        got = built[name].get("genus")
        through, opened = int((e or {}).get("through", 0)), openings.get(name, 0)
        what = " + ".join(([f"{through} hole(s)"] if through or not opened else [])
                          + ([f"{opened} opening(s)"] if opened else []))
        if not isinstance(got, int):
            fails.append(f"{name}: can't count holes through it: Sculta gave no genus for it")
        elif got != want:
            fails.append(f"{name}: {got} hole(s) go through it (genus {got}) vs spec {want} ({what})"
                         + ("; a through hole may have come out blind: make its cutter longer than the part"
                            if got < want else "; a cutter breaks through somewhere it shouldn't"))
        elif want:
            notes.append(f"{name}: {got} hole(s) go through it (genus), as spec ({what})")
    return fails


def measure_features(spec, built, plan, sections, clearances, qparts, tol, unit_per_m=1000):
    """Check blind holes, openings, overlaps and capacity from the query eval. (fails, notes)."""
    fails, notes = [], []
    at = {(p, round(z, 3)): (loops, area) for p, z, loops, area, _ in sections}
    sec = lambda p, z: at.get((p, round(z, 3)))
    unknown = ("Sculta's output wasn't recognised (expected 'query: section(..): loops=.. area=..' "
               "and 'query: clearance(a, b): CLEAR min_dist=..' lines); check by hand and update check_spec.py")

    for name, h in sorted(plan["holes"].items()):
        s_in, s_out = sec(name, h["in"]), sec(name, h["below"])
        label = f"{name}: {h['n']} blind hole(s) {h['depth']:g} deep from the {h['from']}"
        if s_in is None or s_out is None:
            fails.append(f"{label}: can't check: {unknown}")
            continue
        found = s_in[0] - s_out[0]
        if found != h["n"]:
            fails.append(f"{label}: sections just inside and just past the holes' end (z {h['in']:g}, "
                         f"{h['below']:g}) differ by {found} hole(s): too shallow, too deep or missing")
            continue
        note = f"{label}: found"
        if _is_num(h["diameter"]):
            d = 2 * math.sqrt(max(s_out[1] - s_in[1], 0) / h["n"] / math.pi)
            if abs(d - float(h["diameter"])) > tol:
                fails.append(f"{label}: diameter {d:.2f} (from section areas) vs spec {h['diameter']:g} "
                             f"(off {d - float(h['diameter']):+.2f} mm)")
                continue
            note += f", diameter {d:.2f} (from section areas; facets make it read a little small)"
        notes.append(note)

    for o in plan["openings"]:
        i, name, zs, w = o["i"], o["part"], o["zs"], o["wall"]
        label = f"{name}: opening on {o['on']} at height {o['centre_height']:g}"
        full = [sec(f"_atelier_o{i}", z) for z in zs]
        half = [sec(f"_atelier_oh{i}", z) for z in zs]
        if None in full or None in half:
            fails.append(f"{label}: can't check: {unknown}")
            continue
        (c_loops, c_area), lo_in, hi_in, lo_out, hi_out = full
        notch = o.get("notch")
        if notch:
            label = f"{name}: notch in the rim on {o['on']} from height {o['centre_height'] - o['height'] / 2:g}"
        refs = [k for k in ((3,) if notch else (3, 4)) if full[k][0] == 1]
        ref = min(refs, key=lambda k: full[k][1]) if refs else None
        problems = []
        if c_loops < 2:
            cut = ref is not None and full[ref][1] - c_area > 0.01 * w
            problems.append("doesn't go through the wall at its centre height"
                            + (" (cut, but closed)" if cut else " (no cut there: missing, or at another height)"))
        else:
            for k, where in ((1, "bottom"), (2, "top")):
                if full[k][0] < 2:
                    problems.append(f"closed at z {zs[k]:g}, inside its {where} edge: shorter than spec "
                                    f"height {o['height']:g}, or off centre")
            for k, where in ((3, "below"),) + (() if notch else ((4, "above"),)):
                if full[k][0] >= 2:
                    problems.append(f"still open at z {zs[k]:g}, {where} its edge: taller than spec height "
                                    f"{o['height']:g}, or off centre")
                elif full[k][0] == 0:
                    problems.append(f"runs out of the part {where} it (nothing at z {zs[k]:g})")
        if problems:
            fails += [f"{label}: {p}" for p in problems]
            continue
        if ref is None:
            fails.append(f"{label}: can't measure its width: no closed wall section next to it")
            continue
        width = (full[ref][1] - c_area) / w
        half_w = (half[ref][1] - half[0][1]) / w
        # the half slice starts at the spec centre, so this is how far the cut sits from it
        offset = o["offset"] + half_w - width / 2
        if abs(width - o["width"]) > tol:
            fails.append(f"{label}: width {width:.2f} vs spec {o['width']:g} (off {width - o['width']:+.2f} mm)")
        elif abs(offset - o["offset"]) > tol:
            fails.append(f"{label}: its centre is {offset:+.2f} mm along the wall from its middle "
                         f"vs spec {o['offset']:+g}")
        else:
            notes.append(f"{label}: through the wall, width {width:.2f}, height {o['height']:g} "
                         + ("(open up to the rim, closed just below it)" if notch
                            else "(open inside its edges, closed just past them)")
                         + f", centre {offset:+.2f} along the wall")

    for item in plan["overlaps"]:
        label = item["label"]
        if item.get("overlap_part"):
            q = qparts.get(item["overlap_part"])
            if not q or not q.get("size"):
                fails.append(f"{label}: can't check max_depth: Sculta made no overlap of {item['a']} and "
                             f"{item['b']} (do they overlap?)")
            else:
                # how deep across the faces that meet: up/down for a top, bottom or inner_bottom
                # contact, else the thinner of the overlap's two flat sizes (x, y)
                depth = q["size"][2] if item.get("upright") else min(q["size"][:2])
                along = "its height (z)" if item.get("upright") else "the overlap's thinner flat size (x or y)"
                if depth > float(item["max_depth"]) + FLUSH:
                    fails.append(f"{label}: they overlap {depth:.2f} mm deep ({along}) vs "
                                 f"max_depth {item['max_depth']:g}")
                else:
                    notes.append(f"{label}: overlap {depth:.2f} mm deep (max_depth {item['max_depth']:g})")
        for oth, hol, helper in item["inside"]:
            q = qparts.get(helper) if helper else None
            res = clearances.get((oth, helper)) if helper else None
            if not q or q.get("components") != 1 or res is None:
                fails.append(f"{label}: can't check that {oth} stays out of the inside of {hol}"
                             + (": its inside couldn't be modelled as one space (straight walls are assumed)"
                                if q and q.get("components") != 1 else f": {unknown}"))
            elif res[0] != "CLEAR" or res[1] <= FLUSH:
                fails.append(f"{label}: {oth} reaches the inside of {hol} (it comes through the wall or floor)")
            else:
                notes.append(f"{label}: {oth} stays {res[1]:.2f} mm clear of the inside of {hol}")

    cap = plan["capacity"]
    if cap:
        q = qparts.get(cap["helper"]) if cap["helper"] else None
        label = f"capacity of {cap['part']} filled to {cap['below']:g} below the rim"
        if not q or q.get("components") != 1 or not _is_num(q.get("volume")):
            fails.append(f"{label}: can't measure: its inside couldn't be modelled as one space "
                         "(straight walls are assumed)" if q else f"{label}: can't measure: {unknown}")
        else:
            ml = q["volume"] / (unit_per_m / 100) ** 3
            if abs(ml - cap["ml"]) > cap["tol"]:
                fails.append(f"{label}: {ml:.0f} ml vs spec {cap['ml']:g} ml (off {ml - cap['ml']:+.0f} ml, "
                             f"tolerance {cap['tol']:g})")
            else:
                notes.append(f"{label}: {ml:.0f} ml (spec {cap['ml']:g} ± {cap['tol']:g})")
    return fails, notes


def run_queries(spec, built, script, unit_per_m=1000, flush_pairs=None):
    """Measure hollow parts, blind holes, openings, overlaps and capacity with one query-only
    eval of a temporary copy of the script. Returns (fails, notes, hollow)."""
    plan = hollow_queries(spec, built)
    ct = chord_tolerance(Path(script).read_text(encoding="utf-8")) if script is not None else CHORD_DEFAULT
    flines, fplan = feature_queries(spec, built, ct)
    clines, cplan = contact_area_queries(spec, built, flush_pairs)
    plines, pplan = hole_probe_queries(spec, built)
    clines = clines + plines
    needs = list(plan) + list(fplan["holes"]) + [o["part"] for o in fplan["openings"]] + \
        [i["label"] for i in fplan["overlaps"]] + ([fplan["capacity"]["part"]] if fplan["capacity"] else [])
    if not needs and not clines:
        return [], [f"{i['label']}: touching area not measured: {i['skip']}" for i in cplan], {}
    if script is None:
        return [f"{n}: can't check wall, holes, openings, overlap depth or capacity without the script"
                for n in needs], ["contact areas not measured (no script)"] if cplan else [], {}
    flines = flines + clines
    text = Path(script).read_text(encoding="utf-8")
    lines = [f"_atelier_q{i} = section({name}, {z:.4f})"
             for i, (name, z) in enumerate((n, z) for n, q in plan.items()
                                            for z in q["floor"] + q["wall"] + [q["rim"]])]
    for n, q in plan.items():
        for side, helper, src in q["strips"]:
            lines.append(f"{helper} = {src}")
            lines += [f"{helper}_q{k} = section({helper}, {z:.4f})" for k, z in enumerate(q["wall"])]
    with temp_folder() as tmp:
        copy = Path(tmp) / Path(script).name
        copy.write_text(text + "\n\n# check_spec.py: measuring queries\n" + "\n".join(lines + flines) + "\n",
                        encoding="utf-8")
        proc = subprocess.run([*SCULTA, "eval", "--json", str(copy)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    try:
        data = json.loads(proc.stdout)
        out, qparts = data.get("text", ""), data.get("parts") or {}
    except (json.JSONDecodeError, AttributeError):
        data, out, qparts = {}, "", {}
    tol = chord_tolerance(text) + WALL_MARGIN
    sections = parse_sections(out)
    fails, notes, hollow = measure_hollow(spec, built, plan, sections, tol, parse_section_sizes(out)) \
        if plan else ([], [], {})
    f2, n2 = measure_features(spec, built, fplan, sections, parse_clearances(out), qparts,
                              float(spec.get("tolerance", TOLERANCE)), unit_per_m)
    if out:
        f3, n3 = measure_contact_areas(cplan, qparts)
        f4, n4 = measure_hole_probes(pplan, qparts, parse_clearances(out))
        f2, n2 = f2 + f3 + f4, n2 + n3 + n4
    if not out and (flines or lines):
        f2.insert(0, f"can't run the measuring queries: Sculta {(data.get('error') if isinstance(data, dict) else '') or proc.stderr.strip() or 'gave no output'}")
    return fails + f2, notes + n2, hollow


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
    cups and open boxes, blind holes, openings, overlap depth and capacity; notes, if given, collects lines worth showing on a pass too."""
    fails = []
    notes = [] if notes is None else notes
    set_units(spec.get("units", "mm"))
    tol = float(spec.get("tolerance", TOLERANCE))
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

    fails += check_genus(spec, built, notes)
    flush_pairs = {frozenset((c["a"], c["b"])) for c in lint.get("contacts", []) if c.get("kind") == "FlushContact"}
    hollow_fails, hollow_notes, hollow = run_queries(spec, built, script,
                                                     UNIT_PER_M.get(spec.get("units", "mm"), 1000), flush_pairs)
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
        # a measured floor top is only known to within half a FLOOR_STEP
        flush = FLUSH + (FLOOR_STEP / 2 if "inner_bottom" in (a_face, b_face) else 0)
        if not c.get("overlap") and za is not None and zb is not None and abs(za - zb) > flush:
            fails.append(f"{label}: {a}.{a_face} at z {za:.4g} but {b}.{b_face} at z {zb:.4g}"
                         + (" (it floats above the floor inside)" if "inner_bottom" in (a_face, b_face)
                            and za > zb else ""))
        if "inset_from_edge" in c:
            fails += check_inset(c, label, a, b, built, spec_parts, tol, b_face, hollow)
        if "inset_x" in c or "inset_y" in c:
            fails += check_inset_box(c, label, a, b, built, spec_parts, tol, hollow)

    for pair, found in kinds.items():
        touched |= pair
        if found["kind"] == "Intersecting" and pair not in declared:
            fails.append(f"{' and '.join(sorted(pair))}: intersect, and the spec doesn't say they overlap")
    for name in sorted(set(built) - touched):
        if not (spec_parts.get(name) or {}).get("free_standing"):
            fails.append(f"{name}: touches nothing")
    return fails


def check_inset(c, label, a, b, built, spec_parts, tol, b_face=None, hollow=None):
    """inset_from_edge under a disc (from its rim) or on a cup's inner_bottom (from its inside wall)."""
    shape = resolved_shape(spec_parts.get(b, {}), spec_parts)
    cup = shape == "cup" and b_face == "inner_bottom"
    if shape != "disc" and not cup:
        return [f"{label}: can't check inset_from_edge unless {b} is a disc (or it stands on a cup's inner_bottom)"]
    to = c.get("inset_to")
    if to not in ("outer_face", "center"):
        return [f"{label}: inset_to must be outer_face or center, not {to!r}"]
    centre = lambda p: [(built[p]["bbox_min"][i] + built[p]["bbox_max"][i]) / 2 for i in (0, 1)]
    (ax, ay), (bx, by) = centre(a), centre(b)
    rim = (built[b]["size"][0] + built[b]["size"][1]) / 4
    if cup:
        wall = (hollow or {}).get(b, {}).get("wall")
        if wall is None:
            return [f"{label}: can't check inset_from_edge: the wall of {b} wasn't measured"]
        rim -= wall
    got = rim - math.hypot(ax - bx, ay - by)
    if to == "outer_face":
        got -= (built[a]["size"][0] + built[a]["size"][1]) / 4
    want = float(c["inset_from_edge"])
    if abs(got - want) > tol:
        return [f"{label}: inset_from_edge ({to}) {got:.2f} vs spec {want:g} (off {got - want:+.2f} mm)"]
    return []


def check_inset_box(c, label, a, b, built, spec_parts, tol, hollow):
    """inset_x / inset_y on an open_box's inner_bottom: the gap from the part to the nearest inner
    wall along x and along y (0 = touching that wall), using the box's measured wall."""
    wall = (hollow or {}).get(b, {}).get("wall")
    if wall is None:
        return [f"{label}: can't check inset_x / inset_y: the wall of {b} wasn't measured"]
    sides = (hollow or {}).get(b, {}).get("sides") or {}
    fails = []
    for key, k in (("inset_x", 0), ("inset_y", 1)):
        if key not in c:
            continue
        ax = "xy"[k]
        lo = built[b]["bbox_min"][k] + sides.get(f"-{ax}", wall)
        hi = built[b]["bbox_max"][k] - sides.get(f"+{ax}", wall)
        got = min(built[a]["bbox_min"][k] - lo, hi - built[a]["bbox_max"][k])
        want = float(c[key])
        if abs(got - want) > tol:
            fails.append(f"{label}: {key} {got:.2f} (gap to the nearest inner wall along {'xy'[k]}) vs spec "
                         f"{want:g} (off {got - want:+.2f} mm)")
    return fails


# Every constant above marked "mm" is in millimetres; set_units puts them in the spec's units
# (Sculta's numbers are in the script's units, which match the spec's). A spec's own
# `tolerance` is already in its units.
MM_CONSTANTS = {k: globals()[k] for k in ("FLUSH", "CHORD_DEFAULT", "TOLERANCE", "FLOOR_STEP", "FLOOR_SEARCH",
                                          "WALL_STRIP", "WALL_MARGIN", "PROBE_PAST", "CONTACT_PUSH", "FACE_DEPTH")}


def set_units(unit):
    """Set the mm constants for a spec in `unit` (mm when it isn't known). Returns model units per mm."""
    per_mm = UNIT_PER_M.get(unit, 1000) / 1000
    globals().update({k: v * per_mm for k, v in MM_CONSTANTS.items()})
    return per_mm


def main(argv=None):
    utf8_output()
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
    with temp_folder() as tmp:
        glb = Path(tmp) / "check.glb"
        proc = subprocess.run([*SCULTA, "eval", "--json", "--critique", "--scene", "--out", str(glb),
                               str(script)], capture_output=True, text=True, encoding="utf-8", errors="replace")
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
