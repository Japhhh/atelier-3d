---
name: atelier
description: Build and revise 3D models as named, measured, checked parts using a parametric Sculta script. Use whenever the user asks to make, change or export a 3D model, part, object, enclosure or printable (STL/GLB/STEP/3MF/OBJ/Blender/CAD), or gives feedback on one.
argument-hint: <object to model, or feedback on the current model>
---

# Atelier — part-based 3D modelling

Never write mesh files (STL/OBJ/GLB) by hand as raw vertex numbers. Every model is a **spec**
plus a **parametric Sculta script** built from **named parts placed by relationship**, and every
build is **checked and rendered before the user sees it**.

Each model lives in `models/<name>/`:

| File | Purpose |
|---|---|
| `spec.yaml` | Agreed sizes, parts and contacts. The contract the build is checked against |
| `<name>.sculta` | The model. Source of truth |
| `decisions.json` | Locked, accepted values and the change history |
| `feedback/` | Feedback received from the user or Atelier Studio |

Generated files go to `exports/<name>/` (git-ignored).

Before writing your first script in a session, read the language reference:
`npx -y -p sculta-3d sculta spec` (plus `--topic scene` for multi-part work).

## The loop

### 1. Spec (new models only)

Don't build until sizes are agreed. Ask, in one short message:
- Overall size, or one key dimension, in mm.
- One real reference object for scale ("same height as a standard mug, 95 mm").
- Anything that must fit or connect to something real (a screw size, a shelf depth, a phone).

Make reasonable assumptions for everything else and state them. Write `spec.yaml`:

```yaml
name: stool
units: mm
reference: "dining chair seat height, ~450 mm"
overall: { height: 450, width: 300, depth: 300 }
parts:
  seat:  { shape: disc, diameter: 300, thickness: 25, edge_fillet: 0 }
  leg_1: { shape: rod, diameter: 28, length: 425 }
  leg_2: { same_as: leg_1 }
  leg_3: { same_as: leg_1 }
contacts:
  - { a: leg_1.top, b: seat.bottom, inset_from_edge: 35, inset_to: outer_face }
  - { a: leg_2.top, b: seat.bottom, inset_from_edge: 35, inset_to: outer_face }
  - { a: leg_3.top, b: seat.bottom, inset_from_edge: 35, inset_to: outer_face }
  - { a: leg_1.bottom, b: floor }
  - { a: leg_2.bottom, b: floor }
  - { a: leg_3.bottom, b: floor }
tolerance: 1.0   # mm, for size checks
```

Spec rules, because `check_spec.py` reads this file and fails on anything it can't check:
- Keep this flow style: top-level `key: value`, one nested level, single-line `{ ... }` maps.
- Shapes and their sizes: `disc` (diameter, thickness), `rod` (diameter, length),
  `box` (width, depth, height). `same_as: <part>` copies another part's sizes.
- Contacts are `a: <part>.<face>, b: <part>.<face>` or `b: floor`. `top`/`bottom` faces are also
  checked for height. `overlap: true` allows a deliberate intersection (peg in hole).
- `inset_from_edge` (only under a `disc`) needs `inset_to`: `outer_face` (rim to the part's
  nearest surface) or `center` (rim to its axis). Always state which one.
- `free_standing: true` on a part allows it to touch nothing.

Show the spec as a short table (part, sizes, touches) and get a yes before building.

### 2. Script

Write `models/<name>/<name>.sculta`:
- First line `units("mm")`, second line `pivot("base")` so each part's origin sits at its own
  bottom centre and its real position goes in the object's Location. Without it every origin
  is at the world origin. Override per part with `| pivot("center")` or `| pivot((x,y,z))`,
  set last in the pipe (e.g. a hinge point).
- All sizes as named parameters at the top, named `<part>_<property>` to match the spec.
- One named part per spec part, with the same names. Never `add()` separate parts together,
  because merging destroys editability.
- **Place by relationship.** Derive each position from the parameters of the part it touches
  (`z0=seat_height - seat_thickness`, `| on(base)`, `| align(...)`). Never type a contact
  position in as a free number.
