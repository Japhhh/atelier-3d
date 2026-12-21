// "Try sizes": the live-edit panel of Atelier Studio (roadmap stage 4). The person changes a size,
// the Sculta engine in the page rebuilds the model in a few milliseconds and live.js checks it;
// the try is a draft shown in place of the model until "Back to the real model". "Ask ... for
// this" sends an ordinary change record (with what was tried under `live`), so the assistant still
// confirms, edits the real script and runs the real checks. Nothing here saves anything.
import { ai } from "./assistant.js";
import { loadEngine, pageTurn, rebuild, tooSlowToProbe } from "./live.js";

const plural = (w) => (w.endsWith("s") ? w : w + "s");
const PLAIN = [["edge_fillet", "edge rounding"], ["inset_from_edge", "distance from the edge"]];
export function settingLabel(name) {
  const words = name.split("_");
  if (words[words.length - 1] === "count") return `Number of ${plural(words.slice(0, -1).join(" "))}`;
  let t = name;
  for (const [k, v] of PLAIN) if (t.endsWith(k)) t = t.slice(0, -k.length) + v.replace(/ /g, "_");
  t = t.split("_").join(" ");
  return t.charAt(0).toUpperCase() + t.slice(1);
}
const unitOf = (name) => (name.endsWith("_count") ? "" : "mm");

