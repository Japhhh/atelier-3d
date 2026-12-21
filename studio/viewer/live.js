// Live edits for Atelier Studio (roadmap stage 4): the Sculta engine runs in the page, so a person
// can try a size and see the model rebuilt in a few milliseconds. A try is a draft: nothing is
// saved. Sending it makes an ordinary "change" record for the assistant, who edits the real script, and
// bundle.py / check_spec.py stay the authoritative build and check.
//
// model.json "live" (written by studio/bundle.py): { engine, wasm, script, params: [{ name, value,
// step, locked }] }. Params are the script's top-level literal settings (`leg_diameter = 28`).

let enginePromise = null;
export function loadEngine(live) {
  enginePromise ??= import(new URL(live.engine, location.href).href)
    .then((m) => m.loadSculta(fetch(new URL(live.wasm, location.href).href)));
  return enginePromise;
}

const esc = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
// Replace a top-level `name = <number>` line, keeping its comment. Throws if there is none.
export function override(src, params) {
  let out = src;
  for (const [name, value] of Object.entries(params)) {
    const re = new RegExp(`^(${esc(name)}\\s*=\\s*)(-?[0-9]+(?:\\.[0-9]+)?(?:[eE][-+]?[0-9]+)?)(.*)$`, "m");
    const all = [...out.matchAll(new RegExp(re.source, "gm"))];
    if (!all.length) throw new Error(`no setting ${name} in the script`);
    const m = all[all.length - 1];                 // the last assignment is the one that counts
    out = out.slice(0, m.index) + `${m[1]}${value}${m[3]}` + out.slice(m.index + m[0].length);
  }
  return out;
}

const partName = (n) => n.replace(/_(\d+)$/, " $1").replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());

// Sizes a spec part promises, read off a measured box like check_spec.py does: rods and discs
// have two equal sides (the diameter); boxes, open boxes and cups stand upright: x, y, z.
export function measuredSizes(shape, size) {
  if (shape === "box" || shape === "open_box") return { width: size[0], depth: size[1], height: size[2] };
  if (shape === "cup") return { diameter: (size[0] + size[1]) / 2, height: size[2] };
  if (shape !== "rod" && shape !== "disc") return {};
  const pairs = [[0, 1, 2], [0, 2, 1], [1, 2, 0]].map(([i, j, k]) => ({ d: (size[i] + size[j]) / 2, other: size[k], gap: Math.abs(size[i] - size[j]) }));
  const best = pairs.sort((a, b) => a.gap - b.gap)[0];
  return shape === "rod" ? { diameter: best.d, length: best.other } : { diameter: best.d, thickness: best.other };
}

function resolve(parts, name) {
  const own = parts[name] || {};
  return own.same_as && parts[own.same_as] ? { ...parts[own.same_as], ...own } : own;
}
const ownerOf = (parts, name, key) => { const p = parts[name] || {}; return p.same_as && !(key in p) ? p.same_as : name; };

// Which promised sizes the try changes, with "agreed" marked: [{ part, key, from, to, agreed }].
export function changedSizes(M, built) {
  const out = [];
  for (const [name, info] of Object.entries(built)) {
    const spec = resolve(M.parts, name);
    const got = measuredSizes(spec.shape, info.size);
    for (const [key, to] of Object.entries(got)) {
      const from = spec[key];
      if (typeof from !== "number" || Math.abs(from - to) < 0.05) continue;
      const owner = ownerOf(M.parts, name, key);
      out.push({ part: name, key, owner, from, to: Math.round(to * 10) / 10,
        agreed: `${name}.${key}` in M.locked || `${owner}.${key}` in M.locked });
    }
  }
  return out;
}

// The step 3 checks that matter while trying sizes, in plain words. [] when all is well.
export function problems(M, built, lint) {
  const out = [];
  const names = Object.keys(M.parts);
  for (const n of names) if (!built[n]) out.push(`${partName(n)} is missing.`);
  for (const [n, info] of Object.entries(built)) if (info.watertight === false) out.push(`${partName(n)} has a hole in its surface.`);
  const kind = {};
  for (const c of lint.contacts || []) kind[[c.a, c.b].sort().join("|")] = c.kind;
  const allowed = new Set((M.contacts || []).filter((c) => c.overlap).map((c) => [c.a.split(".")[0], c.b.split(".")[0]].sort().join("|")));
  for (const [pair, k] of Object.entries(kind)) {
    if (k === "Intersecting" && !allowed.has(pair)) { const [a, b] = pair.split("|"); out.push(`${partName(a)} and ${partName(b)} run into each other.`); }
  }
  for (const c of M.contacts || []) {
    const a = c.a.split(".")[0];
    if (c.b === "floor") {
      if (built[a] && Math.abs(built[a].bbox_min[2]) > 0.05) out.push(`${partName(a)} no longer stands on the floor.`);
      continue;
    }
    const b = c.b.split(".")[0], k = kind[[a, b].sort().join("|")];
    // the same rule as check_spec.py: flush contact, or an overlap the spec allows
    if (k !== (c.overlap ? "Intersecting" : "FlushContact")) out.push(k === "Intersecting"
      ? `${partName(a)} and ${partName(b)} run into each other.` : `${partName(a)} no longer touches ${partName(b)}.`);
  }
  return [...new Set(out)];
}

// Trying every setting once (drag handles, "Agreed" marks) takes one rebuild per setting. On a model
// with many settings and much detail that is most of a minute, so it's skipped when it would take
// longer than this; between tries the page gets a turn, so it never looks frozen.
export const PROBE_LIMIT_MS = 6000;
export const tooSlowToProbe = (ms, settings) => ms * settings > PROBE_LIMIT_MS;
export const pageTurn = () => new Promise((r) => setTimeout(r, 0));

// One rebuild: { glb, built, lint, problems, changed, ms } or throws with a plain message.
export async function rebuild(M, src, params) {
  const engine = await loadEngine(M.live);
  const t = performance.now(), s = engine.createSession();
  try {
    let obs;
    try { obs = s.eval(override(src, params), { strict: true }); }
    catch (e) { throw new Error("That size doesn't work for this model.", { cause: e }); }
    if (!obs.ok) throw new Error("That size doesn't work for this model.");
    const lint = s.lint(), glb = s.exportSceneBytes("glb");
    return { glb, built: obs.parts, lint, problems: problems(M, obs.parts, lint), changed: changedSizes(M, obs.parts), ms: performance.now() - t };
  } finally { s.free(); }
}
