---
name: atelier
description: Build and revise 3D models as named, measured, checked parts using a parametric Sculta script. Use whenever the user asks to make, change or export a 3D model, part, object, enclosure or printable (STL/GLB/STEP/3MF/OBJ/Blender/CAD), or gives feedback on one.
argument-hint: <object to model, or feedback on the current model>
---

# Atelier — part-based 3D modelling

Never write mesh files (STL/OBJ/GLB) by hand as raw vertex numbers. Every model is a **spec**
plus a **parametric Sculta script** built from **named parts placed by relationship**, and every
build is **checked before the user sees it**, in Atelier Studio.

Each model lives in `models/<name>/`:

| File | Purpose |
|---|---|
| `spec.yaml` | Agreed sizes, parts and contacts. The contract the build is checked against |
| `<name>.sculta` | The model. Source of truth |
| `decisions.json` | Locked, accepted values and the change history |
| `feedback/` | Feedback received from the user or Atelier Studio |
| `reference/` | Images the user gave (photos, sketches, drawings), when the model is made from one |

Generated files go to `exports/<name>/` (git-ignored).

On Windows, type `python` (or `py`, if that isn't found or opens the Microsoft Store) where these
instructions say `python3`, and run the multi-line commands in Git Bash. `sips` is macOS only.

Before writing your first script in a session, read the language reference:
`npx -y -p sculta-3d@0.4.7 sculta spec` (plus `--topic scene` for multi-part work).
Without internet, type `node studio/node_modules/sculta-3d/bin/sculta.mjs` where these instructions say
`npx -y -p sculta-3d@0.4.7 sculta` (in the Atelier project, once Studio is set up).

If you aren't Claude Code, read `AGENTS.md` in the top folder of the Atelier project too: it says how to
listen to Studio when nothing wakes you, and how to give Studio your name.

## The loop

### 1. Spec (new models only)

Don't build until sizes are agreed. If the user gave an image (photo, sketch or drawing), follow
**From an image** below. Otherwise ask, in one short message:
- Overall size, or one key dimension, in mm.
- One real reference object for scale ("same height as a standard mug, 95 mm").
- Anything that must fit or connect to something real (a screw size, a shelf depth, a phone).

Make reasonable assumptions for everything else and state them.

#### From an image

1. Copy the image into `models/<name>/reference/` and look at it. Convert HEIC first; on macOS
   that's `sips -s format jpeg in.heic --out models/<name>/reference/<name>.jpg`.
2. Classify it as one `image_kind`, say which, and take only what that kind can give. Go by what
   the user wants as well as by the picture: "something like this" or "in this style" makes any
   photo `inspiration`. If it's unclear whether they want this object or one like it, ask.

   | `image_kind` | What it is | What to take from it |
   |---|---|---|
   | `dimensioned_sketch` | Hand sketch with numbers written on it | Written numbers are `given`. Sketches are rarely to scale, so an unlabelled size is `assumed` unless it follows from written ones (`derived`). If you can't tell where a dimension arrow starts or ends, ask; don't pick a reading |
   | `straight_photos` | Photos square-on to the object's faces (front, side, top) | Sizes along each photo's plane are `image`; clean edges in a square-on photo are good to about 1 %. One photo shows no depth: every depth is `assumed`, so ask for a side photo when depth matters |
   | `angled_photo` | One photo at an angle, with perspective | The weakest kind (blind test: median error 5 %, worst 24 %). See **Measuring a photo** below: a size from a perspective fit counts as `image` only if a check passes |
   | `technical_drawing` | Orthographic views with dimensions | Dimensions are `given`. Drawings aren't always to scale: a written number always beats a scaled one, and a mismatch is worth saying. Heights given from a datum (`Z=` labels) need that datum recorded. With several views, measure each against its own scale |
   | `inspiration` | The look the user wants, not the object to copy | Parts and character only. Every size is `assumed` (from the user's numbers or real-world norms), never `image` |

   In any kind, numbers printed or painted on the object (a container's height marking) and
   caption text in the image are `given`. Volumes such as "355 ml" are not dimensions.
3. List the parts you can see, by their spec names, with what each touches. Name the hidden
   parts the model needs, including structure the object's purpose implies (the rails a rack
   mounts to, the back legs), and say plainly when a face is absent (no back panel). Copy a
   hidden part's sizes from a visible one only when they're known to be identical; otherwise
   mark them `assumed` and ask.
4. Set the scale. An image alone has no size. Ask for one real measurement (ideally the largest
   size facing the camera, taken with a ruler) or a known object in the image: a credit card
   (85.6 × 54 mm), an A4 sheet (210 × 297 mm), a coin. Don't ask again if the user already gave
   one with the image, or if a sketch or drawing has a dimension written on it. If the size
   they gave runs away from the camera in an angled photo, ask for one that faces it: scaling
   from a receding edge biased every value in the test low. Until they answer, every value
   scaled from it is `assumed`. In a corner photo neither horizontal edge faces the camera, so
   ask for a height plus one width up front. Record the scale as `scale_from`.
5. Measure the rest (see **Measuring a photo**), give each `image` value a ± percent in the
   `uncertainty` block, and round each size: to 0.1 mm for sizes under about 50 mm, whole mm
   above.
   Keep exact conversions of given inch values (5/8 in = 15.875 mm). Draft `spec.yaml` with the
   image fields and a source for every value, as in the template below.
6. Show the spec table with a Source column and the ± for image values. Put the `assumed`
   values first, as questions: they're guesses, not readings.

#### Measuring a photo

- **Look closely.** Crop at full resolution and read edges from the crop:
  `sips -c <h> <w> --cropOffset <y> <x> in.png --out crop.png` (convert JPEG to PNG first with
  `sips -s format png`). Phone photos carry an EXIF rotation, and sips keeps it in PNG crops (an
  `eXIf` chunk), so a crop can come out turned. Check each crop shows what you expect.
- **Plain ratios** to the scale value work only for edges at the same depth and direction as
  the scale edge. In an angled photo, a ratio across depths is wrong (the test's stool read
  357 mm by ratio against 395 mm true).
- **Perspective fits.** A pinhole fit or vanishing points can recover sizes at other depths.
  A phone photo's EXIF focal length (35 mm equivalent) helps. A fitted size counts as `image`
  only when the fit also reproduces something it wasn't fitted to: a second known size,
  repeated parts that should be equal, parts that should add up to the whole. The check must
  test the thing the value depends on. Repeated parts measured through the same scale only
  show the fit is consistent, not that its scale is right: in the re-run, three pallet corner
  heights agreed within 2 % and were all 12 % low, because the scale came from a receding edge.
  Give each value the spread you get from moving each edge reading a few pixels. If the checks
  disagree, or none tests the scale, mark the value `assumed` and ask. In the test, checked fits
  were within 0.3–3 %, and the unchecked ones were off by 16–24 %.
- **Small or hidden edges.** A feature under about 100 px across is `image` with at least
  ±15 %, or `assumed`. A size with an end you can't place within about 20 px (in shadow, behind
  something) is `assumed`. Don't mirror the visible end across an axis to stand in for it: the
  can's foot measured that way came out 27 % small.
- **Round objects.** For an object that is round about its axis (a can, a mug, a bottle), a
  single straight photo does give its depth: it equals the diameter (`derived`).
- **Corner photos and `iso`.** The face on the photo's left goes at −Y (front), the face on
  its right at +X. Sculta's `iso` view shows them the same way.
- **Where the object sits.** While you have the edges, record the object's outline box in the
  image as `image_box`: fractions of the image's width and height from its top-left corner
  (left edge at 210 px of 1000 px wide is `left: 0.21`). Studio uses it to lay the photo over
  the model; without it the person lines the photo up by hand.

#### spec.yaml

Write `spec.yaml`:

```yaml
name: stool
title: Low stool             # what people see in Studio
units: mm
reference: "dining chair seat height, ~450 mm"
overall: { height: 450, width: 300, depth: 300 }
parts:
  seat:  { shape: disc, diameter: 300, thickness: 25, edge_fillet: 0 }
  leg_1: { shape: rod, diameter: 28, length: 425 }
  leg_2: { same_as: leg_1 }
  leg_3: { same_as: leg_1 }
groups:                      # optional: parts people think of together
  legs: { title: Legs, parts: leg_1 leg_2 leg_3 }
contacts:
  - { a: leg_1.top, b: seat.bottom, inset_from_edge: 35, inset_to: outer_face }
  - { a: leg_2.top, b: seat.bottom, inset_from_edge: 35, inset_to: outer_face }
  - { a: leg_3.top, b: seat.bottom, inset_from_edge: 35, inset_to: outer_face }
  - { a: leg_1.bottom, b: floor }
  - { a: leg_2.bottom, b: floor }
  - { a: leg_3.bottom, b: floor }
tolerance: 1.0   # mm, for size checks
image: reference/stool.jpg   # only when made from an image; relative to this file
image_kind: angled_photo     # dimensioned_sketch | straight_photos | angled_photo | technical_drawing | inspiration
image_view: iso              # render view closest to the image: front | back | left | right | top | iso
image_box: { left: 0.21, top: 0.08, right: 0.83, bottom: 0.95 }   # the object's outline in the image (optional)
scale_from: overall.height   # a value with source given, or "credit card in the photo"
sources:                     # where each value came from: given | derived | image | assumed
  overall.height: given
  overall.width: image
  overall.depth: image
  seat.diameter: image
  seat.thickness: image
  seat.edge_fillet: assumed
  leg_1.diameter: image
  leg_1.length: image
  leg_1.inset_from_edge: image
  leg_2.inset_from_edge: image
  leg_3.inset_from_edge: image
uncertainty:                 # ± percent, required for every image value
  overall.width: 3
  overall.depth: 3
  seat.diameter: 3
  seat.thickness: 8
  leg_1.diameter: 10
  leg_1.length: 4
  leg_1.inset_from_edge: 10
  leg_2.inset_from_edge: 10
  leg_3.inset_from_edge: 10
```

Spec rules, because `check_spec.py` reads this file and fails on anything it can't check:
- Keep this flow style: top-level `key: value`, one nested level, single-line `{ ... }` maps.
- Shapes and their sizes: `disc` (diameter, thickness), `rod` (diameter, length),
  `box` (width, depth, height), and two hollow shapes, open at the top: `cup` (diameter,
  height, wall, bottom_thickness; round, like a mug body) and `open_box` (width, depth, height,
  wall, bottom_thickness; like an enclosure base). `same_as: <part>` copies another part's sizes.
- Box, cup and open_box sizes are checked per axis: width along x, depth along y, height along
  z. A box turned on purpose says `rotated: true` (its sizes are then matched in any order);
  cups and open boxes can't be rotated. Rods and discs may point any way.
- Contacts are `a: <part>.<face>, b: <part>.<face>` or `b: floor` (a part stands on the floor by
  its `top` or `bottom`). Faces: `top`, `bottom` and `side` on every shape, plus `inner_bottom`
  (the top of the floor inside) on a cup or open_box. `top`, `bottom` and `inner_bottom` are
  also checked for height; `side` is checked by touch only. Any other face is an error.
  Flush contacts must touch face to face (at least 10% of the smaller face); a deliberate edge
  or line contact (a rod lying on a plate) says `edge: true`.
  `overlap: true` allows a deliberate intersection (peg in hole); add `max_depth: <mm>` to
  limit how deep (the overlap's height for a top/bottom contact, else its thinner flat size). A part overlapping a cup or open_box must never
  reach its inside (checked always), so a handle buried in a mug wall passes and one pushed
  through it fails.
- `inset_from_edge` (under a `disc`, or on a cup's `inner_bottom` from its inside wall) needs
  `inset_to`: `outer_face` (rim to the part's nearest surface) or `center` (rim to its axis).
  Always state which one. On an open_box's `inner_bottom` use `inset_x` and `inset_y` instead:
  the gap from the part to the nearest inner wall along x and along y (`0` = touching it).
- Holes: a top-level `holes:` block, one line per part: `lid: 4` (holes right through), or
  `post_1: { through: 0, blind: 1, depth: hole_depth, diameter: hole_diameter, from: top }`.
  `depth`/`diameter` name the part's own sizes. A `same_as` part follows its source's line.
  Through holes are counted with Sculta's genus, so a hole that came out blind fails. On a
  `box` part, `{ through: 2, axis: y }` (the way the holes run) also checks each hole is open
  end to end: nothing else within 1 mm of either end (a screw hole behind a gusset fails).
- Openings (a cut-out through one wall of a cup or open_box) go in a top-level list, sizes
  named from the part's own properties so each number is in `parts` once:
  `- { part: base, on: +x, width: opening_width, height: opening_height, centre_height: opening_centre_height }`
  (`on`: `+x -x +y -y`; optional `centre_offset` along the wall, default centred; heights from
  the part's bottom). It counts as one hole through the part.
- Capacity: `checks: { capacity_ml: 350, capacity_tolerance_ml: 30, fill_below_rim: 10 }`
  (add `capacity_part: <cup or open_box>` if there's more than one). Kept out of `parts`,
  since Studio shows part numbers as mm.
- `free_standing: true` on a part allows it to touch nothing. A floor contact is optional: a
  wall-mounted object (a shelf bracket) needs no `b: floor`; its parts only need to touch each other.
- Any other shape (a triangular gusset, a curved handle) is `shape: box` with its bounding-box
  sizes, and a comment saying so: only its bounding box is checked, so look at the render.
- A tapered cup (a plant pot) is a `cup` with `diameter` = its largest (rim) diameter; its wall is
  measured horizontally. Its capacity can't be checked yet (straight walls are assumed).
- One physical piece (a bracket printed in one go) is still split into its features (plate,
  arm, gusset) as touching parts, so contacts are checked. Say that the 3MF has one body per part;
  slicers merge touching bodies.
- A derived value is written as its number, with a comment saying how it follows
  (`depth: 115   # 120 overall - 5 plate`), and source `derived`.
- `groups` (optional) fold parts together for people: Studio shows them as a folder, and a
  comment can address the whole group. List the parts space-separated (`parts: leg_1 leg_2`); a
  group needs two or more parts, each part may be in one group only, and a group can't share a
  part's name. Groups don't change what's built or checked: parts stay separate and named.
- `title` is the name people see in Studio ("Low stool"); without it Studio uses `name`.
- `sources` says where each value came from: `given` (the user said it, or it's written on the
  image), `derived` (worked out from given values, such as an inset from two written sizes),
  `image` (measured off the image, scaled from `scale_from`) or `assumed` (your guess). Keys are
  `overall.<size>`, `<part>.<property>` (a `same_as` part only for what it adds) and
  `<a part>.inset_from_edge` (also `.max_depth`, `.inset_x`, `.inset_y`) for contacts, and
  `checks.<key>` for capacity. Once there's a `sources` block, every value needs
  exactly one line, and a key that isn't a value is an error. Give it to every new spec; a spec
  with `image` must have it.
- `image_box` (optional, only with `image`) is `{ left, top, right, bottom }`, each a fraction
  from 0 to 1, left below right and top below bottom.
- Any `image` value needs `scale_from` (a value whose source is `given`, or a quoted reference
  object in the image) and a ± percent in `uncertainty`. `image` must be a file, and `image_kind`/`image_view` one of the listed
  words. `check_spec.py` reports a bad source or image field, a contact face the part's
  shape doesn't have, a part that isn't a `{ ... }` block, a `same_as` loop, or a cup/open_box
  without a numeric `wall` and `bottom_thickness`, as `ERROR spec` (exit 2) before it builds anything.

Show the spec as a short table (part, sizes, touches, and the source of each size) and get a
yes before building.

### 2. Script

Write `models/<name>/<name>.sculta`. For syntax, pitfalls and recipes (mug, enclosure, stool)
see `reference/sculta.md`, checked against sculta 0.4.7.
- First line `units("mm")`, second line `pivot("base")` so each part's origin sits at its own
  bottom centre and its real position goes in the object's Location. Without it, origins
  aren't on the parts (usually they're at the world origin). Override per part with
  `| pivot("center")`, or with `| pivot((x, y, z))` for a world point in mm such as a hinge,
  set last in the pipe. The point must be on or inside the part (a hinge on its back edge, not
  behind it), because step 3 fails an origin outside the part.
- All sizes as named parameters at the top, named `<part>_<property>` to match the spec.
- One named part per spec part, with the same names. Never `add()` separate parts together,
  because merging destroys editability. Don't use `inst()` either: instances aren't parts, so
  step 3 can't check them and fails the build.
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
mkdir -p exports/<name>
npx -y -p sculta-3d@0.4.7 sculta eval --strict --critique --scene \
  --out exports/<name>/<name>.glb --render exports/<name>/<name>.png models/<name>/<name>.sculta
python3 <skill dir>/scripts/check_spec.py models/<name>/spec.yaml
```

`<skill dir>` is the folder this SKILL.md is in. `check_spec.py` runs Sculta (twice when there's a cup, open_box, blind hole, opening, overlap or capacity to measure) and prints
`PASS` (exit 0) or `FAIL` (exit 1) with one line per problem. Exit 2 means the spec couldn't be
read or the script didn't build. The build passes only on `PASS`. The checker requires:
- Every part watertight and manifold, and built parts matching spec parts one to one.
- Every part's exported origin inside or on its own bounding box (read from a GLB export),
  and nothing in the export that isn't a part (`inst()` instances).
- Every part's size, and the overall size, within `tolerance`.
- Every cup and open_box with its `wall` and `bottom_thickness` within the script's
  `chord_tolerance` + 0.1 mm, and open at the top. The checker measures them with `section()`
  lines it adds to a temporary copy of the script (you don't write them); heights where a
  section isn't one plain ring (an opening through the wall) are skipped and listed in a
  `note:`, and if no height is usable the check fails rather than passing. Each side (+x, -x,
  +y, -y) is also measured on its own through its middle, so an off-centre cavity fails. The
  floor's top is where the section gains a loop or loses a tenth of its area, so a floor with
  drain holes is measured too (found to 0.05 mm; inner_bottom contacts allow that).
- Every spec contact flush. Watch for `no contact`: Sculta's lint lists only touching pairs
  and hairline gaps (`NEAR_GAP`, up to about 0.0003 × the diagonal of the pair's combined
  bounding box: about 0.015 mm for two 20 mm cubes side by side, 0.12 mm for a 20 mm cube on a
  300 × 300 plate), so a floating part only shows up as a missing contact. Top, bottom and
  inner_bottom faces must meet at the same height (inner_bottom is the measured floor top),
  insets must match, floor contacts must sit at z = 0. `side` contacts are checked by touch
  only, and the output says so. Each flush contact between two parts must touch over at least
  10% of the smaller face (measured by pushing one part 0.05 mm into the other), unless it says
  `edge: true`; a flipped gusset meeting its plate along an edge fails. A contact whose plane
  isn't a bounding-box side of either part gets a `note:` that its area wasn't measured.
- No intersecting parts unless the contact says `overlap: true`; an overlap within its
  `max_depth`, and clear of any cup's or open_box's inside.
- Holes through each part listed in `holes:` (plus its openings) matching Sculta's genus;
  blind holes ending at their `depth` (± chord_tolerance + 0.1) with their `diameter`;
  each opening through its wall, open just inside its edges and closed just past them, with
  its width and centre within `tolerance`; capacity within `capacity_tolerance_ml`. The
  inside of a cup/open_box is modelled assuming straight walls (open_box corner radii up to
  ~3 walls); if it can't be, the check fails as "can't check" rather than passing.
- No part touching nothing, unless it's `free_standing: true`.

It doesn't check edge fillets or anything else that doesn't change a bounding box, nor the
diameter or position of through holes (only, with `axis`, that nothing blocks them), so look at
the render for those. To measure a gap it reports, add `_c = clearance(a, b)` to the script;
eval prints `query: clearance(a, b): CLEAR min_dist=...`.

If it fails, fix the script and rebuild. Don't show the user a failing build. After 3 failed
attempts, stop and report exactly which check fails and why.

### 4. Show in Studio

**Look at the build yourself first**, before the person sees anything. Read the rendered PNG. For a
closed object (a lid on a box) the standard render hides what's inside, so also render a copy of the
script with `del("lid")` in the scratch folder.

**Made from an image:** also compare the render with the image, from the view closest to it
(`image_view`). Sculta's views are orthographic: `front` looks from −Y with +X on the right,
`right` looks from +X, `top` looks down, and `iso` looks down at an angle from +X, −Y. So
in the script, put the side the camera saw at −Y and whatever is on the image's right at +X
(a mug handle on the right of the photo goes at +X). Pick the view by which way the camera
faces, not by its tilt: a photo square-on to one side but taken from above is still `front`
(or `right`, ...). Use `iso` only when the photo looks at a corner, showing two sides about
equally; then the photo's left face is −Y and its right face is +X. For a drawing with several
views, pick the view that carries most of the dimensions.

```bash
npx -y -p sculta-3d@0.4.7 sculta eval --scene --view <image_view> --size 800 \
  --render exports/<name>/<name>_<image_view>.png models/<name>/<name>.sculta
```

Look at both images. The photo has perspective and the render doesn't, so compare proportions and
parts, not outlines. Fix each difference you see (handle sits higher in the photo), or note it in
one line to ask about.

**Then open Studio straight away.** Atelier Studio is the 3D viewer where the person clicks parts and
comments. Don't ask first, and don't show or open the PNG or an HTML page: Studio is how they see the
model. Start it in the background, then start listening:

```bash
python3 studio/server/studio.py serve <name>     # background; builds, checks, opens the browser
python3 studio/server/studio.py wait <name>      # background (not Claude Code? see AGENTS.md); returns when the person sends something
```

If Studio is already running for this model (`status <name>` says), run `rebuild <name>` instead: the
open page reloads. Keep a `wait` running whenever Studio is open: the viewer says "Connected to" you
while one is running (or ended recently), and that you're away otherwise.

`serve` prints the address (like `http://127.0.0.1:8765/`; each model keeps its own); give it to the person in case the
browser didn't open. In the chat, say in one line what was checked ("4 parts, all sizes as agreed, 6/6
contacts touching, no overlaps") and any difference from the photo you want to ask about. Then say in
one or two plain sentences what to do: click a part, say what you'd like and press **Add to queue**, as
often as you like, then press **Send** once to send it all. Mention only what helps with this model:
**Try sizes** to see a change at once, **Cut** to look inside a closed object (an enclosure, a mug),
**Size** to see it beside a hand or a phone, **Photo** to compare it with the photo it was made from,
**Download** for files. When they're finished they press **End session** (top right). The first time,
Studio shows a short guide of its own, so don't repeat its steps; the ? button brings it back.

**Only when Studio isn't there or can't start** (no `studio/server/studio.py`, or `serve` fails and you
can't fix it): say so, and show pictures instead. That's the rendered PNG, with a short table (part,
spec, measured, status) and the line on contacts; for a closed object, also the render without its lid.
For a model made from an image, put the two side by side with
`python3 <skill dir>/scripts/compare.py models/<name>/spec.yaml exports/<name>/<name>_<image_view>.png`,
which writes `exports/<name>/compare.html` (the images, then every value with its source).

### 5. Feedback

Turn every comment into explicit addressed edits, and confirm them before rebuilding:

> "rounder edge on the seat" → `seat.edge_fillet 0 → 8 mm`. Go ahead?

- If you can't tell which part a comment refers to, ask using part names. Never guess from pixels.
- Before editing, check `decisions.json`. If an edit would change a locked value (directly, or by
  moving a part that touches a locked part), say so and ask before unlocking it.
- Change parameters, not structure, wherever possible. Rebuild only what changed, then re-run
  step 3 in full. Say the before and after of each edited value.

Feedback from Atelier Studio arrives as JSON records (format `atelier.feedback/1`): what was
clicked (`part`, `face`, `point_mm`; with `parts` when they picked several with Shift, and then the
comment is about every one of them), the person's `text`, and for a `change` or `keep` an
`edit` (`param`, `from`, `to`). Check each one before acting on it, and save it once it's
usable:

```bash
python3 <skill dir>/scripts/feedback.py check models/<name>/spec.yaml <record.json>
python3 <skill dir>/scripts/feedback.py save  models/<name>/spec.yaml <record.json>   # -> feedback/r<round>-NN.json
```

`ERROR` lines (exit 2) mean the record is unusable (unknown part, a size the part doesn't
have). Say what's wrong in plain words and ask again. `WARN` lines are things to raise before
editing:
- `stale`: it was made on an older build, so check it still applies.
- `agreed`: it touches a locked value.
- `shared`: the part copies another's sizes, so the edit changes every copy.
- `moved`: the spec has changed since.

A record's `edit` is a proposal: confirm it like any other edit. When talking to the person, use
plain words: "Leg 2", "Diameter 28 mm", "agreed". Don't show them `leg_2.diameter` or record
fields. Records are committed with each accepted round; pictures in `feedback/` are not.

#### Feedback through Studio

The person adds comments to a queue, and sends them all together when they're ready. **Agree** and
**Try sizes** go into the same queue. `wait` exits when a set arrives and prints all of it:

```
NEW 3 from Studio (stool), sent together
[r3-01] change on leg_1 (picked the group legs) · build 287cfa20b297 version 4
  edit: leg_1.diameter 28 -> 32
  text: 'The legs look a bit thin'
  WARN agreed: leg_1.diameter = 28 is locked in decisions.json; ask before changing it
  record: models/stool/feedback/r3-01.json
[r3-02] comment on seat, ...
```

**Handle a set as one piece of work.** Read all of it, and look at every picture, before answering.
Put every edit you propose in **one** question where you can, as a short list. Split it only when the
answers really differ (two choices that don't depend on each other). After the yes, make all the agreed
edits, run **one** `rebuild`, and send one reply that covers every comment. Each rebuild that changes
the model and passes its check is a new version for the person, so one Send should give one new version,
not one per comment.

Studio has already checked the record with `feedback.py` and saved it in `feedback/`; the
`WARN` lines are the ones listed above. `[answer to c4] 'Yes'` lines are the person's answers
to your questions; those arrive at once, without waiting for the queue. Then answer in the viewer, not in the terminal, with plain words only:

```bash
python3 studio/server/studio.py reply <name> "I can make all three legs 32 mm across, from 28 mm. You agreed 28 mm, so I'm checking first." --option "Yes, all 3" --option "Not now" --about r3-01
python3 studio/server/studio.py reply <name> "Noted: the seat edge stays square."   # no buttons
```

Each comment comes with `picture of their view: models/<name>/feedback/<id>.jpg`, the screen
as the person saw it with the clicked point marked: look at it before answering.

**Live tries** come from Studio's Try sizes panel, where the person changes a script setting
and sees the model rebuilt at once (the engine runs in the page; nothing is saved). They print
`tried live: leg_diameter = 36 (script settings)` and each spec size it changed
(`which changes leg_1.diameter 28 -> 36`). The record's `edit` is the first of those (the
dragged part's size, when they dragged a handle on a face: then a line like
`by dragging seat's bottom face from z = 275 to 246 mm` says which face they pulled and where to). Treat the
try as a proposal like any other: confirm it in plain words, and make the same setting change
in the script, so the real build matches what they saw. Studio only checked contacts and
overlaps; run the full step 3 checks as usual.

**Compare comments** come from Studio's Photo button, where the person looks at the model
beside the photo or with the photo faded over it. They print `comparing with the photo (...)`,
and often `photo point: 42.0% across, 31.0% down`: the spot they clicked on the photo. Look at
that spot yourself before answering: crop the image there at full resolution (see **Measuring
a photo**; the point is in fractions of the image as the person saw it, so apply the EXIF
rotation first). Then name the difference in plain words and propose an edit, as for any comment.

`--ask` gives Yes / Not now; `--option` sets the buttons (the first is the main one, at most
three, short). Every proposed edit needs a question with buttons; change nothing until the
answer is yes. On yes: edit the script (and spec), then rebuild through Studio, which runs the
step 3 checks and reloads every open viewer with the previous version shown in blue:

```bash
python3 studio/server/studio.py rebuild <name>   # exit 1: the check failed, fix it before replying
```

Reply with what changed and the check result ("Done. Legs are now 32 mm. Checked: everything
still touches, nothing floats."), then run `wait` again. On "Not now", say nothing changed and
wait again. `status <name>` shows whether the server runs and which questions are open.

The conversation is kept in `exports/<name>/session/` and comments in `feedback/`, so nothing is
lost if you or the server stop: a later `wait` picks up whatever the person sent meanwhile.
Comments sent while Studio wasn't running wait in the browser and arrive when it is. Comments still in
the person's queue haven't been sent, and you can't see them: don't guess at them.

**End session.** `SESSION ENDED` from `wait` means the person pressed End session: Studio stops by
itself, and their page says it's safe to close. Don't run `wait` again or answer in Studio. Finish
only what they already said yes to, handle anything that arrived with it, and tell them in the
chat what's saved and what's still open (a question they left, a round they haven't accepted).
Ending isn't accepting: don't lock values or close the round because of it. If they ask to end in a
comment instead, answer it, then stop `serve`.

**Versions and rounds.** Studio shows versions: the number goes up with each changed model that passes
its check (kept in `exports/<name>/studio/versions.json`), so not for a question, a "Not now", an
unchanged rebuild or a failed one. Say "version 4" to the person. A round is the internal count of accepted
work, in `decisions.json` and in comment ids (`r3-01`); it goes up only with `accept` (step 6).

### 6. Decisions

Agreed values live in `decisions.json` (`locked`, plus the `history` of rounds). Manage it with
`decisions.py`, not by hand:

```bash
python3 <skill dir>/scripts/decisions.py lock   models/<name>/spec.yaml seat.edge_fillet       # agree the current value
python3 <skill dir>/scripts/decisions.py lock   models/<name>/spec.yaml leg_1.diameter 32 --change   # after a yes
python3 <skill dir>/scripts/decisions.py check  models/<name>/spec.yaml       # also part of check_spec
python3 <skill dir>/scripts/decisions.py diff   models/<name>/spec.yaml [--message]   # what changed since HEAD
python3 <skill dir>/scripts/decisions.py accept models/<name>/spec.yaml --from-git HEAD   # close the round
```

Keys are `<part>.<size>`, `overall.<size>`, `<part>.inset_from_edge` / `<part>.inset_to` (the
contact whose `a` is that part), or a script setting: a top-level `name = <number or "text">`
line (`seat_height`, `chord_tolerance`), or `pivot`.

- Lock a value when the person agrees it: they say so, or press **Agree** in Studio (a `keep`
  record). Then rebuild Studio (`studio.py rebuild`) so it shows "Agreed", and say so in one line.
- `check_spec.py` and Studio's build check fail when a locked value no longer holds. Never get
  round that by unlocking. Changing an agreed value needs the person's explicit yes; then make
  the edit and `lock ... --change`, so it's agreed at its new value.
- When the person accepts the round, run `accept` (it refuses while an agreement is broken), then
  suggest a git commit with `diff --message` as the message, e.g.
  `stool: leg_1.diameter 28 -> 32 mm`.

What to lock when a round is accepted: the spec values the person agreed, plus the script
settings the checker can't measure (hole positions, roundings). A spec size and the script setting
named after it (`back_plate.lower_hole_height`, `back_plate_lower_hole_height`) must agree, so a lock
on either holds both. A new model has no `decisions.json` until the first `lock`; close its first
round with `accept --edit "spec agreed"` (there's no earlier commit to diff against). `accept`
runs the build check and won't accept a build twice. `lock` takes several keys at once.

When the user confirms an `image` or `assumed` value (or measures it), set its source to
`given` in `spec.yaml` and drop its `uncertainty` line. Lock `image` and `assumed` values only
when the user has accepted them.

### 7. Export

Export with `--scene` so parts stay separate, in the format for where the model is going.
One run can write several formats: `--out a.glb,a.step,a.3mf`.

| Destination | Format | Why |
|---|---|---|
| Blender | `.blend` made by `make_blend.py` (below) | Quads and n-gon caps (except booleans with curved solids), each part's `pivot` origin, materials, units in mm |
| Blender, when Blender isn't installed here | `.glb` | Named objects, `pivot` origins and materials, but all triangles |
| AutoCAD, Fusion, FreeCAD, SolidWorks | `.step` | Real solids per part, push/pull editable |
| 3D printer / slicer | `.3mf` | Keeps parts and units. No per-part origins |
| STL-only tools | `.stl` | Last resort. Merges all parts into one mesh, so say so |

**For Blender**, build the `.blend` from the OBJ (geometry) and the GLB (origins and
materials). Always run this whole block as one command, so both files come from one `eval`
run: it deletes the old pair first and stops at the first failure. Never run `make_blend.py` on
its own after a step 3 build, which rewrites only the GLB. If the block fails, fix the cause;
nothing in `exports/<name>/` is from this build.

```bash
mkdir -p exports/<name> && \
rm -f exports/<name>/<name>.obj exports/<name>/<name>.glb && \
npx -y -p sculta-3d@0.4.7 sculta eval --scene \
  --out exports/<name>/<name>.obj,exports/<name>/<name>.glb models/<name>/<name>.sculta && \
<blender> -b --factory-startup --python-exit-code 1 \
  --python <skill dir>/scripts/make_blend.py -- exports/<name>/<name>.obj
```

`<blender>` is `blender` on PATH, or `/Applications/Blender.app/Contents/MacOS/Blender` on macOS,
or `"C:/Program Files/Blender Foundation/Blender <version>/blender.exe"` (with the quotes) on Windows.
Keep `--python-exit-code 1`, or a failed script still exits 0. It writes
`exports/<name>/<name>.blend` and prints one line per part: location and size in mm, face
counts, material, and where the origin came from. Before handing it over, check that there
are no `WARNING` lines, every line says `origin=GLB`, each location is the part's pivot, and
faces are mostly 4-sided. Booleans with curved solids (a box minus a cylinder, say) are the
exception: Sculta's OBJ already has those parts as triangles, while box-only booleans keep
quads. Go by the printed face counts; for a triangulated part, say so, and offer the `.step`
(which keeps it as real faces) if the person wants to edit it.

Why not Sculta's own exports: its `.glb` and `.blend` are always triangles (glTF only stores
triangles), and its `.obj` has quads but no origins, materials or smoothing. It also uses
Sculta's Z-up axes, which Blender's default OBJ import (Y-up) gets wrong. `make_blend.py`
imports the OBJ with the right axes, scales it 0.001, takes each part's origin and material
from the GLB, smooths faces that meet at 35° or less, and sets the scene to display
millimetres.

What it checks, and what it can't carry over:
- Origins follow the script: `pivot("base")` gives bottom centres, and a per-part
  `| pivot((x, y, z))` such as a hinge carries through, inside `group(...)`s too. Objects come
  in flat (no group parents) and unrotated.
- It stops with exit 1 when the GLB's parts or vertices differ from the OBJ's (the files are
  from different builds), the GLB is corrupt, or the GLB says the model isn't in mm. It then
  leaves no `.blend`: any previous one is moved to `<name>.blend1` at the start of every run.
  Re-run the block above.
- A pivot- or colour-only change leaves the OBJ identical, so for that it can only warn when
  the two files were written more than a minute apart.
- It warns when an origin from the GLB is outside its part (an `inst()` instance, or no pivot).
- Without the GLB it warns, puts each origin at the part's bottom centre
  (`origin=bottom centre`), uses plain materials and assumes the OBJ is in mm: re-export rather
  than hand that over.
- Shading is redone with the fixed 35° rule (`flat()` and `smooth(angle=...)` aren't carried
  over), and each part keeps one material. Vertex colours (`vcolor()`) and UVs (`unwrap()`)
  aren't carried over either. It warns about both; give the GLB for those parts.

Always tell the user that the `.sculta` script is the editable master copy, and that changes
should go through it, not through the exported file.
