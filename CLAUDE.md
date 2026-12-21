# Atelier 3D

Atelier is a skill for Claude Code (usable by other AI assistants through `AGENTS.md`) plus a browser viewer ("Atelier Studio") for making 3D models that are
built from named parts, measured and checked before a person sees them, and changed through
precise, part-addressed feedback instead of screenshots and guesswork.

Personal project. Owner: Japh.

## The problem this solves

The old way: Claude wrote STL/OBJ/GLB files as raw vertex numbers, nothing checked them, and the
person was the only renderer and inspector. That caused:

- Wrong proportions: no real dimensions were agreed or recorded.
- Floating or overlapping parts: each part placed by absolute coordinates, not by what it touches.
- Many rounds of feedback: Claude can't see its output, screenshots have no scale or part names,
  and every fix rewrites raw numbers and can break something already accepted.
- Uneditable output: STL has no concept of parts, so the whole model opens in Blender/AutoCAD as
  one merged mesh.

## Core principles (apply to everything in this repo)

1. **The script is the model.** Every model lives as a parametric script with named parameters.
   Exported files are build output and are never edited by hand.
2. **Named parts, never one merged mesh.** Each spec part is its own named object, all the way
   through to export.
3. **Place by relationship.** A part's position is derived from the parts it touches
   ("leg top on seat bottom"), never typed in as free absolute coordinates.
4. **Check before showing.** Every build is measured against the spec and checked for gaps,
   overlaps and broken geometry before the person sees it.
5. **Feedback is addressed.** Changes are expressed as `part.parameter old -> new` edits and are
   confirmed before rebuilding.
6. **Accepted decisions are locked.** A fix may not change a locked size or contact.
7. **STL is for printing only.** Working formats are `.blend` (Blender, built by
   `make_blend.py`; GLB when Blender isn't available), STEP (CAD), 3MF (slicers).

## Engine

Geometry is built with **Sculta** (https://github.com/wrong-nebula/sculta), a small headless 3D
engine for agents with its own script language (Sculta-Pipe), run via npm:

```bash
npx -y -p sculta-3d@0.4.7 sculta spec                 # language reference — read before writing scripts
mkdir -p exports/<model>                         # Sculta doesn't create output folders
npx -y -p sculta-3d@0.4.7 sculta eval --strict --critique --scene \
    --out exports/<model>/<model>.glb --render exports/<model>/<model>.png models/<model>/<model>.sculta
python3 skill/scripts/check_spec.py models/<model>/spec.yaml   # build check (SKILL.md step 3)
python3 studio/bundle.py models/<model>/spec.yaml --serve      # preview in Atelier Studio (read-only)
python3 studio/server/studio.py serve <model>                    # Studio with feedback (background)
python3 studio/server/studio.py wait <model>                     # block until the person sends something
python3 studio/server/studio.py reply <model> "..." [--ask]      # answer in the viewer
python3 studio/server/studio.py rebuild <model>                  # rebuild + check; viewers reload
```

The commands and output formats in `skill/SKILL.md` were checked against sculta 0.4.7 on
2026-12-18. Re-check if the version changes, and update the skill when they differ.

The Python scripts run the copy in `studio/node_modules` when it is exactly the pinned version
(`portable.sculta()`, about 0.2 s quicker per Sculta run, works offline), and `npx` otherwise. The
version is in `portable.SCULTA_VERSION`, `studio/package.json` and the `npx` commands in the skill.

Known Sculta facts that matter here:
- `units("mm")` at the top of every script.
- Always pass `--scene` (CLI) / `scene: true` (MCP) or only the last-modified part exports.
- `_`-prefixed variables are helpers and are excluded from export.
- Multi-part export works for `.glb`, `.obj`, `.3mf`, `.step`, `.blend`. `.stl` scene export is
  merged into one mesh.
- `.step` gives true analytic surfaces for primitives (opens as solids in CAD), with no history.
- Contact checks: `clearance(a, b)`, `section(part, z)`, and lint's contact graph
  (`CONTACT`, `NEAR_GAP`, `INTERSECTING`). `NEAR_GAP` covers hairline gaps only, up to a
  threshold of about 0.0003 × the diagonal of the pair's combined bounding box (about
  0.015 mm for two 20 mm cubes side by side, 0.12 mm for a 20 mm cube on a 300 × 300 plate).
  Larger gaps and isolated parts are simply absent from the graph (`DISJOINT` is never
  reported), so check for missing pairs.
- Query results (`clearance`, `section`, `features`) appear only as `query:` lines in
  `eval --json`'s `text` field. check_spec adds `section()` lines to a temporary copy of the
  script to measure `cup`/`open_box` walls and floors.
- `at=` places a primitive's centre; use `z0=` for its bottom.
- A through-hole shows as `genus` in `eval --json` (a mug or open box is 0, a ring or a plate
  with one hole 1): check genus when a part should, or shouldn't, have a hole through it.
- Default unit is metres; `units("mm")` is required.
- Origins: without `pivot("base")` (or `| pivot(...)` per part) exported origins aren't on the
  parts (usually at the world origin). Only Sculta's `.glb` and `.blend` carry origins; `.obj`
  and `.3mf` don't.
- Sculta's `.glb`/`.blend` are always triangles; `.obj` keeps quads and n-gon caps (except
  booleans with curved solids, which come out triangulated) but is Z-up with no materials.
  For Blender, `skill/scripts/make_blend.py` turns the OBJ (+ GLB origins and materials) into
  a `.blend` with quads, `pivot` origins and mm units. Pick `segs` from a chord tolerance (see
  SKILL.md step 2), not a fixed 32.
