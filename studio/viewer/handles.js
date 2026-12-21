// Drag handles for Atelier Studio (roadmap stage 4: "drag handles recorded as intents").
// When a part is selected, small grips sit on its faces: top and bottom, and the four sides for
// boxes, rods and discs. Which script setting a face follows is found by asking the engine: each
// setting is tried once a step up, and the one that moves this face (preferring one that changes
// the part's own size and moves least else) becomes the face's handle. Dragging maps the pointer,
// along the face's direction on screen, to that setting and rebuilds through "Try sizes", so the
// panel's field, its checks and its "agreed" warnings all show. Release keeps the draft; Escape
// puts it back. A model too heavy to try every setting on gets no grips (live.js, PROBE_LIMIT_MS);
// its sizes are changed in the panel. The drag itself is remembered and sent with "Ask ... for this" as live.drag.
import { pageTurn, rebuild, tooSlowToProbe } from "./live.js";
import { settingLabel } from "./liveui.js";

// Faces in the model's terms (mm, Z up): axis 0/1/2 = x/y/z, sign +1 = the max side.
export const FACES = [
  { face: "top", axis: 2, sign: 1 }, { face: "bottom", axis: 2, sign: -1 },
  { face: "right", axis: 0, sign: 1 }, { face: "left", axis: 0, sign: -1 },
  { face: "back", axis: 1, sign: 1 }, { face: "front", axis: 1, sign: -1 },
];
const SIDED = new Set(["box", "open_box", "rod", "disc"]);
const coord = (info, f) => (f.sign > 0 ? info.bbox_max : info.bbox_min)[f.axis];
const near = (a, b) => Math.abs(a - b) < 0.01;

// Which setting moves `part`'s face `f`, from a base build and one build per setting tried a step
// up: { param, perUnit (mm the face moves outward per unit of the setting), agreed } or null.
// Preferred, in order: it changes this part's own size along the face; it resizes other parts
// least; it moves everything else least; it moves the face most per step.
export function faceSetting(part, f, base, probes) {
  let best = null;
  for (const p of probes) {
    const a = base[part], b = p.built[part];
    if (!a || !b) continue;
    const moved = (coord(b, f) - coord(a, f)) * f.sign;
    if (near(moved, 0)) continue;
    const own = !near(b.size[f.axis], a.size[f.axis]);
    let other = 0, resized = 0;                      // how far everything else moves, and grows or shrinks
    for (const [n, x] of Object.entries(base)) {
      const y = p.built[n];
      if (!y) { other += 1e3; resized += 1e3; continue; }
      if (n !== part) for (let i = 0; i < 3; i++) resized += Math.abs(y.size[i] - x.size[i]);
      for (let i = 0; i < 3; i++) for (const k of ["bbox_min", "bbox_max"]) {
        if (n === part && i === f.axis && k === (f.sign > 0 ? "bbox_max" : "bbox_min")) continue;
        other += Math.abs(y[k][i] - x[k][i]);
      }
    }
    const c = { param: p.param, perUnit: moved / p.step, own, resized, other, agreed: p.agreed };
    const better = !best ? true : c.own !== best.own ? c.own : !near(c.resized, best.resized) ? c.resized < best.resized
      : !near(c.other, best.other) ? c.other < best.other : Math.abs(c.perUnit) > Math.abs(best.perUnit);
    if (better) best = c;
  }
  return best;
}

const round = (v) => Math.round(v * 1000) / 1000;
// The setting's new value for a drag that moved the face `mm` outward, snapped to the setting's step.
export function dragValue(v0, step, perUnit, mm) {
  let v = round(v0 + Math.round(mm / perUnit / step) * step);
  if (v <= 0 && v0 > 0) v = round(v0 - Math.floor((v0 - 1e-9) / step) * step);   // the smallest positive on the grid
  return v;
}

