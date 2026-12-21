// Atelier Studio viewer (milestone M2). Loads model.json + model.glb written by studio/bundle.py,
// lets a person point at parts, measure, agree sizes and ask for changes, and turns each request
// into an atelier.feedback/1 record (checked and saved by skill/scripts/feedback.py). Records wait in
// the queue (queue.js) until the person presses Send. With the Studio server (studio/server/studio.py,
// M3) they then go to POST api/batch together, and the conversation with the assistant comes back from
// GET api/session; without it they wait in this browser's storage and are sent as soon as it connects.
// Live viewing tools (roadmap stage 4): Cut slices the model with a section plane, Size puts a
// familiar object beside it. Neither changes the feedback records.
import * as THREE from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { initLive } from "./liveui.js";
import { initExport } from "./export.js";
import { ai, setAssistant } from "./assistant.js";
import { initEnd } from "./end.js";
import { initDraw } from "./draw.js";
import { initGuide } from "./guide.js";
import { isEnter, deliver, initQueue, pictures } from "./queue.js";
import { initHandles } from "./handles.js";
import { RoundedBoxGeometry } from "three/addons/geometries/RoundedBoxGeometry.js";
import { mergeGeometries } from "three/addons/utils/BufferGeometryUtils.js";

const $ = (s) => document.querySelector(s);
const ICON_CHEV = '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M9 6l6 6-6 6"/></svg>';
const ICON_FOLDER = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M3.5 7.5a2 2 0 0 1 2-2h4l2 2h7a2 2 0 0 1 2 2v7.5a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/></svg>';
const ICON_CLOCK = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/></svg>';
const ICON_CHECK = '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>';

// ---------- plain words ----------
export const partName = (n) => n.replace(/_(\d+)$/, " $1").replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
export const sizeName = (k) => ({ edge_fillet: "Edge rounding", diameter: "Diameter", thickness: "Thickness", length: "Length",
  width: "Width", depth: "Depth", height: "Height", base_diameter: "Base diameter", wall: "Wall", bottom_thickness: "Bottom thickness" }[k]
  || k.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase()));
const sideName = { top: "the top", bottom: "the underside", side: "the side" };
const esc = (t) => String(t).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

// ---------- state ----------
let M = null;                       // model.json
const meshes = {}, ghosts = [];
let lastLift = 0;                   // how far the floating bars lift the view (px)
let cmp = null;                     // compare-with-photo state, null when off
let cut = null;                     // cut-through (section plane) state, null when off
let ref = null;                     // the familiar object shown for size, null when off
let lift = 0;                       // pixels the view is raised so the floating bars don't cover the model
let picked = null, pickedGroup = null, more = [], hit = null, tool = "point", measureA = null, mObjs = [], pins = 0, home = null;
const open = new Set();

// ---------- spec helpers ----------
function resolved(name) { const p = M.parts[name] || {}; return p.same_as ? { ...M.parts[p.same_as], ...p } : p; }
function sizes(name) { return Object.entries(resolved(name)).filter(([, v]) => typeof v === "number"); }
const owner = (name, key) => { const p = M.parts[name] || {}; return p.same_as && !(key in p) ? p.same_as : name; };
const isAgreed = (name, key) => `${name}.${key}` in M.locked || `${owner(name, key)}.${key}` in M.locked;
const groupOf = (n) => Object.keys(M.groups).find((g) => M.groups[g].parts.includes(n));

// ---------- scene ----------
const stage = $("#stage");
const renderer = (() => {
  try { return new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true, stencil: true }); }
  catch (e) { $("#hint").textContent = "This browser can't show 3D. Update it, or turn on graphics acceleration in its settings."; throw e; }
})();
renderer.localClippingEnabled = true;            // the Cut tool clips the model's materials
renderer.setPixelRatio(window.devicePixelRatio); renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFSoftShadowMap;
renderer.toneMapping = THREE.ACESFilmicToneMapping; renderer.toneMappingExposure = 1.05;
stage.prepend(renderer.domElement);
const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(30, 1, 0.005, 50);
scene.add(new THREE.HemisphereLight(0xffffff, 0x9aa0aa, 2.2));
const sun = new THREE.DirectionalLight(0xffffff, 2.0); sun.castShadow = true;
sun.shadow.mapSize.set(2048, 2048); sun.shadow.radius = 6; sun.shadow.bias = -0.0004; sun.shadow.normalBias = 0.01;
scene.add(sun, sun.target);
const ground = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), new THREE.ShadowMaterial({ opacity: 0.16 }));
ground.rotation.x = -Math.PI / 2; ground.receiveShadow = true; scene.add(ground);
const controls = new OrbitControls(camera, renderer.domElement); controls.enableDamping = true; controls.dampingFactor = 0.08;
controls.maxPolarAngle = Math.PI * 0.49;
// No frosted glass where it would cost too much: without a graphics chip (the browser then draws with
// the processor, and the blur starved the rebuild), or once turning the model isn't smooth.
const chip = (() => { const gl = renderer.getContext(), x = gl.getExtension("WEBGL_debug_renderer_info"); return String(gl.getParameter(x ? x.UNMASKED_RENDERER_WEBGL : gl.RENDERER)); })();
let smooth = !/swiftshader|llvmpipe|softpipe|basic render|software/i.test(chip);
const view = initDraw({ renderer, scene, camera, sun, onUneven: () => { smooth = false; document.documentElement.classList.add("plain"); },
  onSlow: () => renderer.setPixelRatio(Math.min(1, renderer.getPixelRatio())) });
document.addEventListener("visibilitychange", view.rest);     // a hidden page's frames stop: not a slow computer
function resize() { const w = stage.clientWidth, h = stage.clientHeight; renderer.setSize(w, h); view.again(); camera.aspect = w / h; applyOffset(); view.draw(true);
  if (cmp?.mode === "over" && !cmp.moving) requestAnimationFrame(lineUp); }
new ResizeObserver(resize).observe(stage); resize();

// GLB is metres, Y up. The model and the records are millimetres, Z up: (x, y, z)_model = 1000 * (x, -z, y)_glb
export const toMM = (v) => [v.x * 1000, -v.z * 1000, v.y * 1000].map((n) => Math.round(n * 10) / 10);
const toDir = (v) => [v.x, -v.z, v.y].map((n) => Math.round(n * 1000) / 1000);
const faceOf = (n) => (n.y > 0.9 ? "top" : n.y < -0.9 ? "bottom" : "side");

// floor grid sized to the model: 10 mm lines and 100 mm squares (1 m squares for big models)
const gridGroup = new THREE.Group(); scene.add(gridGroup);
function gridLines(size, step, opacity) {
  const pts = [], h = size / 2;
  for (let v = -h; v <= h + 1e-9; v += step) pts.push(-h, 0, v, h, 0, v, v, 0, -h, v, 0, h);
  const g = new THREE.BufferGeometry(); g.setAttribute("position", new THREE.Float32BufferAttribute(pts, 3));
  return new THREE.LineSegments(g, new THREE.LineBasicMaterial({ color: 0x8e8e93, transparent: true, opacity, depthWrite: false }));
}
const AX = [["X", 0xff3b30, new THREE.Vector3(1, 0, 0)], ["Y", 0x34c759, new THREE.Vector3(0, 0, -1)], ["Z", 0x0a84ff, new THREE.Vector3(0, 1, 0)]];
// `cover`: how far from the middle the floor must reach (for a size reference beside the model)
function disposeAll(root) { root.traverse((o) => { o.geometry?.dispose(); (Array.isArray(o.material) ? o.material : [o.material]).forEach((m) => m?.dispose()); }); }
function buildGrid(span, cover = 0) {
  disposeAll(gridGroup); gridGroup.clear();
  const big = span > 1.5, major = big ? 1 : 0.1, minor = big ? 0.1 : 0.01;
  const size = Math.max(2 * major, Math.ceil(Math.max(span * 3, cover * 2.3) / major) * major);
  const a = gridLines(size, minor, 0.06), b = gridLines(size, major, 0.2);
  a.position.y = 0.0002; b.position.y = 0.0004; gridGroup.add(a, b);
  for (const [, col, dir] of AX) {
    const g = new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(0, 0.0006, 0), dir.clone().multiplyScalar(span * 0.35).add(new THREE.Vector3(0, 0.0006, 0))]);
    gridGroup.add(new THREE.Line(g, new THREE.LineBasicMaterial({ color: col })));
  }
  $("#scale span").textContent = `Grid squares: ${big ? "1 m" : "10 cm"}`;
  ground.scale.set(size, size, 1);
}
// Every frame, but the page is touched only when something moved: each touch makes the browser
// repaint the frosted panels, which kept a processor busy with nobody using Studio.
let gizmoHTML = "";
function drawGizmo() {
  const q = camera.quaternion.clone().invert();
  const items = AX.map(([label, col, dir]) => { const v = dir.clone().applyQuaternion(q);
    return { label, col: "#" + col.toString(16).padStart(6, "0"), x: v.x * 24, y: -v.y * 24, z: v.z }; }).sort((a, b) => a.z - b.z);
  const html = "<title>Z points up. Drag the model to turn it.</title>" + items.map((a) =>
    `<line x1="0" y1="0" x2="${a.x.toFixed(1)}" y2="${a.y.toFixed(1)}" stroke="${a.col}" stroke-width="2.2" stroke-linecap="round" opacity="${a.z > 0 ? 0.45 : 1}"/>`
    + `<circle cx="${a.x.toFixed(1)}" cy="${a.y.toFixed(1)}" r="7.5" fill="${a.col}" opacity="${a.z > 0 ? 0.55 : 1}"/>`
    + `<text x="${a.x.toFixed(1)}" y="${(a.y + 3.4).toFixed(1)}" text-anchor="middle" fill="#fff">${a.label}</text>`).join("");
  if (html !== gizmoHTML) $("#gizmo").innerHTML = gizmoHTML = html;
}