export function initLive(ctx) {
  const { M, $, esc, partName, sizeName } = ctx;
  if (!M.live?.params?.length) return null;
  const card = document.createElement("div");
  card.className = "card live"; card.id = "live";
  card.innerHTML = `<button type="button" class="live-head" id="live-toggle" aria-expanded="false">
      <span class="chev">${ctx.icons.chev}</span><span>Try sizes</span><span class="muted live-sub">see a change straight away</span></button>
    <div class="live-body" id="live-body" hidden>
      <div class="muted live-intro">Change a size to see it at once. Nothing is saved until you ask for it.</div>
      <div class="live-scroll"><table class="sizes live-rows">${M.live.params.map((p) => `<tr data-row="${esc(p.name)}">
        <td>${esc(settingLabel(p.name))}</td>
        <td class="v"><span class="stepper"><button type="button" data-step="-1" aria-label="Less">−</button><input type="number" class="input" data-param="${esc(p.name)}" value="${p.value}" step="${p.step}" aria-label="${esc(settingLabel(p.name))}"><button type="button" data-step="1" aria-label="More">+</button></span> ${unitOf(p.name)}</td>
        <td class="live-tag" data-tag="${esc(p.name)}"></td></tr>`).join("")}</table></div>
      <div class="live-status" id="live-status"></div>
      <textarea class="textarea" id="live-note" rows="2" placeholder="Add a note (optional)"></textarea>
      <div class="live-actions"><button type="button" class="primary" id="live-send" data-ai="Ask {ai} for this" disabled>${esc(ai("Ask {ai} for this"))}</button>
        <button type="button" class="secondary" id="live-reset" disabled>Back to the real model</button></div>
    </div>`;
  $("#picked").after(card);

  const original = Object.fromEntries(M.live.params.map((p) => [p.name, p.value]));
  let src = null, timer = null, seq = 0, last = null, result = null, dragged = null;
  const inputs = [...card.querySelectorAll("[data-param]")];
  const tried = () => Object.fromEntries(inputs.filter((i) => i.value !== "" && Number(i.value) !== original[i.dataset.param])
    .map((i) => [i.dataset.param, Number(i.value)]));

  async function ready() {
    src ??= await fetch(M.live.script).then((r) => { if (!r.ok) throw new Error(String(r.status)); return r.text(); });
    await loadEngine(M.live);
  }
  // Mark settings that would change an agreed size, by trying each once (a few ms each).
  // On a model too heavy for that, only the settings agreed by name are marked; a try still says
  // when it changes an agreed size.
  async function probe() {
    const slow = tooSlowToProbe((await rebuild(M, src, {})).ms, M.live.params.length);
    for (const p of M.live.params) {
      let agreed = p.locked;
      if (!agreed && !slow) {
        await pageTurn();
        try { agreed = (await rebuild(M, src, { [p.name]: p.value + p.step })).changed.some((c) => c.agreed); } catch { /* not probeable */ }
      }
      if (agreed) card.querySelector(`[data-tag="${CSS.escape(p.name)}"]`).innerHTML = '<span class="tag agreed" title="Changing this changes a size you agreed. You\'ll be asked first.">Agreed</span>';
    }
  }

  // Group copies (all three legs) into one line, by group title when there is one.
  function changeLines(changed) {
    const seen = new Map();
    for (const c of changed) {
      const key = `${c.owner}.${c.key}`;
      if (!seen.has(key)) seen.set(key, { ...c, parts: [] });
      seen.get(key).parts.push(c.part);
    }
    return [...seen.values()].map((c) => {
      const group = Object.values(M.groups || {}).find((g) => c.parts.length > 1 && c.parts.every((p) => g.parts.includes(p)));
      const who = group ? group.title : c.parts.map(partName).join(", ");
      return { ...c, text: `${who}: ${sizeName(c.key)} ${c.from} → ${c.to} mm${c.agreed ? " (agreed)" : ""}` };
    });
  }

  async function update() {
    const params = tried(), mine = ++seq, status = $("#live-status");
    $("#live-reset").disabled = !Object.keys(params).length;
    if (!Object.keys(params).length) { last = null; result = null; ctx.showDraft(null); status.innerHTML = ""; $("#live-send").disabled = true; return; }
    try {
      await ready();
      const r = await rebuild(M, src, params);
      if (mine !== seq) return;                        // a newer try is on its way
      const gltf = await ctx.parseGLB(r.glb);
      if (mine !== seq) return;
      ctx.showDraft(gltf.scene);
      const lines = changeLines(r.changed);
      last = { params, lines, problems: r.problems }; result = { params, built: r.built };
      status.className = "live-status " + (r.problems.length ? "bad" : "ok");
      status.innerHTML = (r.problems.length
        ? `<b>This doesn't hold together:</b><ul>${r.problems.map((p) => `<li>${esc(p)}</li>`).join("")}</ul>`
        : `Rebuilt in ${Math.max(1, Math.round(r.ms))} ms. Checked: everything still touches, nothing floats.`)
        + (lines.length ? `<div class="live-changes">${lines.map((l) => esc(l.text)).join("<br>")}</div>` : "")
        + (lines.some((l) => l.agreed) ? `<div class="note" style="display:block" data-ai="This changes a size you agreed. {Ai} will check with you before making it.">${esc(ai("This changes a size you agreed. {Ai} will check with you before making it."))}</div>` : "");
      $("#live-send").disabled = false;
    } catch (e) {
      if (mine !== seq) return;
      last = null; result = null; ctx.showDraft(null); $("#live-send").disabled = true;
      status.className = "live-status bad"; status.textContent = e.message || "That size doesn't work for this model.";
    }
  }
  const later = () => { clearTimeout(timer); timer = setTimeout(update, 60); };
  inputs.forEach((i) => i.addEventListener("input", () => {
    if (dragged && i.dataset.param !== dragged.param) dragged = null;   // the drag's face position no longer holds
    later();
  }));
  card.querySelectorAll("[data-step]").forEach((b) => b.addEventListener("click", () => {
    const i = b.parentElement.querySelector("input");
    i.value = Math.round((Number(i.value) + Number(b.dataset.step) * Number(i.step)) * 1000) / 1000; later();
  }));
  $("#live-reset").addEventListener("click", () => { inputs.forEach((i) => (i.value = original[i.dataset.param])); update(); });
  $("#live-toggle").addEventListener("click", async () => {
    const body = $("#live-body"), open = body.hidden;
    body.hidden = !open; $("#live-toggle").setAttribute("aria-expanded", String(open)); card.classList.toggle("open", open);
    if (open && !card.dataset.probed) {
      card.dataset.probed = "1";
      try { await ready(); await probe(); } catch { $("#live-status").textContent = "Trying sizes isn't available for this model."; }
    }
  });
  $("#live-send").addEventListener("click", () => {
    if (!last) return;
    const note = $("#live-note").value.trim();
    const settings = Object.entries(last.params).map(([k, v]) => `${settingLabel(k)} ${original[k]} → ${v}${unitOf(k) ? " " + unitOf(k) : ""}`).join(", ");
    const live = { settings: last.params, changes: last.lines.map((l) => ({ param: `${l.owner}.${l.key}`, from: l.from, to: l.to })) };
    // a drag handle (handles.js) set this try: say which face was dragged, while it still holds
    const drag = dragged && last.params[dragged.param] === dragged.value ? dragged.drag : null;
    if (drag) live.drag = drag;
    const first = (drag && last.lines.find((l) => l.parts.includes(drag.part) || l.owner === drag.part)) || last.lines[0];
    const text = [note, last.problems.length ? `(Studio said: ${last.problems.join(" ")})` : ""].filter(Boolean).join(" ");
    const rec = first
      ? ctx.record("change", { part: first.owner, group: null, face: null, point_mm: null, normal: null, text,
          edit: { param: `${first.owner}.${first.key}`, from: first.from, to: first.to }, live })
      : ctx.record("comment", { text: [note, `I tried: ${settings}.`].filter(Boolean).join(" "), live });
    Promise.resolve(ctx.send(rec, `Tried: ${settings}`)).then((sent) => { if (sent !== false) $("#live-note").value = ""; });
  });
  // For the drag handles (handles.js): read and set settings as if typed here.
  const values = () => Object.fromEntries(inputs.map((i) => [i.dataset.param, i.value === "" ? original[i.dataset.param] : Number(i.value)]));
  function set(name, value) {
    const i = inputs.find((x) => x.dataset.param === name);
    i.value = value; clearTimeout(timer); return update();
  }
  function open() { if ($("#live-body").hidden) $("#live-toggle").click(); }
  return { tried, update, values, set, open, original: () => ({ ...original }),
    result: () => result, setDrag: (d) => { dragged = d; }, source: async () => { await ready(); return src; } };
}