- Helpers and cutters start with `_` so they don't export.
- Give each part its own `mat("<part>", color=...)` so parts are distinguishable.
- Through-cuts: make the cutter taller than the solid. Joins within one part: overlap slightly.
- Round parts: pick segments from a chord tolerance, not a fixed number, so small parts aren't
  dense and large ones aren't faceted. 0.2 mm is half an FDM nozzle width (28 mm rod → 20,
  300 mm disc → 64). Rounding up to a multiple of 4 keeps bounding boxes exact:
  ```
  chord_tolerance = 0.2
  def _segs(r) = -(-(pi / acos(1 - chord_tolerance / r)) // 4) * 4
  leg_1 = cyl(leg_diameter / 2, leg_length, segs=_segs(leg_diameter / 2))
  ```

### 3. Build and check (before the user sees anything)

```bash
npx -y -p sculta-3d sculta eval --strict --critique --scene \
  --out exports/<name>/<name>.glb --render exports/<name>/<name>.png models/<name>/<name>.sculta
python3 <skill dir>/scripts/check_spec.py models/<name>/spec.yaml
```

`<skill dir>` is the folder this SKILL.md is in. `check_spec.py` runs Sculta once and prints
`PASS` (exit 0) or `FAIL` (exit 1) with one line per problem. Exit 2 means the spec couldn't be
read or the script didn't build. The build passes only on `PASS`. The checker requires:
- Every part watertight and manifold, and built parts matching spec parts one to one.
- Every part's exported origin inside or on its own bounding box (read from a GLB export).
- Every part's size, and the overall size, within `tolerance`.
- Every spec contact flush. Watch for `no contact`: Sculta's lint stays silent on gaps of
  0.3 mm or more, so a floating part only shows up as a missing contact. Top/bottom faces
  must meet at the same height, insets must match, floor contacts must sit at z = 0.
- No intersecting parts unless the contact says `overlap: true`.
- No part touching nothing, unless it's `free_standing: true`.

It doesn't check edge fillets or anything else that doesn't change a bounding box, so look at
the render for those. To measure a gap it reports, add `_c = clearance(a, b)` to the script;
eval prints `query: clearance(a, b): CLEAR min_dist=...`.

If it fails, fix the script and rebuild. Don't show the user a failing build. After 3 failed
attempts, stop and report exactly which check fails and why.

### 4. Show

Show the rendered preview image, then a short check summary:

| Part | Spec | Measured | Status |
|---|---|---|---|

Follow it with one line on contacts ("6/6 contacts touching, no overlaps").

### 5. Feedback

Turn every comment into explicit addressed edits, and confirm them before rebuilding:

> "rounder edge on the seat" → `seat.edge_fillet 0 → 8 mm`. Go ahead?

- If you can't tell which part a comment refers to, ask using part names. Never guess from pixels.
- Before editing, check `decisions.json`. If an edit would change a locked value (directly, or by
  moving a part that touches a locked part), say so and ask before unlocking it.
- Change parameters, not structure, wherever possible. Rebuild only what changed, then re-run
  step 3 in full. Show a before/after line for each edited value.

Feedback from Atelier Studio arrives as JSON in `feedback/` with part, face, point (mm) and
comment fields. Treat it the same way.

### 6. Decisions

When the user accepts a value or a whole round, record it in `decisions.json`:

```json
{
  "locked": { "seat.diameter": 300, "seat_height": 450, "leg_1.inset_from_edge": 35 },
  "history": [
    { "round": 2, "edits": ["seat.edge_fillet 0 -> 8"], "accepted": true }
  ]
}
```

Then suggest a git commit whose message lists the edits.

### 7. Export

Export with `--scene` so parts stay separate, in the format for where the model is going.
One run can write several formats: `--out a.glb,a.step,a.3mf`.

| Destination | Format | Why |
|---|---|---|
| Blender | `.glb` or `.blend` | Named objects per part, origins from `pivot`, metres. All triangles |
| Blender, for editing the mesh | `.obj` too | Quads on the sides and one n-gon per cap, but **no origins** (all at 0,0,0) and raw mm numbers (scale 0.001 on import) |
| AutoCAD, Fusion, FreeCAD, SolidWorks | `.step` | Real solids per part, push/pull editable |
| 3D printer / slicer | `.3mf` | Keeps parts and units. No per-part origins |
| STL-only tools | `.stl` | Last resort. Merges all parts into one mesh, so say so |

Checked in Blender 5.1 with sculta 0.4.7: GLB and `.blend` are always triangulated (glTF only
stores triangles), and only those two keep the `pivot` origins. No format gives both quads and
origins, so for Blender send the GLB, and add the OBJ when the person wants to edit topology.

Always tell the user that the `.sculta` script is the editable master copy, and that changes
should go through it, not through the exported file.