// Frame the whole model from a direction, for a view `aspect` wide (half the stage when side by side).
// `fit` is what to frame: the model (home), or the model and the size reference beside it.
function frame(dir, aspect, fit = home) {
  const h = stage.clientHeight || 1, v0 = THREE.MathUtils.degToRad(camera.fov) / 2, hz = Math.atan(Math.tan(v0) * aspect);
  const v = Math.atan(Math.tan(v0) * Math.max(0.5, (h - 2 * lift) / h));      // the floating bars take some height
  const dist = fit.radius * 1.15 / Math.sin(Math.min(v, hz));
  controls.target.copy(fit.target); camera.position.copy(fit.target).addScaledVector(dir, dist); controls.update();
}
function goHome() { if (cmp) return photoView(); frame(home.dir, camera.aspect, ref ? ref.fit : home); }

// ---------- overlays ----------
const overlays = $("#overlays"), tracked = [];
function addOverlay(el, point, tag) { overlays.appendChild(el); tracked.push({ el, point, tag }); }
function placeOverlays() { const w = stage.clientWidth, h = stage.clientHeight;
  for (const t of tracked) { const p = t.point.clone().project(camera);
    const at = `${((p.x + 1) / 2 * w).toFixed(2)}px ${((1 - p.y) / 2 * h).toFixed(2)}px ${p.z < 1}`; if (at === t.at) continue;
    t.at = at; const [left, top] = at.split(" ");
    t.el.style.left = left; t.el.style.top = top; t.el.style.display = p.z < 1 ? "" : "none"; } }

// ---------- sidebar ----------
const hex = (m) => "#" + m.material.color.getHexString();
const partRow = (n, child) => `<button class="row${child ? " child" : ""}" data-part="${n}"><span class="swatch" style="background:${hex(meshes[n])}"></span>${partName(n)}${M.parts[n]?.same_as ? `<span class="meta">like ${partName(M.parts[n].same_as)}</span>` : ""}</button>`;
// The tab and the folded groups are remembered, so a rebuild (which reloads the page) keeps them.
const SIDE = () => `atelier.side.${M.name}`;
function keepSide() {
  try { sessionStorage.setItem(SIDE(), JSON.stringify({ tab: $("#sd2").checked ? "versions" : "parts", closed: Object.keys(M.groups).filter((g) => !open.has(g)) })); } catch { /* not kept */ }
}
function showSide() {
  const versions = $("#sd2").checked, any = open.size > 0;
  $("#parts").hidden = versions; $("#versions").hidden = !versions;
  const all = $("#collapse-all"), say = any ? "Collapse all" : "Expand all";      // an arrow, like the groups' own
  all.hidden = !Object.keys(M.groups).length; all.classList.toggle("away", versions); all.classList.toggle("open", any);
  all.title = say; all.setAttribute("aria-label", say);
}
function startSide() {
  let was = null;
  try { was = JSON.parse(sessionStorage.getItem(SIDE())); } catch { /* start fresh */ }
  for (const id of Object.keys(M.groups)) if (!was?.closed?.includes(id)) open.add(id);
  $(was?.tab === "versions" ? "#sd2" : "#sd1").checked = true;
  document.querySelectorAll("[name=side]").forEach((r) => r.addEventListener("change", () => { showSide(); keepSide(); }));
  $("#collapse-all").addEventListener("click", () => {
    if (open.size) open.clear(); else Object.keys(M.groups).forEach((g) => open.add(g));
    buildParts();
  });
  showSide();
}
function buildParts() {
  const grouped = new Set(Object.values(M.groups).flatMap((g) => g.parts));
  let html = "";
  for (const [id, g] of Object.entries(M.groups)) {
    html += `<div class="row" data-group="${id}" role="button"><button class="chev${open.has(id) ? " open" : ""}" data-chev="${id}" aria-label="Show or hide ${esc(g.title)}">${ICON_CHEV}</button>${ICON_FOLDER}${esc(g.title)}<span class="meta">${g.parts.length}</span></div>`;
    if (open.has(id)) html += g.parts.filter((n) => meshes[n]).map((n) => partRow(n, true)).join("");
  }
  html += Object.keys(meshes).filter((n) => !grouped.has(n)).sort().map((n) => partRow(n, false)).join("");
  $("#parts").innerHTML = html;
  document.querySelectorAll("[data-part]").forEach((b) => b.addEventListener("click", (e) => (e.shiftKey ? alsoPick([b.dataset.part]) : pick(b.dataset.part, null))));
  document.querySelectorAll("[data-chev]").forEach((b) => b.addEventListener("click", (e) => { e.stopPropagation();
    open.has(b.dataset.chev) ? open.delete(b.dataset.chev) : open.add(b.dataset.chev); buildParts(); }));
  document.querySelectorAll("[data-group]").forEach((r) => r.addEventListener("click", (e) => (e.shiftKey && picked ? alsoPick(M.groups[r.dataset.group].parts) : pickGroup(r.dataset.group))));
  markSidebar(); showSide(); keepSide();
}
function markSidebar() {
  document.querySelectorAll("[data-part]").forEach((b) => { b.classList.toggle("selected", !pickedGroup && pickedNames().includes(b.dataset.part));
    b.classList.toggle("ingroup", !!pickedGroup && M.groups[pickedGroup].parts.includes(b.dataset.part)); });
  document.querySelectorAll("[data-group]").forEach((r) => { const id = r.dataset.group; r.classList.toggle("selected", id === pickedGroup);
    r.classList.toggle("ingroup", id !== pickedGroup && !open.has(id) && M.groups[id].parts.some((n) => pickedNames().includes(n))); });      // a picked part is folded away in here
}
// Every new model is a version. Earlier ones can be looked at (read-only) when their build was kept; "now" goes back.
let viewing = null;                 // the version shown instead of now, or null
const madeAt = (v) => { const d = new Date(v.at || NaN); return isNaN(d) ? "" : `, made ${d.toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}`; };
function buildVersions() {
  const row = (v, now) => {
    const same = !now && v.build === M.build, can = now || (v.glb && !same);
    const tip = now ? `The model as it is now${madeAt(v)}` : same ? "The same as now." : can ? `Show version ${v.version}${madeAt(v)}` : "This version wasn't kept, so it can't be shown.";
    const meta = [v.accepted && "agreed", now ? "now" : same && "same as now"].filter(Boolean).join(", ");
    return `<button type="button" class="row${viewing === (now ? null : v.version) ? " selected" : ""}" data-version="${now ? "now" : v.version}" title="${esc(tip)}"${can ? "" : " disabled"}>${ICON_CLOCK} Version ${v.version}<span class="meta">${meta}</span></button>`;
  };
  const current = M.versions.find((v) => v.version === M.version) || { version: M.version };
  $("#versions").innerHTML = row(current, true) + M.versions.filter((v) => v !== current).sort((a, b) => b.version - a.version).map((v) => row(v, false)).join("");
  document.querySelectorAll("[data-version]").forEach((b) => b.addEventListener("click", () => viewVersion(b.dataset.version)));
}
let viewSeq = 0, liveApi = null;
async function viewVersion(r) {
  const mine = ++viewSeq;                       // a later click wins over a slow load
  if (r === "now") { viewing = null; showDraft(null); buildVersions(); liveApi?.update(); return; }  // a try in progress comes back
  const v = M.versions.find((x) => String(x.version) === r);
  if (!v?.glb) return;
  const g = await loadGLB(v.glb);
  if (mine !== viewSeq) return;
  showDraft(g.scene); viewing = v.version; buildVersions();
  $("#hint").textContent = `You're looking at version ${v.version}. Click Version ${M.version} to go back to now.`;
}

// ---------- selection ----------
function highlight(names) { lit = names; for (const [n, m] of Object.entries(meshes)) {
  m.material.emissive.set(names.includes(n) ? 0x4a3410 : 0x000000); cut?.caps[n]?.material.emissive.set(names.includes(n) ? 0x4a3410 : 0x000000); } }
