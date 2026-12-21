# Sculta-Pipe cheat sheet for Atelier

Checked against **sculta 0.4.7** on 2026-12-21. Every line here was run with
`npx -y -p sculta-3d@0.4.7 sculta eval --strict --critique --scene --json`. Full reference:
`sculta spec`, plus `sculta spec --topic deform|curves|uv|remesh|scene`.

## Script basics

```
units("mm")          # first line, always (default unit is metres)
pivot("base")        # every part's exported origin at its bottom centre
seat_height = 300    # parameter (scalars never export; only named meshes are parts)
_r = seat_height / 2 # _prefix = helper: _meshes never export
def _segs(r) = -(-(pi / acos(1 - 0.2 / r)) // 4) * 4    # one-line functions, defaults ok:
def _post(x, h=10) = cyl(2, h, z0=0, at=(x, 0, 0))      # _post(10, h=20)
body = cyl(40, 90, z0=0)
  | cut(cyl(36, 90, z0=6))     # a pipe may continue on lines that start with |
  | mat("body", color=(0.93, 0.91, 0.86))
```

- `#` comments. `//` is floor division, `%` modulo, **no `**`** (`unexpected '*'`); math: `sqrt sin cos tan asin acos
  atan atan2 abs pi`. Angles in `rot` are **degrees**; trig functions take radians.
- Every named mesh is a part. `del("name")` removes one.
- Lists: `[e for i in range(n)]`, `[e for (x, y) in pairs]`, `+` joins lists, `len`, `sum`.
- Unknown ops fail with the accepted list (`unknown pipeline op 'fillet'; accepted: ...`).
  Some aliases exist (`cylinder`, `height=`); stick to the names below.

## Primitives

All are **centred on their placement point** unless `z0=` is given. `at=(x, y, z)` moves the
centre; `z0=Z` puts the bottom at Z (it overrides `at`'s z). `rot=(rx, ry, rz)` (degrees)
rotates about the part's own centre.

| Call | Meaning (sizes are radii unless said) |
|---|---|
| `box(sx, sy, sz)` | full sizes (not half) |
| `cyl(r, h, segs=32, axis=z)` | **radius**, height. `axis=x\|y` lays it down. Vertex at 0°, so `segs` a multiple of 4 keeps the bbox exactly 2r |
| `cone(r0, r1, h, segs=32)` | r0 = bottom radius, r1 = top |
| `sphere(r, segs=32, rings=)`, `icosphere(r, subdiv=1)` | |
| `torus(R, r, segs=32, rings=)` | R = ring radius to tube centre, r = tube radius; lies flat in XY |
| `pipe(ro, ri, h)` | open tube (no bottom), outer/inner radius |
| `revolve([(r, z), ...], segs=32)` | lathe a profile around Z; best for mugs, bottles, knobs |
| `extrude2d([(x, y), ...], z0, z1, holes=[[...]])` | plate with holes, no boolean needed |
| `arc_tube(center=, rx=, rz=, start=-90, end=90, r=)` | tube along an XZ ellipse; -90 = bottom, 90 = top, bulges to +X: a mug handle. Flat end caps |
| `tube([(x,y,z), ...], r=)`, `sweep(profile, path)`, `loft`, `bezier`, `nurbs` | see `--topic curves` |
| also | `sheet gear thread text3d` |

Segments: pick from a chord tolerance (SKILL.md step 2), e.g. `segs=_segs(r)`.

## Operations (`part | op(...)`)

| Op | Notes |
|---|---|
| `add(b, at=)`, `cut(b, at=)`, `intersect(b)`, `union([a, b, ...])` | booleans; `at=` places the tool |
| `bevel(edges, w, segs=1)` | the only fillet/chamfer: `segs=1` chamfer, `segs≥3` round. edges: `vertical top_rim bottom_rim outer_rim sharp all between(a, b)`. There is no `fillet()` |
| `shell(t, open_top=true)` | hollow a solid with wall t (hollow box, cup); `solidify(t)` is the safer offset for curved shapes |
| `move(x, y, z)` | relative move |
| `rot(rx, ry, rz)`, `scale(sx, sy, sz)`, `mirror(x\|y\|z)` | **about the world origin**, see pitfalls |
| `on(base)` | sets z only: bottom of this part on top of `base`. x/y unchanged |
| `align(x\|y\|z, min\|center\|max, val)`, `align_z0(z)` | put that side of the bbox at val |
| `array(n, (dx, dy, dz))`, `radial(n, r=)` | copies **inside one part** (several shells); `radial` spins about the world Z axis |
| `extrude(faces, d)`, `inset(faces, amt, depth=0)` | faces: `top bottom sides all` |
| `mat(name, color=(r,g,b[,a]), metallic=0, roughness=0.5, ...)` | one material per part, named after the part |
| `pivot("base"\|"center"\|(x, y, z))` | per-part origin, set last in the pipe |
| `group("path")`, `smooth(35)`, `flat()`, `subsurf()`, `remesh()`, `bisect()` | |

## Queries (printed as `query:` lines; with `--json` they are only in the `text` field)

```
_c = clearance(a, b)   # query: clearance(a, b): CLEAR min_dist=0.5000 closest_a=[..] closest_b=[..]
                       #   or: CONTACT (min_dist=0.0000, aabb_gap=[..]) when touching
_s = section(p, 50)    # query: section(p, z=50.000): loops=2 area=948.9 perim=476.8 xy=[..]..[..] size=[..]
_f = features(p)       # planes, bores, symmetry, wall_min / wall_med (thin-wall check)
```

`section` loops: 1 = solid slice, 2 = a wall around a hole (a mug above its floor).

## Build output (`--json`)

`{ok, error?, boolean_approximate, parts, warnings, text, lint, diff}`. `lint` is there only with
`--critique`, and the plain-text output (no `--json`) doesn't print contacts at all: read contacts
from `check_spec.py`.
- `parts[name]`: `size`, `bbox_min`, `bbox_max`, `watertight`, `non_manifold_edges`,
  `components`, `genus`, `volume`, `verts`, `tags`. A mug and a hollow box are `genus 0`,
  a ring/pipe `genus 1`. `components > 1` means one part has separate pieces.
- `warnings`: e.g. `bevel: width=1.5 clamped to 0.1012 to fit edge geometry`. Read them: a
  clamped bevel does not fail the build.
- On error: `{"ok": false, "error": "line 6: | shell(): solidify thickness (2) inverts offset
  faces / self-intersects; reduce thickness"}`, exit 1. Exit 3 = `--strict` manifold check failed.
- `lint.contacts`: list of `{a, b, kind, min_distance}`, kinds `FlushContact`, `NearGap`,
  `Intersecting`; `lint.text` ends `contacts: a<->b=CONTACT, a<->c=NEAR_GAP(0.0090), b<->d=INTERSECTING`.
- `lint.findings` codes seen: `PART_INTERSECTION` (overlap), `GRAZING_GAP` (hairline gap),
  `FLOATING_SHELL` (one part in several pieces). All are `warn`: exit code stays 0.
- **Gaps above the NEAR_GAP threshold appear nowhere**: no pair, no finding. The threshold is
  about 0.0003 × the diagonal of the pair's combined bbox (measured: 0.015 mm for two 20 mm
  cubes side by side, 0.12 mm for a 20 mm cube on a 300 × 300 plate). A floating part is a
  missing pair. The floor is not a part: check `bbox_min[2] == 0` instead.

