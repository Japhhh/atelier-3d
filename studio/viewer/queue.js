// The comment queue: everything the person asks for (comments, size changes, tries, Agree) waits at
// the end of the conversation, where it can be changed or removed, until they press Send. Then it all
// goes to the assistant at once. The queue is kept in this browser (records in localStorage, the
// picture of each view in IndexedDB), so it survives a reload, a rebuild and closing the tab, and
// every open tab shows the same one.
import { ai } from "./assistant.js";

const comments = (n) => `${n} comment${n === 1 ? "" : "s"}`;
const NEEDS_TEXT = new Set(["comment", "compare"]);
const PROBLEM = "This doesn't match the model as it is now, so it wasn't sent. Remove it, then pick the part and say it again.";
const MOST = 200;                          // comments in one batch (MAX_BATCH in studio.py)

// Enter without Shift, and not the Enter that picks a word while typing Japanese or Chinese (229: Safari)
export const isEnter = (e) => e.key === "Enter" && !e.shiftKey && !e.altKey && !e.isComposing && e.keyCode !== 229;

// Pictures by the comment's `created`. A comment whose picture can't be kept is sent without one.
export const pictures = (() => {
  let db = null;
  const opened = () => (db ??= new Promise((res, rej) => {
    const r = indexedDB.open("atelier.pictures", 1);
    r.onupgradeneeded = () => r.result.createObjectStore("pictures");
    r.onsuccess = () => res(r.result); r.onerror = r.onblocked = () => rej(r.error);
  }));
  const run = async (mode, use) => {
    try {
      const store = (await opened()).transaction("pictures", mode).objectStore("pictures"), r = use(store);
      return await new Promise((res, rej) => { r.onsuccess = () => res(r.result); r.onerror = () => rej(r.error); });
    } catch { return undefined; }
  };
  return { get: (id) => run("readonly", (s) => s.get(id)), put: (id, url) => run("readwrite", (s) => s.put(url, id)), drop: (id) => run("readwrite", (s) => s.delete(id)) };
})();

// Send records to the Studio server in one go. One result per record, in order: { ok } or { ok: false, errors }.
// Throws when Studio didn't answer; sending the same records again is safe (the server keeps one).
export async function deliver(postJSON, recs) {
  const results = [];
  for (let i = 0; i < recs.length; i += MOST) results.push(...await deliverSome(postJSON, recs.slice(i, i + MOST)));
  return results;
}
async function deliverSome(postJSON, recs) {
  let full = await Promise.all(recs.map(async ({ problem, ...rec }) => { const picture = await pictures.get(rec.created); return picture ? { ...rec, picture } : rec; }));
  const batch = async () => (await postJSON("api/batch", { records: full })).results;
  let results;
  try { results = await batch().catch((e) => { if (e.status !== 413) throw e; full = full.map(({ picture, ...r }) => r); return batch(); }); }
  catch (e) {
    if (e.status !== 404) throw e;
    results = [];                          // a Studio server from before batches: one at a time
    for (const rec of full) {
      try { results.push({ ok: true, ...await postJSON("api/feedback", rec) }); }
      catch (x) { if (!(x.status >= 400 && x.status < 500)) throw x; results.push({ ok: false, error: x.message, errors: x.cause?.errors }); }
    }
  }
  if (!Array.isArray(results) || results.length !== recs.length) throw Object.assign(new Error("unexpected answer"), { status: 500 });
  recs.forEach((r, i) => { if (results[i].ok) pictures.drop(r.created); });
  return results;
}