// Everything that's picked: one part, a group's parts, or several picked with Shift (`more` holds those
// after the first, each with the spot that was clicked).
const pickedNames = () => (pickedGroup ? M.groups[pickedGroup].parts : picked ? [picked, ...more.map((x) => x.name)] : []);
const isMany = () => more.length > 0;
// Shift: add parts to what's picked, or take them out when they're all in it already.
function alsoPick(names, h = null) {
  names = names.filter((n) => meshes[n]);
  if (!picked) return names.length > 1 ? pickMany(names.map((name) => ({ name, hit: null }))) : pick(names[0], h);
  const now = pickedGroup ? pickedNames().map((name) => ({ name, hit: null })) : [{ name: picked, hit }, ...more];
  const has = (n) => now.some((x) => x.name === n);
  const next = names.every(has) ? now.filter((x) => !names.includes(x.name)) : [...now, ...names.filter((n) => !has(n)).map((name) => ({ name, hit: h }))];
  if (next.length) pickMany(next);             // (the last one stays)
}
function pickMany(list) {
  pick(list[0].name, list[0].hit);
  if (list.length === 1) return;
  more = list.slice(1);
  const shut = more.map((x) => groupOf(x.name)).filter((g) => g && !open.has(g));
  if (shut.length) { shut.forEach((g) => open.add(g)); buildParts(); }
  highlight(pickedNames()); markSidebar();
  $("#p-title").textContent = `${list.length} parts`;
  $("#p-where").textContent = `${pickedNames().map(partName).join(", ")}. Your comment will be about all of them.`;
  $("#p-sizes").innerHTML = ""; $("#p-helper").style.display = "none";
  $("#k1").checked = true; updateForm();
}
function pickGroup(id) {
  const g = M.groups[id];
  pick(g.parts[0], null);
  pickedGroup = id; highlight(g.parts); markSidebar();
  $("#p-title").textContent = g.title;
  $("#p-where").textContent = `A group of ${g.parts.length} parts: ${g.parts.map(partName).join(", ")}.`
    + (g.parts.every((n) => n === g.parts[0] || M.parts[n]?.same_as === g.parts[0]) ? " They share these sizes, so a change applies to all of them." : "");
}
// Agreeing a size is queued like everything else (copies share it: agreeing Leg 1's agrees Leg 2's)
const isQueued = (name, key) => !!queue?.list().some((r) => { const [n, k] = r.kind === "keep" ? r.edit.param.split(".") : []; return k === key && owner(n, k) === owner(name, key); });
function drawSizes(name) {
  $("#p-sizes").innerHTML = sizes(name).map(([k, v]) => {
    const src = M.sources[`${name}.${k}`] ?? M.sources[`${owner(name, k)}.${k}`];
    const unc = M.uncertainty[`${name}.${k}`] ?? M.uncertainty[`${owner(name, k)}.${k}`];
    const srcTag = src === "assumed" ? '<span class="tag guess">Please check</span> '
      : src === "image" ? `<span class="tag photo" title="Measured from your photo${unc ? `, ± ${unc} %` : ""}">From photo</span> ` : "";
    const status = isAgreed(name, k) ? '<span class="tag agreed">Agreed</span>'
      : isQueued(name, k) ? '<span class="tag queued" title="In your queue. It counts once you press Send.">Queued</span>'
      : `<button type="button" class="agree" data-agree="${k}" title="Happy with this size? Agree it, and it won't change without asking you.">${ICON_CHECK}Agree</button>`;
    return `<tr><td>${sizeName(k)}</td><td class="v">${v} mm</td><td style="text-align:right;white-space:nowrap">${srcTag}${status}</td></tr>`;
  }).join("");
  document.querySelectorAll("[data-agree]").forEach((b) => b.addEventListener("click", () => agree(b.dataset.agree)));
}
function pick(name, h) {
  picked = name; hit = h; pickedGroup = null; more = []; highlight([name]);
  const grp = groupOf(name); if (grp && !open.has(grp)) { open.add(grp); buildParts(); }
  markSidebar();
  $("#p-title").textContent = partName(name);
  const via = M.parts[name]?.same_as;
  $("#p-where").textContent = (h ? `You clicked ${h.cutFace ? "the cut face" : sideName[h.face]}, ${Math.round(h.point_mm[2])} mm up.` : "Selected from the sidebar.")
    + (grp ? ` Part of ${M.groups[grp].title}.` : "") + (via ? ` Same sizes as ${partName(via)}.` : "");
  drawSizes(name);
  $("#p-helper").style.display = sizes(name).some(([k]) => !isAgreed(name, k)) ? "" : "none";
  $("[name=param]").innerHTML = sizes(name).map(([k, v]) => `<option value="${k}">${sizeName(k)} · now ${v} mm</option>`).join("");
  $("#fb").style.display = ""; updateForm();
  $("#hint").textContent = "Say what you'd like, then press Enter. Hold Shift to pick more parts.";
  guide?.picked();
}
function updateForm() {
  if (!picked) { $("#k1").checked = true; }
  $("#fb .seg").style.display = picked && !isMany() ? "" : "none";      // several parts: a comment about all of them
  $("label[for=k1]").textContent = cmp ? "Compare" : "Comment";
  $("textarea[name=text]").placeholder = cmp ? "What looks different from the photo?" : isMany() ? "What would you like for these parts?" : "Add a note (optional for a size change)";
  const kind = new FormData($("#fb")).get("kind"), key = $("[name=param]").value;
  $("#size-row").style.display = kind === "comment" ? "none" : "";
  $("#to-wrap").style.display = kind === "change" ? "flex" : "none";
  const msg = picked && kind === "change" && isAgreed(picked, key) ? "You agreed this size earlier. {Ai} will check with you before changing it." : "";
  $("#note").dataset.ai = msg; $("#note").textContent = ai(msg); $("#note").style.display = msg ? "block" : "none";
}
$("#fb").addEventListener("change", updateForm);

// ---------- tools ----------
document.querySelectorAll("[data-tool]").forEach((b) => b.addEventListener("click", () => {
  const t = b.dataset.tool;
  if (t === "reset") return goHome();
  if (t === "grid") { const on = !b.classList.contains("on"); b.classList.toggle("on", on); gridGroup.visible = on; $("#scale").style.display = on ? "" : "none"; return; }
  if (t === "ghost") { const on = !b.classList.contains("on"); b.classList.toggle("on", on); ghosts.forEach((g) => g.visible = on); $("#key").style.display = on ? "flex" : "none"; return; }
  if (t === "photo") return compare(!b.classList.contains("on"));
  if ((t === "cut" || t === "ref") && !modelBox) return;     // the model isn't in yet
  if (t === "cut") return setCut(!cut);
  if (t === "ref") return setRef(ref ? null : defaultRef());
  tool = t; measureA = null;
  document.querySelectorAll("[data-tool=point],[data-tool=measure]").forEach((x) => x.classList.toggle("on", x === b));
  $("#hint").textContent = t === "measure" ? "Click two points to measure between them." : cut ? "Slide to move the cut. Click a cut face to point at it." : HINT;
}));

// ---------- compare with the photo (M4) ----------
// Side by side: the photo on the left half, the model framed in the right half from the photo's
// view. Over the model: the photo faded over the model, fitted to it from the spec's image_box
// (where the object sits in the photo) and movable by hand. Comments sent meanwhile are
// "compare" records that say how the person was comparing and, if they clicked one, which spot
// of the photo they meant (photo_point, fractions across and down).
// Views as in Sculta, in the GLB's frame (Y up, the model's front faces +Z).
const VIEW_DIR = { front: [0, 0, 1], back: [0, 0, -1], right: [1, 0, 0], left: [-1, 0, 0], top: [0, 1, 0.002], iso: [1, 1, 1] };
const VIEW_NAME = { front: "the front", back: "the back", right: "the right", left: "the left", top: "above", iso: "the front-right corner" };
function photoDir() { return new THREE.Vector3(...(VIEW_DIR[M.image?.view] || VIEW_DIR.iso)).normalize(); }
// Side by side shifts the view into the right half; the floating bars above the toolbar lift it
// so the model isn't hidden behind them.
function applyOffset() {
  const w = stage.clientWidth, h = stage.clientHeight;
  const bars = [...document.querySelectorAll("#floatbars > *")].filter((b) => b.style.display && b.style.display !== "none").length;
  lift = bars ? Math.round(($("#floatbars").offsetHeight + 8) / 2) : 0;
  const before = lastLift; lastLift = lift;
  if (cmp?.mode === "side" || lift) camera.setViewOffset(w, h, cmp?.mode === "side" ? -w / 4 : 0, lift, w, h); else camera.clearViewOffset();
  camera.updateProjectionMatrix();
  // the faded photo moves with the model: fitted again, or (moved by hand) shifted by the same lift
  if (cmp?.mode === "over" && cmp.rect && lift !== before) {
    if (cmp.moving || cmp.placedByHand) { cmp.rect.y -= lift - before; placeOver(); } else requestAnimationFrame(lineUp);
  }
}
function photoView() {
  frame(photoDir(), cmp?.mode === "side" ? camera.aspect / 2 : camera.aspect);
  if (cmp?.mode === "over") requestAnimationFrame(lineUp);
}
// The model's outline on screen, in stage pixels, from its vertices (bounding-box corners overshoot round parts).
function screenBox() {
  const w = stage.clientWidth, h = stage.clientHeight, v = new THREE.Vector3();
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  camera.updateMatrixWorld();
  for (const m of Object.values(meshes)) {
    const pos = m.geometry.attributes.position, step = Math.max(1, Math.floor(pos.count / 4000));
    for (let i = 0; i < pos.count; i += step) {
      v.fromBufferAttribute(pos, i).applyMatrix4(m.matrixWorld).project(camera);
      const x = (v.x + 1) / 2 * w, y = (1 - v.y) / 2 * h;
      x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y);
    }
  }
  return { x0, y0, x1, y1 };
}
function placeOver() {
  const el = $("#cmp-over"), r = cmp.rect;
  Object.assign(el.style, { left: r.x + "px", top: r.y + "px", width: r.w + "px", height: r.h + "px", opacity: cmp.opacity });
}
function lineUp() {
  const img = $("#cmp-over"), nw = img.naturalWidth, nh = img.naturalHeight;
  if (!cmp || !nw) return;
  const s = screenBox(), mw = s.x1 - s.x0, mh = s.y1 - s.y0, box = M.image.box;
  let k, cx, cy;
  if (box) {        // the object's box in the photo lands on the model's outline
    k = (mw / ((box.right - box.left) * nw) + mh / ((box.bottom - box.top) * nh)) / 2;
    cx = (box.left + box.right) / 2 * nw * k; cy = (box.top + box.bottom) / 2 * nh * k;
  } else {          // no box: assume the object fills most of the photo's height
    k = mh / (0.8 * nh); cx = nw * k / 2; cy = nh * k / 2;
  }
  cmp.placedByHand = false;
  cmp.rect = { x: (s.x0 + s.x1) / 2 - cx, y: (s.y0 + s.y1) / 2 - cy, w: nw * k, h: nh * k };
  placeOver();
}
function setCompareMode(mode) {
  cmp.mode = mode;
  $("#cmp-side").style.display = mode === "side" ? "flex" : "none";
  $("#cmp-over").style.display = mode === "over" ? "block" : "none";
  $("#cmp-bar").classList.toggle("over", mode === "over");
  setMoving(false); applyOffset(); photoView();
  $("#hint").textContent = mode === "side" ? "Click a spot on the photo or a part of the model, then say what's different."
    : "Turn the model to line it up with the photo. Click a part to point at it.";
}
function setMoving(on) {
  cmp.moving = on; $("#cmp-move").classList.toggle("on", on); $("#cmp-over").classList.toggle("moving", on);
  controls.enabled = !on;
}
function compare(on) {
  $("#photo-btn").classList.toggle("on", on); stage.classList.toggle("cmp-on", on);
  $("#cmp-bar").style.display = on ? "flex" : "none"; applyOffset();
  if (on) {
    cmp = { mode: "side", opacity: Number($("#cmp-fade").value) / 100, point: null, moving: false, rect: null };
    $("[name=cmp][value=side]").checked = true;
    setPhotoPoint(null); setCompareMode("side");
    if (!picked) compareInspector();
  } else {
    $("#cmp-side").style.display = "none"; $("#cmp-over").style.display = "none";
    controls.enabled = true; cmp = null; applyOffset(); goHome();
    if (!picked) clearInspector();
    $("#hint").textContent = "Click a part to start. Drag to turn, pinch or scroll to zoom.";
  }
  updateForm();
}
function compareInspector() {
  $("#p-title").textContent = "Your photo";
  $("#p-where").textContent = "Say what looks different from the photo. You can click a spot on the photo or a part of the model to point at it.";
  $("#p-sizes").innerHTML = ""; $("#p-helper").style.display = "none"; $("#fb").style.display = "";
}
function clearInspector() {
  $("#p-title").textContent = "Nothing selected"; $("#p-where").textContent = "Click a part in the view or the sidebar.";
  $("#p-sizes").innerHTML = ""; $("#p-helper").style.display = "none"; $("#fb").style.display = "none";
}
function setPhotoPoint(p) {
  if (cmp) cmp.point = p;
  const pin = $("#cmp-pin");
  pin.style.display = p ? "block" : "none";
  if (p) { pin.style.left = p[0] * 100 + "%"; pin.style.top = p[1] * 100 + "%"; }
  $("#cmp-label").textContent = p ? `You pointed at this spot: ${Math.round(p[0] * 100)}% across, ${Math.round(p[1] * 100)}% down.`
    : M?.image ? `Your photo, taken from ${VIEW_NAME[M.image.view] || "an angle"}.` : "Your photo";
}
$("#cmp-frame").addEventListener("click", (e) => {
  const r = $("#cmp-side-img").getBoundingClientRect();
  const u = (e.clientX - r.left) / r.width, v = (e.clientY - r.top) / r.height;
  if (u < 0 || u > 1 || v < 0 || v > 1) return;
  setPhotoPoint([Math.round(u * 1000) / 1000, Math.round(v * 1000) / 1000]);
  if (!picked) compareInspector();
  $("#hint").textContent = "Now say what's different there, and add it to the queue.";
});
document.querySelectorAll("[name=cmp]").forEach((r) => r.addEventListener("change", () => setCompareMode(r.value)));
$("#cmp-fade").addEventListener("input", (e) => { if (!cmp) return; cmp.opacity = Number(e.target.value) / 100; $("#cmp-over").style.opacity = cmp.opacity; });
$("#cmp-fit").addEventListener("click", () => { setMoving(false); lineUp(); });
$("#cmp-view").addEventListener("click", photoView);
$("#cmp-move").addEventListener("click", () => setMoving(!cmp.moving));
let drag = null;
$("#cmp-over").addEventListener("pointerdown", (e) => { if (!cmp?.moving) return; drag = [e.clientX, e.clientY, cmp.rect.x, cmp.rect.y]; e.target.setPointerCapture(e.pointerId); });
$("#cmp-over").addEventListener("pointermove", (e) => { if (!drag) return; cmp.placedByHand = true; cmp.rect.x = drag[2] + e.clientX - drag[0]; cmp.rect.y = drag[3] + e.clientY - drag[1]; placeOver(); });
$("#cmp-over").addEventListener("pointerup", () => { drag = null; });
$("#cmp-over").addEventListener("wheel", (e) => {
  if (!cmp?.moving) return; e.preventDefault();
  const r = stage.getBoundingClientRect(), px = e.clientX - r.left, py = e.clientY - r.top, f = Math.exp(-e.deltaY * 0.0015), c = cmp.rect;
  cmp.placedByHand = true; cmp.rect = { x: px - (px - c.x) * f, y: py - (py - c.y) * f, w: c.w * f, h: c.h * f }; placeOver();
}, { passive: false });
window.addEventListener("keydown", (e) => { if (e.key === "Escape" && cmp?.moving) setMoving(false); });