## Parts, export, instances

- `--scene` exports every named part (GLB nodes / OBJ `o name` / 3MF objects / STEP solids).
  Without it only the last-modified part exports. `.stl` is one merged mesh.
- A **bare list is not a part**: `x = [box(..) for i in range(3)]` is silently dropped.
  `x = union([...])` or `[...] | mat(..)` makes one part (several shells if they don't touch).
- `inst(proto, at=[...])` makes instances: they are not in `--json` `parts`, get no contact
  checks, and only show as `instances: 2 (1 proto: peg x2)`. check_spec fails them. Atelier
  builds every copy as a named part from a `def` helper instead (`leg_1 = _leg(0)`).
- GLB is glTF Y-up in metres; Sculta's Z-up mm is converted on export. Without `pivot`,
  identical meshes are de-duplicated and node origins land wherever the shared mesh puts them.

## Pitfalls (all observed)

| Pitfall | Do instead |
|---|---|
| `\| rot()`, `\| scale()` act about the world origin: a box at y=100 rotated 45° about z ends up at (-71, 71) | build at the origin then `move`, or use the primitive's `rot=` (own centre) |
| `\| mirror(x)` keeps the original **and** adds the mirror: one part, 2 shells | build each side as its own named part |
| `on(base)` doesn't centre x/y | give `at=` from the base's parameters, then `\| on(base)` |
| `bevel` after `cut`/`shell` is clamped to ~0.1–0.5 mm (triangulated caps) | bevel the solid first, then cut; or use `revolve` with a rounded profile |
| `bevel(all, ..)` on a cylinder rounds the facet edges too and shrinks the diameter (80 → 79.78) | name the rim: `top_rim`, `bottom_rim` |
| `bevel(bottom_rim, 2) \| shell(2)` fails (`solidify thickness (2) inverts offset faces`) | keep the bevel radius larger than the wall (`bevel(bottom_rim, 4) \| shell(2)` works) |
| `shell(t)` corners are slightly thinner than t on rounded boxes (2 → 1.96) | check `features(p)` wall_min if it matters |
| Cutting the whole height in the middle (`cut(box(20,20,10))` centred) splits a part in two, no error | look at `components` |
| `add` of parts that only touch (tangent cylinders) gives 2 components | overlap joins within a part slightly |
| Through-cut cutter exactly as tall as the solid | make cutters longer than the solid (e.g. `wall * 3`) |
| Handles/bosses joined to a body as separate parts lint as `INTERSECTING` | intended: mark the contact `overlap: true` in spec.yaml |
| `revolve` always closes the profile to the axis: `revolve([(5,0),(10,0),(10,10),(5,10)])` is a solid disc (volume 3121), not a ring (2356); a pot profile starting at the drain radius silently has no drain | revolve from r = 0, then `cut` a cylinder for a ring or a hole on the axis; check genus |
| Which way `rot` turns an axis isn't obvious; `rot(0, 90, 0)` maps (x, y, z) to (z, y, −x) | to lay an `extrude2d` profile into the y–z plane (a wall plate): `extrude2d([(-z, y), ...], x0, x1) \| rot(0, 90, 0)`; since `\| rot` turns about the world origin, write the profile in final coordinates and check the bbox |

## Recipe 1: mug body with a bottom (verified: watertight, genus 0, 1 component)

```
units("mm")
pivot("base")
body_diameter = 80
body_height = 90
body_wall = 4
body_bottom_thickness = 6
chord_tolerance = 0.2
def _segs(r) = -(-(pi / acos(1 - chord_tolerance / r)) // 4) * 4
_r = body_diameter / 2
body = cyl(_r, body_height, segs=_segs(_r), z0=0)
  | bevel(bottom_rim, 2, segs=3)     # round the solid before cutting
  | cut(cyl(_r - body_wall, body_height, segs=_segs(_r), z0=body_bottom_thickness))
  | mat("body", color=(0.93, 0.91, 0.86))
```
`section(body, 50)` gives `loops=2` (a wall). For a rounded rim, revolve the wall profile
instead (also verified; `t` wall, `h` height, `b` floor; `models/mug/mug.sculta` does this):
```
_lip = [(_r - t/2 + t/2 * cos(pi * i / 6), h - t/2 + t/2 * sin(pi * i / 6)) for i in range(7)]
body = revolve([(0, 0), (_r, 0)] + _lip + [(_r - t, b), (0, b)], segs=_segs(_r))
```
Handle: `arc_tube(center=(_r - body_wall / 2, 0, mid_z), rx=reach, rz=half_span, r=tube_r)`,
centre inside the wall so both ends are buried (`INTERSECTING` with body, `overlap: true`).

## Recipe 2: rounded box shell with a lid on it (verified: both watertight, `base<->lid=CONTACT`)

```
units("mm")
pivot("base")
base_width = 80
base_depth = 50
base_height = 30
base_wall = 2
corner_radius = 6
lid_thickness = 3
base = box(base_width, base_depth, base_height, z0=0)
  | bevel(vertical, corner_radius, segs=4)
  | shell(base_wall, open_top=true)
  | mat("base", color=(0.30, 0.32, 0.36))
lid = box(base_width, base_depth, lid_thickness, z0=0)
  | bevel(vertical, corner_radius, segs=4)
  | on(base)
  | mat("lid", color=(0.62, 0.65, 0.70))
```
Same result with an explicit cavity: `| cut(box(w - 2*wall, d - 2*wall, h, z0=wall) |
bevel(vertical, corner_radius - wall, segs=4))` (equal volume). Use the cut form when the
floor and wall thickness differ. Holes/slots: cut cylinders with `axis=x` and a length of
`wall * 3`; plates with many holes: `extrude2d(..., holes=)`.

## Recipe 3: placed by relationship (verified: 3 × `leg_n<->seat=CONTACT`, legs at z=0)

```
units("mm")
pivot("base")
seat_diameter = 300
seat_thickness = 25
leg_diameter = 28
leg_length = 275
leg_inset_from_edge = 35
_d = seat_diameter / 2 - leg_inset_from_edge - leg_diameter / 2
def _leg(i) = cyl(leg_diameter / 2, leg_length, segs=20, z0=0, at=(_d * cos(i * 2 * pi / 3), _d * sin(i * 2 * pi / 3), 0))
leg_1 = _leg(0) | mat("leg_1", color=(0.35, 0.25, 0.18))
leg_2 = _leg(1) | mat("leg_2", color=(0.40, 0.28, 0.20))
leg_3 = _leg(2) | mat("leg_3", color=(0.30, 0.22, 0.16))
seat = cyl(seat_diameter / 2, seat_thickness, segs=64) | on(leg_1) | mat("seat", color=(0.72, 0.52, 0.32))
```
Either derive z from parameters (`z0=leg_length`, as `models/stool/stool.sculta` does) or
stack with `on()`; never type the contact height as a bare number.
