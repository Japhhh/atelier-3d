// "Download": files of the model for wherever it's going next, made in the page by the same
// Sculta engine that builds it (live.js), from the real script, never from a try in progress.
// Parts stay separate in every format but STL, which is one piece and meant for printing only.
import { ai } from "./assistant.js";
import { loadEngine } from "./live.js";

const FORMATS = [
  { ext: "3mf", title: "For a 3D printer", sub: "3MF · opens in printer apps, parts kept apart", mime: "model/3mf" },
  { ext: "step", title: "For CAD", sub: "STEP · Fusion, FreeCAD, AutoCAD, SolidWorks", mime: "model/step" },
  { ext: "glb", title: "For Blender and 3D apps", sub: "GLB · colours and parts kept", mime: "model/gltf-binary" },
  { ext: "stl", title: "STL, one piece", sub: "for older printer apps only", mime: "model/stl" },
];
const ICON = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 4v11M7.5 10.5L12 15l4.5-4.5"/><path d="M5 19.5h14"/></svg>';

export async function exportBytes(M, ext) {
  const engine = await loadEngine(M.live);
  const src = await fetch(M.live.script).then((r) => { if (!r.ok) throw new Error(String(r.status)); return r.text(); });
  const s = engine.createSession();
  try {
    if (!s.eval(src, { strict: true }).ok) throw new Error("build");
    return s.exportSceneBytes(ext);
  } finally { s.free(); }
}

export function initExport(ctx) {
  const { M, $, esc, isTrying } = ctx;
  if (!M.live?.script) return;
  const wrap = document.createElement("span");
  wrap.className = "dl";
  wrap.innerHTML = `<button class="iconbtn" id="dl-btn" aria-haspopup="menu" aria-expanded="false" title="Download the model" aria-label="Download the model">${ICON}</button>
    <div class="dl-menu" id="dl-menu" role="menu" hidden>
      <div class="dl-head">Download ${esc(M.title)}</div>
      <div class="dl-note" id="dl-note"></div>
      ${FORMATS.map((f) => `<button type="button" role="menuitem" class="dl-item" data-ext="${f.ext}"><b>${esc(f.title)}</b><span>${esc(f.sub)}</span></button>`).join("")}
      <div class="dl-status" id="dl-status" aria-live="polite"></div>
    </div>`;
  $("#theme-btn").before(wrap);
  const menu = $("#dl-menu"), btn = $("#dl-btn");
  const close = () => { menu.hidden = true; btn.setAttribute("aria-expanded", "false"); };
  btn.addEventListener("click", (e) => {
    e.stopPropagation();
    const opening = menu.hidden;
    menu.hidden = !opening; btn.setAttribute("aria-expanded", String(opening));
    if (!opening) return;
    $("#dl-status").textContent = "";
    const notes = [];
    if (isTrying?.()) notes.push("This is the real model, not the sizes you're trying.");
    if (ctx.viewingVersion?.() != null) notes.push(`This is version ${M.version} (now), not version ${ctx.viewingVersion()} you're looking at.`);
    if (M.check && !M.check.pass) notes.push("This version hasn't passed its checks yet.");
    $("#dl-note").textContent = notes.join(" ");
    $("#dl-note").hidden = !notes.length;
  });
  document.addEventListener("click", (e) => { if (!wrap.contains(e.target)) close(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") close(); });
  menu.querySelectorAll("[data-ext]").forEach((b) => b.addEventListener("click", async () => {
    const f = FORMATS.find((x) => x.ext === b.dataset.ext), status = $("#dl-status");
    status.textContent = "Making the file…";
    try {
      const bytes = await exportBytes(M, f.ext);
      const name = `${M.name}-version-${M.version}.${f.ext}`;
      const a = Object.assign(document.createElement("a"), { href: URL.createObjectURL(new Blob([bytes], { type: f.mime })), download: name });
      document.body.append(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 10000);
      status.textContent = `Saved ${name} to your Downloads.`;
      window.atelierLastDownload = { name, size: bytes.length };     // read by the browser test
    } catch {
      status.textContent = ai("Couldn't make that file. Ask {ai} to export it.");
    }
  }));
}