// ---------- cut through the model (section plane) ----------
// A clipping plane hides one side of the model so a person can see inside. The cut faces are
// filled in with the stencil method, one part at a time: where the plane would show, the part's
// back faces add one and its front faces take one away, so the count is non-zero exactly where
// the plane passes through the solid, and a plane in the part's colour is drawn only there.
// Positions are in the model's terms (mm, Z up); the plane itself lives in the GLB frame.
//   Across:        height above the floor (model z); hides what's above.
//   Front to back: from the model's left side (model x); hides the right, nearest the camera.
//   Side to side:  from the model's front (model -y); hides the front.
const CUT_AXIS = {
  z: { normal: [0, -1, 0], words: (v) => `Cut at ${v} mm up` },
  x: { normal: [-1, 0, 0], words: (v) => `Cut ${v} mm from the left` },
  y: { normal: [0, 0, -1], words: (v) => `Cut ${v} mm from the front` },
};
const HINT = "Click a part to start. Drag to turn, pinch or scroll to zoom.";
const cutGroup = new THREE.Group(); scene.add(cutGroup);
let modelBox = null, modelSpan = 0, lit = [];
function cutRange(axis) {
  const b = modelBox;
  return axis === "z" ? [b.min.y * 1000, b.max.y * 1000] : axis === "x" ? [0, (b.max.x - b.min.x) * 1000] : [0, (b.max.z - b.min.z) * 1000];
}
function cutPoint(axis, mm) {
  const p = modelBox.getCenter(new THREE.Vector3());
  if (axis === "z") p.y = mm / 1000; else if (axis === "x") p.x = modelBox.min.x + mm / 1000; else p.z = modelBox.max.z - mm / 1000;
  return p;
}
function placeCut() {
  const n = new THREE.Vector3(...CUT_AXIS[cut.axis].normal); if (cut.flip) n.negate();
  const p = cutPoint(cut.axis, cut.mm);
  cut.plane.setFromNormalAndCoplanarPoint(n, p);
  const q = new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 0, 1), n.clone().negate());
  for (const c of Object.values(cut.caps)) { c.position.copy(p); c.quaternion.copy(q); }
  $("#cut-label").textContent = CUT_AXIS[cut.axis].words(Math.round(cut.mm));
}
function buildCaps() {
  const size = modelSpan * 4;
  let order = 1;
  const counter = (side, op) => new THREE.MeshBasicMaterial({ colorWrite: false, depthWrite: false, depthTest: false, side, clippingPlanes: [cut.plane],
    stencilWrite: true, stencilFunc: THREE.AlwaysStencilFunc, stencilFail: op, stencilZFail: op, stencilZPass: op });
  for (const [name, m] of Object.entries(meshes)) {
    m.updateMatrixWorld();
    for (const [side, op] of [[THREE.BackSide, THREE.IncrementWrapStencilOp], [THREE.FrontSide, THREE.DecrementWrapStencilOp]]) {
      const s = new THREE.Mesh(m.geometry, counter(side, op));
      s.matrixAutoUpdate = false; s.matrix.copy(m.matrixWorld); s.matrixWorldNeedsUpdate = true;
      s.renderOrder = order++; s.raycast = () => {}; cutGroup.add(s);
    }
    const cap = new THREE.Mesh(new THREE.PlaneGeometry(size, size), new THREE.MeshStandardMaterial({
      color: m.material.color.clone().multiplyScalar(0.8), roughness: 0.85, metalness: 0, side: THREE.DoubleSide,
      stencilWrite: true, stencilRef: 0, stencilFunc: THREE.NotEqualStencilFunc,
      stencilFail: THREE.ReplaceStencilOp, stencilZFail: THREE.ReplaceStencilOp, stencilZPass: THREE.ReplaceStencilOp }));
    cap.renderOrder = order++; cap.raycast = () => {}; cap.userData.capOf = name;
    cutGroup.add(cap); cut.caps[name] = cap;
  }
}
function setCutAxis(axis) {
  cut.axis = axis;
  const [lo, hi] = cutRange(axis), s = $("#cut-at");
  s.min = Math.ceil(lo + 1); s.max = Math.floor(hi - 1); s.value = Math.round((lo + hi) / 2);
  cut.mm = Number(s.value); placeCut();
}
function setCut(on) {
  $("#cut-btn").classList.toggle("on", on); $("#cut-bar").style.display = on ? "flex" : "none"; applyOffset();
  const mats = [...Object.values(meshes), ...ghosts].map((o) => o.material);
  if (on) {
    cut = { axis: "z", mm: 0, flip: false, plane: new THREE.Plane(), caps: {} };
    $("#cu1").checked = true; $("#cut-flip").classList.remove("on");
    for (const m of mats) { m.clippingPlanes = [cut.plane]; m.clipShadows = true; m.needsUpdate = true; }
    buildCaps(); setCutAxis("z"); highlight(lit);
    $("#hint").textContent = "Slide to move the cut. Click a cut face to point at it.";
  } else {
    for (const m of mats) { m.clippingPlanes = null; m.needsUpdate = true; }
    for (const o of cutGroup.children) { o.material.dispose(); if (o.userData.capOf) o.geometry.dispose(); }
    cutGroup.clear(); cut = null;
    $("#hint").textContent = tool === "measure" ? "Click two points to measure between them." : HINT;
  }
}
document.querySelectorAll("[name=cut]").forEach((r) => r.addEventListener("change", () => cut && setCutAxis(r.value)));
$("#cut-at").addEventListener("input", (e) => { if (!cut) return; cut.mm = Number(e.target.value); placeCut(); });
$("#cut-flip").addEventListener("click", () => { if (!cut) return; cut.flip = !cut.flip; $("#cut-flip").classList.toggle("on", cut.flip); placeCut(); });
// Raycaster ignores clipping: look at both sides of every face, skip hits on the hidden side,
// and when the first hit left is a face seen from inside, the ray met the part's cut face.
function castCut() {
  const list = Object.values(meshes);
  for (const m of list) { m.userData.side ??= m.material.side; m.material.side = THREE.DoubleSide; }
  let hits;
  try { hits = ray.intersectObjects(list, false); } finally { for (const m of list) m.material.side = m.userData.side; }
  const h = hits.find((x) => cut.plane.distanceToPoint(x.point) >= -1e-6);
  if (!h) return undefined;
  const n = h.face.normal.clone().transformDirection(h.object.matrixWorld);
  if (n.dot(ray.ray.direction) <= 0) return h;
  const p = ray.ray.intersectPlane(cut.plane, new THREE.Vector3());
  return p ? { ...h, point: p, distance: ray.ray.origin.distanceTo(p), capNormal: cut.plane.normal.clone().negate() } : undefined;
}

