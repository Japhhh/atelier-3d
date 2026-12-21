// The first-run guide: five small cards, one at a time, beside the thing each is about. It moves on
// when the person does the thing (or presses Next), sends nothing itself, and never covers the
// page: everything stays usable. Shown once per browser; the ? button in the title bar brings it back.
// The step is kept in sessionStorage, because a rebuild reloads the page halfway through.
import { ai } from "./assistant.js";
const DONE = "atelier.guide", STEP = "atelier.guideStep";
const ICON = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M9.6 9.4a2.5 2.5 0 1 1 3.6 2.3c-.8.4-1.2.9-1.2 1.8"/><path d="M12 16.6v.1"/></svg>';
const CLOSE = '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" aria-hidden="true"><path d="M5 5l14 14M19 5L5 19"/></svg>';
const COUNT = 5, WIDTH = 280, GAP = 14;

// localStorage can be switched off: then the guide just shows again next time
const read = (store, key) => { try { return store.getItem(key); } catch { return null; } };
const write = (store, key, v) => { try { v === null ? store.removeItem(key) : store.setItem(key, v); } catch { /* not kept */ } };

export function initGuide(ctx) {
  const { M, $ } = ctx;
  const btn = document.createElement("button");
  btn.type = "button"; btn.className = "iconbtn"; btn.id = "guide-btn"; btn.innerHTML = ICON;
  btn.title = "Show how Studio works"; btn.setAttribute("aria-label", btn.title);
  $("#theme-btn").after(btn);
  const card = document.createElement("section");
  card.className = "guide"; card.id = "guide"; card.hidden = true; card.tabIndex = -1;
  card.setAttribute("role", "region"); card.setAttribute("aria-labelledby", "guide-title");
  card.innerHTML = `<i class="guide-arrow" aria-hidden="true"></i>
    <button type="button" class="guide-x" id="guide-x" title="Close the guide" aria-label="Close the guide">${CLOSE}</button>
    <div aria-live="polite"><b id="guide-title"></b><p id="guide-text"></p></div>
    <div class="guide-foot"><span id="guide-count"></span><button type="button" class="pill" id="guide-back">Back</button><button type="button" class="pill main" id="guide-next"></button></div>`;
  document.querySelector(".window").append(card);

  let step = 0, updated = false, lit = null;          // step 0: closed
  const steps = {
    1: () => ({ title: "Click a part of the model", side: "stage",
      text: "Or pick one from the list on the left. Drag to turn the model, and scroll to zoom." }),
    2: () => ({ title: "Say what you'd like", side: "left", at: ctx.picked() ? "#fb" : "#picked",
      text: `${ctx.picked() ? "" : "Pick a part, and a box to write in appears here. "}Use your own words, like “make this a bit thicker”. Then press Add to queue.` }),
    3: () => ({ title: "Send when you're ready", side: "left", at: "#send-all",
      text: ai("Look round and add as many comments as you like. Nothing goes to {ai} until you press Send.") }),
    4: () => ({ title: ai("{Ai} answers here"), side: "left", at: "#thread",
      text: ctx.connected() ? ai("{Ai} asks before changing anything. Press Yes, and the new version appears in this window.")
        : ai("{Ai} isn't connected right now. What you send is kept, and the answer appears here once it's back.") }),
    5: () => ({ title: updated ? "That's the new version" : "Take it with you", side: "below", at: $("#dl-btn") ? "#dl-btn" : "#guide-btn",
      text: `${updated ? "Blue is how it was before. Ask for more changes, or " : "When you're happy, "}${$("#dl-btn") ? "download it here for a 3D printer, CAD or Blender." : ai("ask {ai} for the file you need.")} The ? button brings this guide back.` }),
  };

  function show(n) {
    step = n; write(sessionStorage, STEP, n ? JSON.stringify({ step: n, model: M.name, build: M.build }) : null);
    card.hidden = !n; lit?.classList.remove("guide-lit"); lit = null;
    if (!n) return;
    const s = steps[n]();
    $("#guide-title").textContent = s.title; $("#guide-text").textContent = s.text;
    $("#guide-count").textContent = `${n} of ${COUNT}`;
    $("#guide-back").hidden = n === 1; $("#guide-next").textContent = n === COUNT ? "Done" : "Next";
    card.dataset.side = s.side;
    if (s.at) { lit = $(s.at); lit.classList.add("guide-lit"); }
    place();
  }
  function finish() { write(localStorage, DONE, "done"); updated = false; show(0); }

  // Beside what it's about, always inside the window and clear of the toolbar at the bottom.
  function place() {
    if (!step) return;
    const st = $("#stage").getBoundingClientRect(), bar = document.querySelector(".toolbar").getBoundingClientRect(), h = card.offsetHeight;
    let x, y, arrow = 0;
    if (card.dataset.side === "stage") { x = st.left + 16; y = bar.top - GAP - h; }
    else {
      const t = lit.getBoundingClientRect();
      if (card.dataset.side === "below") { x = Math.min(t.left + t.width / 2 - WIDTH + 40, innerWidth - WIDTH - 12); y = t.bottom + 12; arrow = t.left + t.width / 2 - x; }
      else { x = st.right - WIDTH - GAP; y = Math.max(st.top + 12, Math.min(t.top + 8, bar.top - GAP - h)); arrow = Math.max(18, Math.min(t.top + 30 - y, h - 18)); }
    }
    card.style.left = `${Math.round(x)}px`; card.style.top = `${Math.round(y)}px`; card.style.setProperty("--arrow", `${Math.round(arrow)}px`);
  }
  const watch = new ResizeObserver(place);
  watch.observe($("#stage")); watch.observe($("#picked"));     // the inspector grows when a part is picked

  $("#guide-next").addEventListener("click", () => (step === COUNT ? finish() : show(step + 1)));
  $("#guide-back").addEventListener("click", () => show(step - 1));
  $("#guide-x").addEventListener("click", () => { finish(); btn.focus(); });
  card.addEventListener("keydown", (e) => { if (e.key === "Escape") { e.stopPropagation(); finish(); btn.focus(); } });
  btn.addEventListener("click", () => { if (step) return finish(); updated = false; show(1); card.focus({ preventScroll: true }); });
  $("#dl-btn")?.addEventListener("click", () => { if (step === COUNT) finish(); });      // they found it

  return {
    // Called once Studio is ready: carry on after a reload, or greet somebody new.
    start() {
      let was = null;
      try { was = JSON.parse(read(sessionStorage, STEP)); } catch { /* start fresh */ }
      if (was?.model === M.name && was.step >= 1 && was.step <= COUNT) {
        updated = was.build !== M.build;
        return show(updated && was.step >= 2 ? COUNT : was.step);
      }
      if (read(localStorage, DONE) === null && !document.querySelector("#thread .msg")) show(1);
    },
    picked: () => { if (step === 1) show(2); else if (step === 2) show(2); },
    queued: () => { if (step === 1 || step === 2) show(3); },
    sent: () => { if (step >= 1 && step <= 3) show(4); },
    connection: () => { if (step && $("#guide-text").textContent !== steps[step]().text) show(step); },
  };
}