- `inst()` instances are left out of `eval --json`'s `parts`; check_spec fails any it finds in
  the export, so build every part as a named part.
- `revolve` always closes the profile to the axis: a ring profile comes out as a solid disc. For a
  ring or a hole on the axis, revolve from r = 0 and `cut` a cylinder; check genus.
- `lint` is in `eval --json` only with `--critique`, and plain-text eval prints no contacts: read
  contacts from `check_spec.py`. Full notes: `skill/reference/sculta.md`.

## Repo layout

```
AGENTS.md         the way in for every other assistant: points to skill/SKILL.md, and says how to use
                  Studio when a finished background command doesn't wake you (`wait --timeout`, `--as`)
.claude/skills/atelier/SKILL.md   how Claude Code finds the skill in this folder: a pointer to skill/
skill/            the skill itself
  SKILL.md        the workflow Claude follows
  reference/      sculta.md: Sculta language cheat sheet, pitfalls and recipes (checked on 0.4.7)
  scripts/        check_spec.py (spec checker), make_blend.py (OBJ -> .blend, run in Blender),
                  compare.py (render beside the source image), feedback.py (check and save
                  Studio feedback records), decisions.py (locked values, rounds, diffs)
                  portable.py (what differs on Windows: npx, locks, UTF-8; use it, not fcntl/os.kill)
studio/           Atelier Studio, the 3D feedback viewer
  design/         approved design pages: viewer-draft-2.3.html (the agreed viewer), feedback-plan.html
  viewer/         the viewer (index.html, viewer.css, viewer.js); reads model.json + model.glb
                  (draw.js: draws only when the scene or view changes, drops shadows on slow computers; guide.js: the first-run guide;
                  queue.js: comments wait in a queue until the person presses Send;
                  assistant.js: the assistant's name. Never write "Claude" in on-screen text: use
                  ai("Ask {ai}"), or data-ai in HTML)
  bundle.py       builds a model, runs the checks, writes viewer + model.json + model.glb (+ the
                  previous build, for Before) to exports/<model>/studio/; --serve opens it. Numbers the
                  versions (versions.json: one more for each changed build that passes). Copies
                  three.js (pinned: THREE_VERSION, package.json) and Sculta's engine, each with its
                  licence, into vendor/, so the page needs no internet; without npm install the page
                  gets three.js from a CDN and has no Try sizes. New imports from three: add them
                  to THREE_FILES (tests/test_offline.py checks)
  tests/          viewer.e2e.mjs, loop.e2e.mjs, compare.e2e.mjs, offline.e2e.mjs and assistant.e2e.mjs,
                  headless-Chrome tests run by tests/test_studio.py, test_server.py, test_compare.py,
                  test_offline.py and test_assistants.py
                  (cd studio && npm install once; skipped without node/Chrome)
  server/         studio.py: serve / wait / reply / rebuild / away / status (milestone M3); End session in
                  the viewer stops it and tells Claude through wait; the
                  conversation is kept in exports/<model>/session/ by session.py
models/<name>/    one folder per model: spec.yaml, <name>.sculta, decisions.json, feedback/,
                  reference/ (images the model was made from)
exports/          generated files, git-ignored
tests/            checker and make_blend tests: python3 -m unittest discover tests
                  (Blender tests skip when Blender is not installed)
```