// ---------- something familiar beside the model, for size ----------
// Simple shapes in real sizes (mm, built Y up resting on the floor), in a see-through grey that
// is drawn once per pixel (a depth-only pass first) so overlapping pieces don't darken. They are
// never parts: not picked, not measured, not in the screen box, not clipped by Cut.
const REFS = {
  coin: { words: "A coin, 2.4 cm across", upTo: 40 },
  phone: { words: "A phone, 15 cm", upTo: 130 },
  hand: { words: "A hand, 19 cm", upTo: 450 },
  paper: { words: "A4 paper, 21 × 30 cm" },
  person: { words: "A person, 1.75 m tall" },
};
function defaultRef() {
  const mm = modelSpan * 1000;
  return Object.keys(REFS).find((k) => REFS[k].upTo && mm < REFS[k].upTo) || "person";
}
const turn = (g, x = 0, y = 0, z = 0) => g.applyMatrix4(new THREE.Matrix4().makeRotationFromEuler(new THREE.Euler(x, y, z, "YXZ")));
const at = (g, x, y, z) => g.translate(x, y, z);
const capsule = (r, len, segs = 16) => new THREE.CapsuleGeometry(r, Math.max(0.01, len - 2 * r), 6, segs);
function refPieces(kind) {
  if (kind === "coin") return { body: [at(new THREE.CylinderGeometry(12, 12, 2, 64), 0, 1, 0)] };
  if (kind === "phone") return { body: [at(new RoundedBoxGeometry(72, 8, 150, 4, 3.5), 0, 4, 0)],
    detail: [at(turn(new THREE.PlaneGeometry(65, 140), -Math.PI / 2), 0, 8.05, 0)] };
  if (kind === "paper") return { body: [at(new THREE.BoxGeometry(210, 0.6, 297), 0, 0.3, 0)] };
  if (kind === "hand") {          // lying flat, palm down, fingers pointing back; 190 mm wrist to fingertip
    const finger = (x, len, r, fan) => at(turn(capsule(r, len), Math.PI / 2, fan), x - Math.sin(fan) * len / 2, r, -44 - Math.cos(fan) * len / 2);
    return { body: [at(new RoundedBoxGeometry(84, 24, 108, 4, 10), 0, 12, 0),
      finger(-29, 78, 8.5, 0.05), finger(-9.5, 90, 9, 0.015), finger(10, 82, 8.5, -0.02), finger(29, 64, 7.5, -0.07),
      at(turn(capsule(11, 64), Math.PI / 2, THREE.MathUtils.degToRad(35)), -54, 11, -4)] };
  }
  // a person 1.75 m tall, standing
  const arm = (s) => at(turn(capsule(46, 700), 0, 0, s * 0.08), s * 236, 1124, 0);
  return { body: [at(capsule(62, 900), -92, 450, 0), at(capsule(62, 900), 92, 450, 0),
    at(new RoundedBoxGeometry(360, 600, 210, 4, 70), 0, 1160, 0), at(new THREE.CylinderGeometry(48, 48, 100, 24), 0, 1490, 0),
    at(new THREE.SphereGeometry(108, 32, 20), 0, 1642, 0), arm(-1), arm(1)] };
}
function refObject(kind) {
  const pieces = refPieces(kind), obj = new THREE.Group();
  const merge = (list) => mergeGeometries(list.map((g) => (g.index ? g.toNonIndexed() : g)));
  const color = kind === "paper" ? 0xf7f7f4 : 0xaab2bc, opacity = kind === "paper" ? 0.88 : 0.5;
  const body = merge(pieces.body);
  const depth = new THREE.Mesh(body, new THREE.MeshBasicMaterial({ colorWrite: false }));
  depth.renderOrder = 1e6; depth.castShadow = true;
  const skin = new THREE.Mesh(body, new THREE.MeshStandardMaterial({ color, roughness: 0.5, metalness: 0, transparent: true, opacity,
    depthWrite: false, depthFunc: THREE.LessEqualDepth }));
  skin.renderOrder = 1e6 + 1; obj.add(depth, skin);
  if (pieces.detail) {
    const d = new THREE.Mesh(merge(pieces.detail), new THREE.MeshStandardMaterial({ color: 0x3a3f46, roughness: 0.3, transparent: true, opacity: 0.55, depthWrite: false }));
    d.renderOrder = 1e6 + 2; obj.add(d);
  }
  if (kind === "paper" || kind === "coin") {      // flat things need an edge to read against the floor
    const e = new THREE.LineSegments(new THREE.EdgesGeometry(body, 40), new THREE.LineBasicMaterial({ color: 0x8e959e, transparent: true, opacity: 0.9 }));
    e.renderOrder = 1e6 + 3; obj.add(e);
  }
  obj.scale.setScalar(0.001);
  obj.traverse((o) => { o.raycast = () => {}; });
  return obj;
}
function setRef(kind, reframe = true) {
  if (ref) {
    scene.remove(ref.obj); disposeAll(ref.obj);
    ref.label.remove(); const i = tracked.findIndex((t) => t.tag === "ref"); if (i >= 0) tracked.splice(i, 1);
  }
  ref = null;
  $("#ref-btn").classList.toggle("on", !!kind); $("#ref-bar").style.display = kind ? "flex" : "none"; applyOffset();
  let fitBox = modelBox;
  if (kind) {
    const obj = refObject(kind); obj.updateMatrixWorld(true);
    const b = new THREE.Box3().setFromObject(obj), c = modelBox.getCenter(new THREE.Vector3());
    const gap = Math.max(0.02, 0.15 * Math.max(modelBox.max.x - modelBox.min.x, modelBox.max.z - modelBox.min.z));
    obj.position.set(modelBox.max.x + gap - b.min.x, -b.min.y, c.z - (b.min.z + b.max.z) / 2);
    scene.add(obj); obj.updateMatrixWorld(true);
    const box = new THREE.Box3().setFromObject(obj);
    const label = document.createElement("div"); label.className = "overlay reflabel"; label.textContent = REFS[kind].words;
    addOverlay(label, new THREE.Vector3((box.min.x + box.max.x) / 2, box.max.y, (box.min.z + box.max.z) / 2), "ref");
    fitBox = modelBox.clone().union(box);
    const fs = fitBox.getSize(new THREE.Vector3());
    ref = { kind, obj, box, label, fit: { target: fitBox.getCenter(new THREE.Vector3()), radius: fs.length() / 2 } };
    $(`[name=ref][value=${kind}]`).checked = true;
  }
  // floor and shadows reach the reference too
  const cover = Math.max(...[fitBox.min.x, fitBox.max.x, fitBox.min.z, fitBox.max.z].map(Math.abs));
  buildGrid(modelSpan, cover); fitShadow(fitBox);
  if (!cmp && reframe) frame(camera.position.clone().sub(controls.target).normalize(), camera.aspect, ref ? ref.fit : home);
}
function fitShadow(box) {
  const c = box.getCenter(new THREE.Vector3()), s = box.getSize(new THREE.Vector3()), span = Math.max(s.x, s.y, s.z);
  sun.position.set(c.x + span * 1.2, span * 3, c.z + span * 1.8); sun.target.position.copy(c);
  Object.assign(sun.shadow.camera, { left: -span, right: span, top: span, bottom: -span, near: 0.01, far: span * 8 }); sun.shadow.camera.updateProjectionMatrix();
}
document.querySelectorAll("[name=ref]").forEach((r) => r.addEventListener("change", () => setRef(r.value)));
const mmBox = (b) => { const a = toMM(b.min), c = toMM(b.max);
  return { min: a.map((v, i) => Math.min(v, c[i])), max: a.map((v, i) => Math.max(v, c[i])) }; };

// ---------- picking ----------
const ray = new THREE.Raycaster(), mouse = new THREE.Vector2();
function cast(e) { const r = renderer.domElement.getBoundingClientRect();
  mouse.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1); ray.setFromCamera(mouse, camera);
  if (!cut) return ray.intersectObjects(Object.values(meshes), false)[0];
  return castCut(); }
const tip = $("#tip");
renderer.domElement.addEventListener("pointermove", (e) => { if (!M) return; const h = cast(e), r = stage.getBoundingClientRect();
  stage.style.cursor = h ? "pointer" : "default";
  if (h) { tip.style.display = "block"; tip.textContent = partName(h.object.userData.part); tip.style.left = (e.clientX - r.left + 14) + "px"; tip.style.top = (e.clientY - r.top + 12) + "px"; }
  else tip.style.display = "none"; });