export function initQueue(ctx) {
  const { M, $, esc } = ctx;
  const KEY = `atelier.queue.${M.name}`, box = $("#queue"), btn = $("#send-all");
  let memory = null;                       // used when the browser keeps nothing (storage off or full)
  let sending = false, editing = null;
  const list = () => { if (memory) return memory; try { return JSON.parse(localStorage.getItem(KEY) || "[]"); } catch { return []; } };
  function keep(next) {
    try { localStorage.setItem(KEY, JSON.stringify(next)); memory = null; } catch { memory = next; }
    draw();
  }
  const same = (a, b) => a.created === b.created && a.text === b.text;

  function button() {
    const n = list().length, say = sending ? "Sending…" : n ? `Send ${comments(n)} to {ai}` : "Send to {ai}";
    if (btn.dataset.ai !== say) { btn.dataset.ai = say; btn.textContent = ai(say); }
    btn.disabled = sending || !n;
  }
  function draw() {
    const items = list(), was = editing && box.querySelector(".q-text"), typed = was?.value;
    const caret = was && was === document.activeElement && [was.selectionStart, was.selectionEnd];
    if (editing && !items.some((r) => r.created === editing)) editing = null;
    ctx.clearPins();
    box.replaceChildren(...items.map((rec, i) => {
      const n = ctx.pin(rec, i), el = document.createElement("div"), s = ctx.summary(rec);
      el.className = "msg you queued"; el.dataset.queued = rec.created;
      const mine = editing === rec.created;
      el.innerHTML = `<b>${n} · ${esc(ctx.where(rec))}</b>${s ? `<br>${esc(s)}` : ""}${mine ? `<textarea class="textarea q-text" rows="3" aria-label="Your comment"></textarea>` : rec.text ? `<br>${esc(rec.text).replace(/\n/g, "<br>")}` : ""}
        ${rec.problem ? `<div class="q-problem">${esc(rec.problem)}</div>` : ""}
        <div class="q-foot"><span class="q-state">Queued</span>${mine ? '<button type="button" class="q-save">Save</button><button type="button" class="q-cancel">Cancel</button>'
          : `${rec.kind === "keep" ? "" : '<button type="button" class="q-edit">Edit</button>'}<button type="button" class="q-remove">Remove</button>`}</div>`;
      el.querySelectorAll("button").forEach((b) => { b.disabled = sending; });
      if (mine) {
        const t = el.querySelector(".q-text"); t.value = typed ?? rec.text ?? "";
        t.addEventListener("keydown", (e) => { if (e.key === "Escape") { e.stopPropagation(); stop(); } else if (isEnter(e)) { e.preventDefault(); if (!e.repeat) save(); } });
      }
      el.querySelector(".q-edit")?.addEventListener("click", () => { if (editing && !save()) return; editing = rec.created; draw(); const t = box.querySelector(".q-text"); t.focus(); t.setSelectionRange(t.value.length, t.value.length); });
      el.querySelector(".q-remove")?.addEventListener("click", () => { pictures.drop(rec.created); keep(list().filter((r) => r.created !== rec.created)); });
      el.querySelector(".q-save")?.addEventListener("click", save);
      el.querySelector(".q-cancel")?.addEventListener("click", stop);
      return el;
    }));
    if (caret) { const t = box.querySelector(".q-text"); t?.focus({ preventScroll: true }); t?.setSelectionRange(...caret); }     // a reply arriving doesn't interrupt typing
    const empty = $("#empty"); if (empty) empty.hidden = items.length > 0;
    button(); ctx.changed();
  }
  function stop() { editing = null; draw(); }
  // Keep what's being edited. False when it can't be: a comment has to say something.
  function save() {
    if (!editing) return true;
    const t = box.querySelector(".q-text"), text = t.value.trim(), rec = list().find((r) => r.created === editing);
    if (rec && NEEDS_TEXT.has(rec.kind) && !text) { t.classList.add("bad"); t.placeholder = "Write something, or remove this comment."; t.focus(); return false; }
    const id = editing; editing = null;
    keep(list().map(({ problem, ...r }) => (r.created === id ? { ...r, text } : problem ? { ...r, problem } : r)));
    return true;
  }

  function add(rec, picture) {
    const now = list();
    if (rec.kind === "keep" && now.some((r) => r.kind === "keep" && r.edit.param === rec.edit.param)) return;
    while (now.some((r) => r.created === rec.created)) rec.created = new Date(Date.parse(rec.created) + 1).toISOString();   // it's how a comment is known
    if (picture) pictures.put(rec.created, picture);
    keep([...now, rec]);
    const t = $("#thread"); t.scrollTop = t.scrollHeight;
  }

  // "sent", "waiting" (Studio isn't there: sent when it's back), "refused" (some are still queued), "failed" or "empty"
  async function run() {
    if (!save()) return "refused";
    const recs = list();
    if (!recs.length) return "empty";
    sending = true; draw();
    try {
      // only what was sent leaves the queue: more may have been added or changed meanwhile, here or in another tab
      const later = () => { ctx.later(recs.map(({ problem, ...r }) => r)); keep(list().filter((r) => !recs.some((x) => same(x, r)))); return "waiting"; };
      if (!ctx.connected()) return later();
      let results;
      try { results = await deliver(ctx.postJSON, recs); }
      catch (e) {
        if (!e.status) { ctx.lost(); return later(); }
        ctx.say("Studio couldn't send your comments just now. They're still in the queue: try again.");
        return "failed";
      }
      const bad = new Map(recs.map((r, i) => [r, results[i]]).filter(([, x]) => !x.ok));
      keep(list().flatMap((r) => {
        const was = recs.find((x) => same(x, r));
        if (!was) return [r];
        if (!bad.has(was)) return [];
        return [{ ...r, problem: PROBLEM }];
      }));
      await ctx.sent(recs.length - bad.size);
      return bad.size ? "refused" : "sent";
    } finally { sending = false; draw(); }
  }
  const send = () => (sending ? Promise.resolve("busy") : navigator.locks ? navigator.locks.request(KEY, run) : run());

  btn.addEventListener("click", send);
  addEventListener("storage", (e) => { if (e.key === KEY || e.key === null) draw(); });
  return { add, send, draw, list, save,
    // comments that waited for Studio and were then refused: back in the queue, saying why
    back(recs) { const now = list(); keep([...now, ...recs.filter((r) => !now.some((x) => x.created === r.created)).map((r) => ({ ...r, problem: PROBLEM }))]); },
    // the server has this one (sent from another tab, or its answer was lost on the way)
    arrived(rec) { if (rec?.created && list().some((r) => same(r, rec))) { pictures.drop(rec.created); keep(list().filter((r) => !same(r, rec))); } } };
}