Nothing to install: Claude Code started in this folder finds `.claude/skills/atelier/SKILL.md`, a
short pointer that has Claude run `npm ci` in `studio/` the first time and then follow
`skill/SKILL.md`. Its frontmatter must match `skill/SKILL.md`'s (`tests/test_install.py`); put
instructions in `skill/SKILL.md`, never in the pointer. A personal link
(`~/.claude/skills/atelier`) wins over the pointer when both exist. That is only a problem if it
leads to another copy of the project. For the browser tests, run `npm install` in `studio/`.

## Roadmap

1. **Skill only** (built). SKILL.md enforcing spec → script → check → render → export with
   Sculta. Tested on five real objects: `models/stool`, `models/mug`, `models/enclosure`, and
   `models/bracket` and `models/plant_pot` (a blind test: built from the skill's instructions alone).
2. **Spec checker + decision log** (built). `skill/scripts/check_spec.py` compares Sculta's measured
   sizes and contacts against `spec.yaml` (hollow `cup` / `open_box` walls and floors included),
   and fails when a locked value moved; `decisions.py` locks values, closes rounds (recording the
   accepted build) and writes before/after diffs and commit messages.
3. **Studio, read-only** (viewer built: `studio/viewer/`, design `studio/design/viewer-draft-2.3.html`).
   Click a part or group to see its sizes and what's agreed, measure, agree sizes, ask for changes,
   pin comments. Comments, Agree and Try sizes go into a queue, sent together with one Send. Each request is an `atelier.feedback/1` record (`skill/scripts/feedback.py`) with a
   picture of the view. Earlier versions can be looked at from the Versions tab. A version is a changed model that
   passed its check; a round (`decisions.json`, comment ids) is one the person accepted. Photo compare (M4, built):
   the source photo beside the model from the photo's view, or faded over it (lined up from the
   spec's `image_box`); comments become `compare` records, with the spot clicked on the photo as
   `photo_point`. Download makes 3MF / STEP / GLB / STL in the page.
   Users are non-technical: plain words on screen, Apple-like design, laptop/desktop only.
4. **Studio, live** (built). Sculta's browser engine (`sculta-3d` `edge.mjs` + `sculta.wasm`,
   copied into each bundle) runs in the page: "Try sizes" (`liveui.js`, `live.js`) rebuilds in a
   few ms with plain-words checks and sends a change record with `live`; the section plane ("Cut":
   across / front to back / side to side, filled cut faces that can be picked and measured);
   reference objects ("Size": coin, phone, hand, A4 paper, person); ghost overlay of the previous
   version ("Before"); drag handles on the selected part's faces (`handles.js`), which find the
   setting that moves that face by trying each one, and send it as `live.drag`.
5. **Closed loop** (server built: `studio/server/`). The skill always opens Studio once a build passes, and
   shows no PNG or HTML page. "Send" delivers the queued feedback to Claude as one set (`POST api/batch`, `wait`), Claude answers in the viewer with Yes / Not now buttons (`reply`), and the viewer
   reloads after the rebuild with the previous version shown (`rebuild`).

Success measures per model: rounds to accept (target 2–3), floating/overlapping parts that reach
the person (0), regressions of accepted decisions (0), key-dimension error (within 1 mm).

## Conventions

- Units are millimetres everywhere unless a spec says otherwise.
- Part names: lowercase snake_case, numbered from 1 (`leg_1`, `leg_2`). Parameter names:
  `<part>_<property>` in scripts (`seat_thickness`), `part.property` in conversation and feedback.
- Give each part its own material name so renders and Blender show parts distinctly.
- Commit after each accepted round with a message that lists the edits,
  e.g. `stool: seat.edge_fillet 0 -> 8 mm`.
- Never commit files in `exports/`.