let down = null;
renderer.domElement.addEventListener("pointerdown", (e) => { down = [e.clientX, e.clientY]; });
renderer.domElement.addEventListener("pointerup", (e) => {
  if (!M || !down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 4) return;
  const h = cast(e); if (!h) return;
  if (tool === "measure") return measure(h.point);
  const n = h.capNormal || h.face.normal.clone().transformDirection(h.object.matrixWorld);
  const spot = { point: h.point.clone(), face: faceOf(n), point_mm: toMM(h.point), normal: toDir(n), ...(h.capNormal ? { cutFace: true } : {}) };
  if (e.shiftKey) alsoPick([h.object.userData.part], spot); else pick(h.object.userData.part, spot);
});
let lastMeasure = null;
function measure(p) {
  if (!measureA) {
    mObjs.forEach((o) => (o.isObject3D ? scene.remove(o) : o.remove())); mObjs = [];
    for (let i = tracked.length - 1; i >= 0; i--) if (tracked[i].tag === "m") tracked.splice(i, 1);
    measureA = p.clone(); $("#hint").textContent = "Now click the second point."; return; }
  const line = new THREE.Line(new THREE.BufferGeometry().setFromPoints([measureA, p]), new THREE.LineBasicMaterial({ color: 0x0071e3, depthTest: false }));
  line.renderOrder = 20; scene.add(line); mObjs.push(line);
  const d = Math.round(measureA.distanceTo(p) * 10000) / 10;
  const lab = document.createElement("div"); lab.className = "overlay mlabel"; lab.textContent = `${d} mm`;
  addOverlay(lab, measureA.clone().add(p).multiplyScalar(0.5), "m"); mObjs.push(lab);
  lastMeasure = { a_mm: toMM(measureA), b_mm: toMM(p), distance_mm: d };
  window.atelierLastMeasure = lastMeasure;            // read by the browser test
  $("#hint").textContent = `${d} mm. Click two more points to measure again.`; measureA = null;
}

// ---------- records ----------
function camRec() { return { position_mm: toMM(camera.position).map(Math.round), target_mm: toMM(controls.target).map(Math.round), fov: camera.fov }; }
function record(kind, extra) {
  return { schema: "atelier.feedback/1", model: M.name, build: M.build, round: M.round, version: M.version, kind,
    part: picked, group: pickedGroup, face: hit ? hit.face : null, point_mm: hit ? hit.point_mm : null, normal: hit ? hit.normal : null,
    ...(isMany() && !("part" in extra) ? { parts: pickedNames() } : {}),
    camera: camRec(), text: "", edit: null, measure: null, screenshot: null, created: new Date().toISOString(),
    ...(hit?.cutFace && cut ? { cut: { axis: { z: "across", x: "front_to_back", y: "side_to_side" }[cut.axis], at_mm: Math.round(cut.mm) } } : {}), ...extra };
}
function say(who, html, by) {
  $("#empty")?.remove();
  const t = $("#thread"), last = $("#queue");      // the queue stays at the end
  if (who === "studio") {                 // Studio's own notices, never shown as the assistant's
    const n = document.createElement("div"); n.className = "notice"; n.innerHTML = html; last.before(n); t.scrollTop = t.scrollHeight; return n;
  }
  const w = document.createElement("div"); w.className = "who " + (who === "you" ? "you" : ""); w.textContent = who === "you" ? "You" : by || ai("{Ai}");
  const m = document.createElement("div"); m.className = "msg " + (who === "you" ? "you" : "them"); m.innerHTML = html;
  last.before(w, m); t.scrollTop = t.scrollHeight; return m;
}
// The conversation lives on the Studio server (studio/server/studio.py) as numbered events:
// the person's records, the assistant's replies (some with answer buttons), answers and rebuilds.
// The thread is drawn from those events, so it survives the reload after a rebuild.
// Without the server, records wait in this browser's storage and are sent once it's back.
const OUTBOX = () => `atelier.outbox.${M.name}`;
const outbox = () => JSON.parse(localStorage.getItem(OUTBOX()) || "[]");
let queue = null;                        // what waits for Send (queue.js)
function setOutbox(list) { localStorage.setItem(OUTBOX(), JSON.stringify(list)); showConnection(); }
let server = false, assistant = "away", delivered = 0, stamp = null, lastSeq = 0, lastPerson = 0, lastReply = 0;
const localShown = new Set(), replyEls = {};
let guide = null;                        // the first-run guide (guide.js)
let ended = false, endApi = null;        // the person pressed End session (end.js)
function showConnection() {
  const n = outbox().length, here = server && assistant !== "away";
  $("#conn").classList.toggle("on", here);
  $("#conn-text").textContent = !server ? "Not connected" : ai(here ? "Connected to {ai}" : "{Ai} is away");
  $("#conn").title = !server ? "Studio isn't running. Comments are kept here until it is."
    : ai(here ? "{Ai} reads what you send." : "Comments are saved. {Ai} will reply when it's back.");
  $("#outbox-note").textContent = here ? ai("{Ai} gets your comments when you press Send.")
    : server ? ai("{Ai} is away. What you send is saved, and answered when it's back.")
    : n ? `${n} comment${n > 1 ? "s" : ""} kept on this computer. ${n > 1 ? "They're" : "It's"} sent when Studio is connected.`
    : "Comments are kept on this computer until Studio is connected.";
  guide?.connection();
}
class Refused extends Error {}
async function postJSON(url, body) {
  const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const data = await r.json().catch(() => ({}));
  if (r.status >= 400 && r.status < 500 && r.status !== 404) throw Object.assign(new Refused(data.error || String(r.status), { cause: data }), { status: r.status });
  if (!r.ok) throw Object.assign(new Error(String(r.status)), { status: r.status });
  return data;
}
// Send what waited in this browser, all together. One tab at a time (they share the storage), and it
// leaves the outbox once it's delivered, so nothing is sent twice or dropped by another tab.
// Returns how many the server refused.
async function flush() {
  const run = async () => {
    const recs = outbox();
    if (!recs.length) return 0;
    let results;
    try { results = await deliver(postJSON, recs); } catch { return 0; }       // not connected after all: try again later
    const bad = recs.filter((_, i) => !results[i].ok);
    if (bad.length) {
      queue.back(bad);                       // before they leave the outbox, so they're always somewhere
      say("studio", `${bad.length === 1 ? "A comment" : `${bad.length} comments`} couldn't be sent, because the model changed while Studio was away. ${bad.length === 1 ? "It's" : "They're"} back in your queue.`)
        .title = bad.flatMap((rec) => results[recs.indexOf(rec)].errors || []).join("\n");
    }
    const done = new Set(recs.map((r) => r.created));
    setOutbox(outbox().filter((r) => !done.has(r.created)));
    return bad.length;
  };
  return navigator.locks ? navigator.locks.request(OUTBOX(), run) : run();
}
window.atelierQueue = () => queue.list();
window.atelierOutbox = () => outbox();           // read by the browser test and for developers

// ---------- thread ----------
const pinAt = (mm) => new THREE.Vector3(mm[0] / 1000, mm[2] / 1000, -mm[1] / 1000);
function putPin(n, point, extra = "") {
  const pin = document.createElement("div"); pin.className = "overlay pin" + extra; pin.textContent = n; addOverlay(pin, point, "pin");
  return pin;
}
const pointOf = (rec) => (rec.build === M.build && rec.point_mm ? pinAt(rec.point_mm) : null);
const several = (names) => (names.length > 4 ? `${names.slice(0, 3).map(partName).join(", ")} and ${names.length - 3} more` : names.map(partName).join(", "));
const where = (rec) => (rec.parts?.length ? several(rec.parts) : rec.group ? (M.groups[rec.group]?.title || partName(rec.group)) : rec.part ? partName(rec.part) : rec.kind === "compare" ? "Photo" : M.title);
function summary(rec) {
  const [, key] = String(rec.edit?.param || "").split(".");
  if (rec.kind === "change") return `${sizeName(key)} ${rec.edit.from} → ${rec.edit.to} mm`;
  if (rec.kind === "keep") return `${sizeName(key)} ${rec.edit.from} mm is right`;
  if (rec.kind === "measure") return `Measured ${rec.measure.distance_mm} mm`;
  if (rec.kind === "compare") return rec.photo_point ? "Compared with the photo, at the spot you pointed to" : "Compared with the photo";
  return "";
}
function showMine(rec) {
  const n = ++pins, point = pointOf(rec);
  if (point) putPin(n, point);
  const s = summary(rec);
  say("you", `<b>${n} · ${esc(where(rec))}</b>${s ? "<br>" + s : ""}${rec.text ? "<br>" + esc(rec.text) : ""}`);
}
const paragraphs = (t) => esc(t).replace(/\n/g, "<br>");
function showReply(e) {
  const m = say("them", paragraphs(e.text), e.by || (e.who === "claude" ? "Claude" : "Your assistant"));      // "claude": sessions from before other assistants
  if (!e.options?.length) return;
  const row = document.createElement("div"); row.className = "actions";
  e.options.forEach((label, i) => {
    const b = document.createElement("button"); b.type = "button"; b.className = "pill" + (i === 0 ? " main" : ""); b.textContent = label;
    b.addEventListener("click", () => answer(e.id, label, row));
    row.append(b);
  });
  m.append(row); replyEls[e.id] = m;
}
function markAnswer(id, choice) {
  const m = replyEls[id]; if (!m || m.querySelector(".chose")) return;
  m.querySelector(".actions")?.remove();
  const c = document.createElement("div"); c.className = "chose"; c.textContent = `You chose “${choice}”`; m.append(c);
}
async function answer(id, choice, row) {
  row.querySelectorAll("button").forEach((b) => (b.disabled = true));
  try { await postJSON("api/answer", { to: id, choice }); markAnswer(id, choice); refresh(); }
  catch (e) {
    if (e instanceof Refused && e.message === "Already answered.") return refresh();
    row.querySelectorAll("button").forEach((b) => (b.disabled = false));
    say("studio", "Couldn't send your answer. Is Studio still running?");
  }
}
function render(e) {
  if (e.seq <= lastSeq) return;
  lastSeq = e.seq;
  if (e.type === "end" || e.type === "started") { ended = e.type === "end"; return; }   // an end before the last start is history
  if (e.who === "person") lastPerson = e.seq; else lastReply = e.seq;
  if (e.type === "feedback") {
    if (!localShown.has(e.record?.created)) showMine(e.record || {});
    queue.arrived(e.record);
    if ((e.warnings || []).some((w) => w.startsWith("stale"))) say("studio", esc(ai("This comment was made on an older version. {Ai} will check it still applies.")));
  } else if (e.type === "reply") showReply(e);
  else if (e.type === "answer") markAnswer(e.to, e.choice);
  else if (e.type === "rebuilt") say("studio", e.check?.pass ? `Updated to the new version. Checked: all parts touch, nothing floats.`
    : `Updated, but the check found ${e.check?.problems?.length || "some"} problem${e.check?.problems?.length === 1 ? "" : "s"}. ${esc(ai("{Ai}"))} will look at ${e.check?.problems?.length === 1 ? "it" : "them"}.`);
}
function showTyping() {
  const on = server && assistant !== "away" && lastPerson > lastReply && delivered >= lastPerson;
  let t = $("#typing");
  if (on && !t) { t = say("them", '<span class="spinner"></span>Reading this…'); t.id = "typing"; t.previousElementSibling.id = "typing-who"; }
  if (!on && t) { t.remove(); $("#typing-who")?.remove(); }
  if (on && t && t.nextElementSibling !== $("#queue")) $("#queue").before($("#typing-who"), t);
}
function apply(data) {
  const wasServer = server;
  server = true; assistant = data.state ?? "away"; setAssistant(data.assistant); delivered = data.delivered || 0;
  const again = `atelier.reloadedFor.${M.name}`;
  if (data.build && data.build !== M.build && sessionStorage.getItem(again) !== data.build) {
    queue.save();
    // the bundle was rebuilt before this page asked for the first time: load the new one
    sessionStorage.setItem(again, data.build); sessionStorage.setItem(`atelier.showBefore.${M.name}`, "1"); location.reload(); return false;
  }
  if (stamp === null) stamp = data.stamp;
  else if (data.stamp && data.stamp !== stamp) {           // rebuilt: load the new version, showing what changed
    queue.save();                                          // what's being edited isn't lost
    sessionStorage.setItem(`atelier.showBefore.${M.name}`, "1"); location.reload(); return false;
  }
  $("#typing")?.remove(); $("#typing-who")?.remove();
  const sentBefore = pins;
  for (const e of data.events) render(e);
  if (pins !== sentBefore) queue.draw();                   // the queue's numbers follow on
  showTyping(); showConnection(); endApi?.show();
  if (ended) { endApi?.done(); return false; }             // ended here or in another tab: Studio is closing
  if (!wasServer) flush();
  return true;
}
async function refresh() {
  try { const r = await fetch(`api/session?since=${lastSeq}`); if (r.ok) apply(await r.json()); } catch { /* the poll loop reports it */ }
}
async function pollLoop() {
  while (!ended) {
    try {
      const r = await fetch(`api/session?since=${lastSeq}&wait=1&stamp=${encodeURIComponent(stamp ?? "")}`);
      if (!r.ok) throw new Error(String(r.status));
      if (!apply(await r.json())) return;
    } catch {
      if ($("#ended")) return;
      if (server) { server = false; showConnection(); }
      await new Promise((res) => setTimeout(res, 3000));
    }
  }
}