export function initHandles(ctx) {
  const { THREE, M, live, meshes, camera, controls, stage, state } = ctx;
  if (!live || !M.live?.params?.length) return null;
  const params = M.live.params.filter((p) => !p.name.endsWith("_count"));   // a count isn't a face's size
  const layer = document.createElement("div"); layer.className = "handles"; layer.id = "handles";
  stage.append(layer);
  const label = document.createElement("div"); label.className = "hlabel"; label.hidden = true; layer.append(label);

  const probes = new Map();         // settings (JSON) -> Promise<{ base, probes }>
  let tooSlow = false;              // once a build shows this model is too heavy, don't try again
  let original = null;              // the real model's build, for live.drag.from_mm
  let shown = { key: null, faces: [] }, els = [], drag = null, wanted = null, frame = 0;
  const GAP = 9;                    // px from the face to the grip's centre, outward

  const resolve = (n) => { const p = M.parts[n] || {}; return p.same_as ? { ...M.parts[p.same_as], ...p } : p; };
  async function probeAt(values) {
    if (tooSlow) return { base: {}, probes: [] };
    const key = JSON.stringify(values);
    if (!probes.has(key)) probes.set(key, (async () => {
      const src = await live.source();
      const base = await rebuild(M, src, values);
      const was = new Set(base.changed.filter((c) => c.agreed).map((c) => `${c.part}.${c.key}=${c.to}`));
      const out = [];
      if (tooSlowToProbe(base.ms, params.length)) { tooSlow = true; return { base: base.built, probes: out }; }
      for (const p of params) {
        await pageTurn();
        try {
          const r = await rebuild(M, src, { ...values, [p.name]: round(values[p.name] + p.step) });
          out.push({ param: p.name, step: p.step, built: r.built,
            agreed: p.locked || r.changed.some((c) => c.agreed && !was.has(`${c.part}.${c.key}=${c.to}`)) });
        } catch { /* this setting can't go a step up: it moves nothing here */ }
      }
      return { base: base.built, probes: out };
    })());
    if (probes.size > 40) probes.delete(probes.keys().next().value);
    return probes.get(key);
  }
  async function facesFor(part, values) {
    const { base, probes: list } = await probeAt(values);
    const shape = resolve(part).shape;
    return FACES.filter((f) => f.axis === 2 || SIDED.has(shape))
      .map((f) => ({ ...f, part, map: faceSetting(part, f, base, list) })).filter((f) => f.map);
  }

  // GLB frame (metres, Y up) <-> model (mm, Z up)
  const toGLB = (mm) => new THREE.Vector3(mm[0] / 1000, mm[2] / 1000, -mm[1] / 1000);
  const normalGLB = (f) => { const n = [0, 0, 0]; n[f.axis] = f.sign; return new THREE.Vector3(n[0], n[2], -n[1]); };
  const boxCache = new WeakMap();
  function boxMM(mesh) {
    let c = boxCache.get(mesh);
    if (!c) {
      const b = new THREE.Box3().setFromObject(mesh);
      const lo = [b.min.x, -b.max.z, b.min.y].map((v) => v * 1000), hi = [b.max.x, -b.min.z, b.max.y].map((v) => v * 1000);
      c = { lo, hi }; boxCache.set(mesh, c);
    }
    return c;
  }
  function facePoint(f) {
    const m = meshes[f.part]; if (!m) return null;
    const { lo, hi } = boxMM(m), p = lo.map((v, i) => (v + hi[i]) / 2);
    p[f.axis] = f.sign > 0 ? hi[f.axis] : lo[f.axis];
    return toGLB(p);
  }
  function screen(f) {
    const P = facePoint(f); if (!P) return null;
    const w = stage.clientWidth, h = stage.clientHeight, N = normalGLB(f);
    const a = P.clone().project(camera), b = P.clone().addScaledVector(N, 0.01).project(camera);
    if (a.z > 1 || Math.abs(a.x) > 1.05 || Math.abs(a.y) > 1.05) return null;
    const x = (a.x + 1) / 2 * w, y = (1 - a.y) / 2 * h, dx = (b.x - a.x) / 2 * w, dy = -(b.y - a.y) / 2 * h, len = Math.hypot(dx, dy);
    const facing = N.dot(camera.position.clone().sub(P)) > 0;
    return { x, y, u: [dx / len, dy / len], pxPerMm: len / 10, facing, P };
  }
  // Is something (another part, or this one) between the camera and the face's handle point?
  const ray = new THREE.Raycaster();
  function hidden(P) {
    const d = P.clone().sub(camera.position), dist = d.length();
    ray.set(camera.position, d.normalize()); ray.far = dist;
    const h = ray.intersectObjects(Object.values(meshes), false)[0];
    return !!h && h.distance < dist - Math.max(0.002, dist * 0.004);
  }

  function wording(f, v0, v) {
    const p = M.live.params.find((q) => q.name === f.map.param);
    return `${settingLabel(p.name)} ${v0} → ${v} mm${f.map.agreed ? " (agreed)" : ""}`;
  }
  function draw(faces) {
    els.forEach((e) => e.remove());
    els = faces.map((f) => {
      const b = document.createElement("button");
      b.type = "button"; b.className = "grip" + (f.map.agreed ? " agreed" : ""); b.dataset.face = f.face; b.dataset.setting = f.map.param;
      b.title = `Drag to change ${settingLabel(f.map.param).toLowerCase()}${f.map.agreed ? " (a size you agreed: it's only a try)" : ""}`;
      b.setAttribute("aria-label", b.title);
      b.addEventListener("pointerdown", (e) => start(e, f, b));
      layer.append(b); return b;
    });
  }

  // ---------- dragging ----------
  function start(e, f, el) {
    if (e.button !== 0) return;
    e.preventDefault(); e.stopPropagation();
    const s = screen(f); if (!s || s.pxPerMm < 0.05) return;
    const v0 = live.values()[f.map.param];
    drag = { f, el, s, x: e.clientX, y: e.clientY, v0, v: v0, controls: controls.enabled, pending: Promise.resolve() };
    controls.enabled = false;
    el.setPointerCapture(e.pointerId); el.classList.add("dragging"); layer.classList.add("dragging");
    live.open();
    label.hidden = false; label.textContent = wording(f, v0, v0); label.classList.toggle("agreed", f.map.agreed);
    document.querySelector("#hint").textContent = "Drag to try a new size. Press Esc to put it back.";
  }
  function move(e) {
    if (!drag) return;
    const d = drag, mm = ((e.clientX - d.x) * d.s.u[0] + (e.clientY - d.y) * d.s.u[1]) / d.s.pxPerMm;
    const p = M.live.params.find((q) => q.name === d.f.map.param);
    const v = dragValue(d.v0, p.step, d.f.map.perUnit, mm);
    if (v === d.v) return;
    d.v = v; label.textContent = wording(d.f, d.v0, v);
    d.pending = live.set(d.f.map.param, v);
  }
  async function end(cancel) {
    const d = drag; if (!d) return;
    drag = null; controls.enabled = d.controls;
    d.el.classList.remove("dragging"); layer.classList.remove("dragging"); label.hidden = true;
    if (cancel && d.v !== d.v0) d.pending = live.set(d.f.map.param, d.v0);
    await d.pending;
    if (cancel || d.v === d.v0) return;
    const r = live.result();
    if (!r?.built?.[d.f.part] || r.params[d.f.map.param] !== d.v) return;
    original ??= (await probeAt(live.original())).base;
    const at = (b) => Math.round(coord(b, d.f) * 10) / 10;
    live.setDrag({ param: d.f.map.param, value: d.v,
      drag: { part: d.f.part, face: d.f.face, from_mm: at(original[d.f.part]), to_mm: at(r.built[d.f.part]) } });
  }
  window.addEventListener("pointermove", move);
  window.addEventListener("pointerup", () => end(false));
  window.addEventListener("pointercancel", () => end(true));
  window.addEventListener("keydown", (e) => { if (e.key === "Escape" && drag) { e.preventDefault(); end(true); } }, true);

  // ---------- each frame ----------
  const put = (o, k, v) => { if (o[k] !== v) o[k] = v; };     // leave the page alone when nothing moved
  function place() {
    const st = state();
    const on = st.picked && !st.cut && !st.cmp && !st.viewing && st.tool === "point";
    if (!on) { if (shown.key !== null || wanted) { shown = { key: null, faces: [] }; wanted = null; draw([]); } put(layer, "hidden", true); return; }
    put(layer, "hidden", false);
    if (!drag) {
      const values = live.values(), key = st.picked + "|" + JSON.stringify(values);
      if (key !== shown.key && key !== wanted) {
        wanted = key;
        facesFor(st.picked, values).then((faces) => { if (wanted !== key) return; if (drag) { wanted = null; return; } shown = { key, faces }; draw(faces); })
          .catch(() => { if (wanted === key) { shown = { key, faces: [] }; draw([]); } });
      }
    }
    // Where each grip goes, a little outside its face. Grips in plain sight go first; one that would
    // sit on top of another is left out (a thin leg has four sides within a few pixels).
    const occlusion = ++frame % 6 === 0 || !shown.faces.every((f) => "behind" in f);
    const spots = shown.faces.map((f, i) => {
      const s = screen(f);
      if (!s || !Number.isFinite(s.u[0]) || (s.pxPerMm < 0.05 && els[i] !== drag?.el)) return null;
      if (occlusion) f.behind = !s.facing || hidden(s.P);
      return { i, s, x: s.x + s.u[0] * GAP, y: s.y + s.u[1] * GAP, behind: f.behind };
    });
    const kept = [];
    for (const p of spots.filter(Boolean).sort((a, b) => a.behind - b.behind || a.i - b.i)) {
      if (drag ? els[p.i] === drag.el : !kept.some((k) => Math.hypot(k.x - p.x, k.y - p.y) < 26)) kept.push(p);
    }
    shown.faces.forEach((f, i) => {
      const el = els[i], p = kept.find((k) => k.i === i); if (!el) return;
      if (!p) { put(el.style, "display", "none"); return; }
      const s = p.s;
      put(el.style, "display", "");
      const ang = Math.atan2(s.u[1], s.u[0]) * 180 / Math.PI + 90;
      const at = `translate(${p.x}px, ${p.y}px) translate(-50%, -50%) rotate(${ang}deg)`;
      if (el.at !== at) el.style.transform = el.at = at;
      if (el.classList.contains("behind") !== !!p.behind) el.classList.toggle("behind", !!p.behind);
      put(el.style, "cursor", Math.abs(s.u[1]) > Math.abs(s.u[0]) ? "ns-resize" : "ew-resize");
      if (drag?.el === el) {
        // just past the grip, outward along the drag, clear of it whichever way that points on screen
        const lw = label.offsetWidth, lh = label.offsetHeight;
        const off = Math.abs(s.u[0]) * lw / 2 + Math.abs(s.u[1]) * lh / 2 + 20;
        const W = stage.clientWidth, H = stage.clientHeight, clamp = (v, lo, hi) => Math.min(Math.max(v, lo), hi);
        const lx = clamp(p.x + s.u[0] * off, lw / 2 + 8, W - lw / 2 - 8), ly = clamp(p.y + s.u[1] * off, lh / 2 + 8, H - lh / 2 - 8);
        label.style.transform = `translate(${lx}px, ${ly}px) translate(-50%, -50%)`;
      }
    });
  }

  // read by studio/tests/handles.e2e.mjs
  window.atelierHandles = () => shown.faces.map((f, i) => {
    const el = els[i], r = el?.getBoundingClientRect(), s = screen(f);
    return { part: f.part, face: f.face, param: f.map.param, perUnit: f.map.perUnit, agreed: f.map.agreed,
      shown: !!el && el.style.display !== "none" && !layer.hidden, x: r ? r.left + r.width / 2 : null, y: r ? r.top + r.height / 2 : null,
      u: s?.u, pxPerMm: s?.pxPerMm };
  });
  window.atelierHandleLabel = () => (label.hidden ? null : label.textContent);
  return { place };
}
