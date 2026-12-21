// "End session": the person is done. It says what hasn't been sent, delivers waiting comments,
// tells the Studio server (which tells the assistant and then stops), and leaves a page that says it's
// safe to close. Another open tab shows the same page when the end event reaches it.
import { ai } from "./assistant.js";
const CHECK = '<svg width="44" height="44" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M8 12.4l2.7 2.7L16 9.6"/></svg>';
const comments = (n) => `${n} comment${n === 1 ? "" : "s"}`;

export function initEnd(ctx) {
  const { M, $, esc } = ctx;
  const wrap = document.createElement("span");
  wrap.className = "dl"; wrap.id = "end"; wrap.hidden = true;        // shown once a Studio server has answered
  wrap.innerHTML = `<button type="button" class="endbtn" id="end-btn" aria-haspopup="dialog" aria-expanded="false" title="Finish and close Studio safely">End session</button>
    <div class="dl-menu end-menu" id="end-menu" role="dialog" aria-labelledby="end-title" hidden>
      <b id="end-title">End this session?</b>
      <p>Everything you've sent is saved. Studio will close, and you can carry on another time.</p>
      <ul class="dl-note" id="end-notes"></ul>
      <div class="end-actions"><button type="button" class="pill" id="end-no">Keep working</button><button type="button" class="pill" id="end-nosend" hidden>End without sending</button><button type="button" class="pill main" id="end-yes">End session</button></div>
      <div class="dl-status" id="end-status" aria-live="polite"></div>
    </div>`;
  $("#conn").after(wrap);
  const menu = $("#end-menu"), btn = $("#end-btn");
  const close = () => { menu.hidden = true; btn.setAttribute("aria-expanded", "false"); };
  let ending = false;

  const buttons = (off) => { for (const id of ["#end-yes", "#end-no", "#end-nosend"]) $(id).disabled = off; };
  const reopen = (why) => { ending = false; buttons(false); ask(); $("#end-status").textContent = why; };

  function notes() {
    const typed = [...document.querySelectorAll("#fb textarea, #live-note")].some((t) => t.value.trim());
    const n = ctx.queue.list().length;
    return [n && ai(`${comments(n)} in your queue ${n === 1 ? "hasn't" : "haven't"} been sent to {ai} yet.`), typed && "You've typed a note but haven't sent it.",
      ctx.isTrying() && ai("The sizes you're trying haven't been sent to {ai}, so they won't be kept."),
      ctx.openQuestion() && ai("{Ai}'s last question is still waiting for your answer.")].filter(Boolean);
  }
  // What isn't sent, and the buttons that go with it. Returns the notes.
  function ask() {
    const list = notes(), queued = ctx.queue.list().length > 0;
    $("#end-notes").innerHTML = list.map((n) => `<li>${esc(n)}</li>`).join("");
    $("#end-notes").hidden = !list.length;
    $("#end-nosend").hidden = !queued; $("#end-yes").textContent = queued ? "Send and end" : "End session";
    menu.querySelector(".end-actions").classList.toggle("three", queued);
    return list;
  }
  btn.addEventListener("click", () => {
    if (!menu.hidden) return ending ? undefined : close();
    const list = ask();
    $("#end-status").textContent = "";
    menu.hidden = false; btn.setAttribute("aria-expanded", "true");
    $(list.length ? "#end-no" : "#end-yes").focus();
  });
  $("#end-no").addEventListener("click", () => { close(); btn.focus(); });
  document.addEventListener("click", (e) => { if (!ending && !wrap.contains(e.target)) close(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !ending && !menu.hidden) { close(); btn.focus(); } });
  async function finish(sendFirst) {
    ending = true; buttons(true); ctx.queue.save();        // a queued comment being edited
    $("#end-status").textContent = sendFirst ? "Sending…" : "Saving…";
    try {
      if (sendFirst && !["sent", "waiting", "empty"].includes(await ctx.queue.send())) {
        reopen(ai("Not everything could go to {ai}. See the conversation, then end again."));
        return;
      }
      if (await ctx.flush()) {                             // comments first, so the assistant gets them before the end
        reopen(ai("One of your comments couldn't go to {ai}. See the conversation, then end again."));
        return;
      }
      await ctx.postJSON("api/end", { model: M.name });
      done();
    } catch (e) {
      if (e instanceof TypeError) return done(true);       // nothing answered: Studio has already stopped
      reopen("Studio couldn't close just now. Try again.");
    }
  }
  $("#end-yes").addEventListener("click", () => finish(ctx.queue.list().length > 0));
  $("#end-nosend").addEventListener("click", () => finish(false));

  function done(stopped = false) {
    if ($("#ended")) return;
    const kept = ctx.outbox().length, queued = ctx.queue.list().length;
    const where = kept ? `${comments(kept)} couldn't be delivered yet. ${kept === 1 ? "It's" : "They're"} kept in this browser and will go to ${ai("{ai}")} the next time you open Studio.`
      : stopped ? "Studio had already stopped. Everything you sent before that is saved."
      : ctx.assistant() === "away" ? ai("Everything you sent is saved. {Ai} will see it when it's back.")
      : ai("Everything you sent is saved, and {ai} knows you've finished.");
    const page = document.createElement("div");
    page.className = "ended"; page.id = "ended"; page.setAttribute("role", "status"); page.tabIndex = -1;
    page.innerHTML = `<div class="ended-card"><span class="ended-icon">${CHECK}</span><h2>All done</h2>
      <p>${esc(where)}</p>${queued ? `<p id="ended-queue">${esc(`${comments(queued)} you didn't send ${queued === 1 ? "is" : "are"} still in this browser, ready for next time.`)}</p>` : ""}<p><b>You can close this tab now.</b></p>
      <p class="ended-later">To carry on later, tell ${esc(ai("{ai}"))}: “open the ${esc(M.name.replace(/_/g, " "))} in Studio”.</p></div>`;
    document.querySelector(".window").inert = true;
    document.body.append(page);
    document.title = `Finished · ${M.title}`;
    page.focus();
  }
  return { show: () => { wrap.hidden = false; }, done };
}