// Into the queue; false when it can't be, because an earlier version is on screen.
function enqueue(rec) {
  if (viewing !== null) { say("studio", `You're looking at version ${viewing}. Go back to Version ${M.version} (now) to comment on the model.`); return false; }
  let view; try { view = picture(); } catch { /* sent without one */ }
  queue.add(rec, view);
  if (rec.kind !== "keep") guide?.queued();
}
let queuePins = [];
function startQueue() {
  queue = initQueue({ M, $, esc, postJSON, summary, where, say: (t) => say("studio", t), connected: () => server,
    lost: () => { server = false; showConnection(); },
    later: (recs) => {                     // Studio isn't there: shown as sent, and delivered by flush()
      for (const rec of recs) { localShown.add(rec.created); showMine(rec); }
      setOutbox([...outbox(), ...recs]); guide?.sent();
      say("studio", `Saved on this computer. ${recs.length === 1 ? "It's" : "They're"} sent as soon as Studio is connected.`);
    },
    sent: async (n) => { await refresh(); if (n) guide?.sent(); },
    clearPins: () => { for (const el of queuePins) { el.remove(); const i = tracked.findIndex((t) => t.el === el); if (i >= 0) tracked.splice(i, 1); } queuePins = []; },
    pin: (rec, i) => { const n = pins + i + 1; if (pointOf(rec)) queuePins.push(putPin(n, pointOf(rec), " queued")); return n; },
    changed: () => { if (picked && !isMany()) drawSizes(picked); } });
  queue.draw();
}

function agree(key) {
  if (!picked) return;
  const cur = sizes(picked).find(([k]) => k === key);
  const rec = record("keep", { edit: { param: `${picked}.${key}`, from: cur[1], to: cur[1] } });
  enqueue(rec);
}
$("#fb").addEventListener("submit", (e) => {
  e.preventDefault(); if (!picked && !cmp) return;
  const f = new FormData($("#fb")), kind = f.get("kind"), key = f.get("param"), text = (f.get("text") || "").trim(), to = Number(f.get("to"));
  const warn = (s) => { $("#note").textContent = s; $("#note").style.display = "block"; };
  if (kind === "comment" && !text) return warn("Add a note first.");
  if (kind === "change" && !(to > 0)) return warn("Type the new size first.");
  const cur = sizes(picked).find(([k]) => k === key);
  const looking = cmp ? { compare: { mode: cmp.mode, ...(cmp.mode === "over" ? { opacity: cmp.opacity } : {}) }, photo_point: cmp.point } : {};
  const rec = kind === "change" ? record("change", { text, edit: { param: `${picked}.${key}`, from: cur[1], to }, ...looking })
    : record(cmp ? "compare" : "comment", { text, ...looking });
  if (enqueue(rec) === false) return;            // held back: keep what they typed for when they're back to now
  $("#fb").reset(); if (cmp) setPhotoPoint(null); updateForm();
});
// Enter does what the button under the box does; Shift+Enter starts a new line.
for (const [box, go] of [["#fb textarea", () => $("#fb").requestSubmit()], ["#live-note", () => $("#live-send").click()]])
  document.addEventListener("keydown", (e) => { if (e.target.matches?.(box) && isEnter(e)) { e.preventDefault(); if (!e.repeat) go(); } });
// Something half typed isn't lost when a new version (or a refresh) reloads the page.
const DRAFT = () => `atelier.draft.${M.name}`;
addEventListener("pagehide", () => {
  if (!M) return;
  queue?.save();                           // a queued comment being edited
  const f = new FormData($("#fb")), text = f.get("text") || "", to = f.get("to") || "";
  if (!picked || ended || !(text.trim() || to)) return sessionStorage.removeItem(DRAFT());
  sessionStorage.setItem(DRAFT(), JSON.stringify({ part: picked, group: pickedGroup, more: more.map((x) => x.name), kind: f.get("kind"), param: f.get("param"), to, text }));
});
function restoreDraft() {
  let d = null;
  try { d = JSON.parse(sessionStorage.getItem(DRAFT())); } catch { /* nothing kept */ }
  sessionStorage.removeItem(DRAFT());
  if (!d || !meshes[d.part]) return;
  const unfolded = [...open];
  if (d.group && M.groups[d.group]) pickGroup(d.group);
  else pickMany([d.part, ...(d.more || []).filter((n) => meshes[n])].map((name) => ({ name, hit: null })));
  open.clear(); unfolded.forEach((g) => open.add(g)); buildParts();      // picking unfolds its group: leave the list as they had it
  $(d.kind === "change" ? "#k2" : "#k1").checked = true;
  if ([...$("[name=param]").options].some((o) => o.value === d.param)) $("[name=param]").value = d.param;
  $("[name=to]").value = d.to; $("textarea[name=text]").value = d.text; updateForm();
}

// ---------- appearance ----------
function setTheme(t) { document.documentElement.dataset.theme = t;
  const label = t === "dark" ? "Switch to light mode" : "Switch to dark mode"; $("#theme-btn").title = label; $("#theme-btn").setAttribute("aria-label", label); }
setTheme(matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
$("#theme-btn").addEventListener("click", () => setTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark"));

// ---------- load ----------
const loader = new GLTFLoader();
const loadGLB = (url) => fetch(url).then((r) => { if (!r.ok) throw new Error(`${url}: ${r.status}`); return r.arrayBuffer(); })
  .then((buf) => new Promise((res, rej) => loader.parse(buf, "", res, rej)));

// The real model, or a draft from "Try sizes" shown in its place. Parts stay named either way.
let realRoot = null, shownRoot = null;
function adoptMeshes(root) {
  for (const k of Object.keys(meshes)) delete meshes[k];
  root.traverse((o) => { if (!o.isMesh) return;
    if (!o.userData.adopted) { o.material = o.material.clone(); o.material.roughness = 0.62; o.castShadow = true; o.userData.adopted = true; }
    o.userData.part = o.name || o.parent.name; meshes[o.userData.part] = o; });
}
function dispose(root) { root.traverse((o) => { if (o.isMesh) { o.geometry.dispose(); o.material.dispose(); } }); }
function showDraft(root) {
  if (viewing !== null) { viewing = null; buildVersions(); }   // a try (or now) replaces an old version
  const next = root || realRoot;
  if (next === shownRoot) return;
  const wasCut = cut && { axis: cut.axis, mm: cut.mm, flip: cut.flip };   // the cut follows the swap
  if (wasCut) setCut(false);
  scene.remove(shownRoot); if (shownRoot !== realRoot) dispose(shownRoot);
  scene.add(next); shownRoot = next; adoptMeshes(next); buildParts();
  // Cut and Size measure what's shown (the framing stays on the real model, so the view doesn't jump)
  next.updateMatrixWorld(true);
  modelBox = new THREE.Box3().setFromObject(next);
  const sz = modelBox.getSize(new THREE.Vector3()); modelSpan = Math.max(sz.x, sz.y, sz.z);
  if (ref) setRef(ref.kind, false); else { buildGrid(modelSpan); fitShadow(modelBox); }
  if (wasCut) {
    setCut(true); $(`[name=cut][value=${wasCut.axis}]`).checked = true; setCutAxis(wasCut.axis);
    const s = $("#cut-at"); wasCut.mm = Math.min(Number(s.max), Math.max(Number(s.min), wasCut.mm));
    cut.mm = wasCut.mm; cut.flip = wasCut.flip; $("#cut-at").value = wasCut.mm; $("#cut-flip").classList.toggle("on", wasCut.flip); placeCut();
  }
  if (picked) highlight(pickedNames());
  stage.classList.toggle("draft", !!root);
  if (root) $("#hint").dataset.ai = "You're trying sizes. Nothing is saved until {ai} makes the change."; else delete $("#hint").dataset.ai;
  $("#hint").textContent = root ? ai("You're trying sizes. Nothing is saved until {ai} makes the change.") : "Click a part to start. Drag to turn, pinch or scroll to zoom.";
}
window.atelierDraft = () => shownRoot !== realRoot;
window.atelierViewing = () => viewing;      // read by the browser test

// A picture of what the person sees, with the clicked point marked, sent with each comment.
function picture() {
  view.draw(true);
  const src = renderer.domElement, k = Math.min(1, 1600 / src.width);
  const c = document.createElement("canvas"); c.width = Math.round(src.width * k); c.height = Math.round(src.height * k);
  const g = c.getContext("2d"), css = getComputedStyle(stage), bg = g.createLinearGradient(0, 0, 0, c.height);
  bg.addColorStop(0, css.getPropertyValue("--stage-top").trim() || "#fff"); bg.addColorStop(1, css.getPropertyValue("--stage-bottom").trim() || "#eee");
  g.fillStyle = bg; g.fillRect(0, 0, c.width, c.height);
  g.drawImage(src, 0, 0, c.width, c.height);
  for (const { hit: h } of [{ hit }, ...more]) {
    if (!h) continue;
    const p = h.point.clone().project(camera), x = (p.x + 1) / 2 * c.width, y = (1 - p.y) / 2 * c.height, r = 9 * k * renderer.getPixelRatio();
    g.beginPath(); g.arc(x, y, r + 3 * k * renderer.getPixelRatio(), 0, 2 * Math.PI); g.fillStyle = "#fff"; g.fill();
    g.beginPath(); g.arc(x, y, r, 0, 2 * Math.PI); g.fillStyle = "#0071e3"; g.fill();
  }
  return c.toDataURL("image/jpeg", 0.85);
}

function boxKey(o) { const b = new THREE.Box3().setFromObject(o); return [...b.min.toArray(), ...b.max.toArray()].map((v) => Math.round(v * 1e5)).join(","); }
async function loadPrevious() {
  if (!M.previous) return;
  const g = await loadGLB(M.previous.glb);
  g.scene.updateMatrixWorld(true);
  const changed = [];
  g.scene.traverse((o) => { if (!o.isMesh) return; const name = o.name || o.parent.name;
    if (!meshes[name] || boxKey(o) !== boxKey(meshes[name])) changed.push(o); });
  for (const o of changed) {
    o.material = new THREE.MeshBasicMaterial({ color: 0x0071e3, transparent: true, opacity: 0.32, depthWrite: false, depthTest: false });
    o.renderOrder = 10; const c = o.clone(); o.matrixWorld.decompose(c.position, c.quaternion, c.scale);
    c.visible = false; scene.add(c); ghosts.push(c);
  }
  if (ghosts.length) { $("#ghost-btn").disabled = false; $("#ghost-btn").title = "Show the previous version in blue"; $("#key-text").textContent = "Blue: the previous version"; }
  else $("#ghost-btn").title = "Nothing changed shape since the previous version";
}

async function main() {
  M = await fetch("model.json").then((r) => r.json());
  setAssistant(null);                    // until the server says who it is
  M.groups ??= {}; M.locked ??= {}; M.sources ??= {}; M.uncertainty ??= {}; M.versions ??= []; M.version ??= 1;
  document.title = `${M.title} · Atelier Studio`;
  $("#model-title").textContent = M.title;
  $("#version-label").textContent = `Version ${M.version}`;
  const ok = M.check && M.check.pass;
  $("#check-label").className = ok ? "ok" : "status-bad";
  $("#check-label").textContent = ok ? "Checked: all parts touch, nothing floats" : `Check failed: ${(M.check?.problems || []).length} problem${(M.check?.problems || []).length === 1 ? "" : "s"}`;
  if (!ok) $("#check-label").title = (M.check?.problems || []).join("\n");
  startSide();
  buildVersions();
  if (M.image) {
    $("#cmp-side-img").src = M.image.file; $("#cmp-over").src = M.image.file; setPhotoPoint(null);
    $("#photo-btn").disabled = false; $("#photo-btn").title = "Compare the model with the photo it was made from";
  }
  const g = await loadGLB("model.glb");
  realRoot = shownRoot = g.scene; scene.add(g.scene); adoptMeshes(g.scene);
  const box = new THREE.Box3().setFromObject(g.scene), c = box.getCenter(new THREE.Vector3()), size = box.getSize(new THREE.Vector3());
  const span = Math.max(size.x, size.z, size.y);
  modelBox = box; modelSpan = span;
  home = { target: c.clone(), radius: size.length() / 2, dir: new THREE.Vector3(0.85, 0.55, 1.15).normalize() };
  fitShadow(box);
  buildGrid(span); goHome(); buildParts(); startQueue(); showConnection();
  await loadPrevious().catch(() => {});
  const live = initLive({ M, $, esc, partName, sizeName, icons: { chev: ICON_CHEV }, record, send: enqueue, showDraft,
    parseGLB: (bytes) => new Promise((res, rej) => loader.parse(bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength), "", res, rej)) });
  initExport({ M, $, esc, isTrying: () => shownRoot !== realRoot && viewing === null, viewingVersion: () => viewing });
  liveApi = live;
  endApi = initEnd({ M, $, esc, flush, postJSON, outbox, queue, assistant: () => assistant, isTrying: () => shownRoot !== realRoot && viewing === null,
    openQuestion: () => [...document.querySelectorAll("#thread .msg.them")].at(-1)?.querySelector(".actions") != null });
  handles = initHandles({ THREE, M, live, meshes, camera, controls, stage, state: () => ({ picked: isMany() ? null : picked, cut: !!cut, cmp: !!cmp, tool, viewing: viewing !== null }) });
  const before = `atelier.showBefore.${M.name}`;
  if (sessionStorage.getItem(before)) { sessionStorage.removeItem(before); if (ghosts.length) $("#ghost-btn").click(); }
  try { const r = await fetch("api/session?since=0"); if (r.ok) apply(await r.json()); } catch { /* no Studio server */ }
  guide = initGuide({ M, $, picked: () => !!picked, connected: () => server && assistant !== "away" });
  guide.start(); restoreDraft();
  pollLoop();
  if (smooth) document.documentElement.classList.remove("plain");      // still a fast enough computer
  sessionStorage.removeItem("atelier.tries");       // see index.html
  window.atelierReady = true;
  // Hooks for studio/tests/viewer.e2e.mjs: where a model point (mm, Z up) appears on screen, and what's loaded.
  window.atelierTest = {
    project: (mm) => { const v = new THREE.Vector3(mm[0] / 1000, mm[2] / 1000, -mm[1] / 1000).project(camera);
      const r = renderer.domElement.getBoundingClientRect(); return [r.left + (v.x + 1) / 2 * r.width, r.top + (1 - v.y) / 2 * r.height]; },
    parts: () => Object.keys(meshes).sort(), ghosts: () => ghosts.length, build: () => M.build,
    drawn: () => view.count(), shadows: () => sun.castShadow, geometries: () => renderer.info.memory.geometries, cutRange: () => [Number($("#cut-at").min), Number($("#cut-at").max)],
    screenBox: () => screenBox(),
    legWidth: () => Math.round(new THREE.Box3().setFromObject(meshes.leg_1).getSize(new THREE.Vector3()).x * 10000) / 10, overRect: () => cmp?.rect && { ...cmp.rect },
    // studio/tests/live.e2e.mjs: the cut, the size reference, and what's under a screen point
    cut: () => cut && { axis: cut.axis, at_mm: cut.mm, flip: cut.flip, label: $("#cut-label").textContent, caps: Object.keys(cut.caps).length,
      clipped: Object.values(meshes).every((m) => m.material.clippingPlanes?.length === 1) },
    clippedAny: () => Object.values(meshes).some((m) => m.material.clippingPlanes?.length) || cutGroup.children.length > 0,
    setCut: (mm) => { const s = $("#cut-at"); s.value = mm; s.dispatchEvent(new Event("input")); return Number(s.value); },
    modelBox: () => mmBox(modelBox), partBox: (n) => mmBox(new THREE.Box3().setFromObject(meshes[n])),
    reference: () => ref && { kind: ref.kind, label: ref.label.textContent, box: mmBox(ref.box), defaultKind: defaultRef() },
    under: (x, y) => { const h = cast({ clientX: x, clientY: y });
      let onRef = false;
      if (ref) { const r = new THREE.Raycaster(); r.setFromCamera(mouse, camera);
        ref.obj.updateMatrixWorld(true); ref.obj.traverse((o) => { if (o.isMesh) { const b = o.geometry.boundingBox || (o.geometry.computeBoundingBox(), o.geometry.boundingBox);
          if (r.ray.intersectsBox(b.clone().applyMatrix4(o.matrixWorld))) onRef = true; } }); }
      return { part: h ? h.object.userData.part : null, cutFace: !!h?.capNormal, onRef }; },
  };
}
main().catch((e) => { $("#hint").textContent = "Couldn't open the model: " + e.message; });

let handles = null;                 // drag handles on the selected part's faces (handles.js)
(function loop() { controls.update(); view.draw(); placeOverlays(); drawGizmo(); handles?.place(); requestAnimationFrame(loop); })();
