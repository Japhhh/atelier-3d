// The comment queue where things go wrong or are changed on the way: editing, refusals, pictures too big
// to send, Agree, ending without sending, and what a refresh keeps. Run by tests/test_server.py against a
// real Studio server; prints one JSON line. Usage: node queue.e2e.mjs <url of the Studio server>
import { launch, open, ready, settle } from "./browser.mjs";

const [url] = process.argv.slice(2);
const out = { errors: [] };
const browser = await launch();

try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  page.on("pageerror", (e) => out.errors.push(String(e)));
  await open(page, url);
  await page.waitForFunction(() => !document.querySelector("#end").hidden);
  const texts = () => page.evaluate(() => window.atelierQueue().map((r) => r.text));
  const add = async (part, text) => { await page.locator(`[data-part=${part}]`).click(); await page.locator("#fb textarea").fill(text); await page.locator("#fb .primary").click(); };
  const send = () => page.locator("#send-all");
  const sent = (n) => page.waitForFunction((k) => document.querySelectorAll("#thread .msg.you:not(.queued)").length === k, n);

  out.empty = [await send().innerText(), await send().isDisabled()];

  // Agree waits in the queue too, shows it, isn't added twice, and can be taken back
  await page.locator("[data-part=seat]").click();
  await page.locator("[data-agree=edge_fillet]").click();
  out.agree = { tag: await page.locator("#p-sizes .tag.queued").allInnerTexts(), button: await page.locator("[data-agree=edge_fillet]").count(),
    send: await send().innerText(), edit: await page.locator(".queued .q-edit").count() };
  await page.locator(".queued .q-remove").click();
  out.agree.back = [await page.locator("[data-agree=edge_fillet]").count(), await texts(), await send().isDisabled()];

  // An edit can be cancelled, and can't leave a comment empty
  await add("seat", "rounder please");
  await page.locator(".q-edit").click(); await page.locator(".q-text").fill("never mind"); await page.locator(".q-cancel").click();
  out.cancelled = await texts();
  await page.locator(".q-edit").click(); await page.locator(".q-text").fill("  "); await page.locator(".q-save").click();
  out.emptied = [await page.locator(".q-text").count(), await texts()];
  await page.locator(".q-cancel").click();

  // Shift picks several parts, in the list and on the model; Enter queues, Shift+Enter is a new line
  const at = async (mm) => page.evaluate((p) => window.atelierTest.project(p), mm);
  const state = async () => [await page.locator("#p-title").innerText(), await page.locator("#parts .row.selected").evaluateAll((l) => l.map((e) => e.dataset.part)), await page.locator(".grip").count(), await page.locator("#fb .seg").isVisible()];
  await page.locator(".queued .q-remove").click();
  await page.mouse.click(...await at([-100, 0, 300]));
  await page.locator("[data-part=leg_1]").click({ modifiers: ["Shift"] });
  await page.locator("[data-part=leg_2]").click({ modifiers: ["Shift"] });
  await settle(page, 300);
  out.several = { three: await state() };
  await page.locator("[data-part=leg_1]").click({ modifiers: ["Shift"] });
  out.several.two = await state();
  await page.keyboard.down("Shift"); await page.mouse.click(...await at([-100, 0, 300])); await page.keyboard.up("Shift");
  out.several.one = (await state())[0];
  await page.keyboard.down("Shift"); await page.mouse.click(...await at([-100, 0, 300])); await page.keyboard.up("Shift");
  const box = page.locator("#fb textarea");
  await box.fill("same colour"); await box.press("Shift+Enter"); await box.pressSequentially("please");
  out.several.newLine = [await box.inputValue(), await texts()];
  await box.press("Enter");
  out.several.queued = [await box.inputValue(), await page.evaluate(() => window.atelierQueue().map((r) => [r.text, r.part, r.parts, r.kind])), await page.locator(".queued b").innerText()];
  await page.locator(".q-edit").click(); await page.locator(".q-text").fill("same colour"); await page.locator(".q-text").press("Enter");
  out.several.edited = [await texts(), await page.locator(".q-text").count()];
  await page.locator("[data-group=legs]").click({ modifiers: ["Shift"] });
  out.several.group = (await state()).slice(0, 2);
  await page.locator("[data-part=leg_1]").click();
  out.several.plain = (await state())[0];
  await send().click(); await sent(1);
  await add("seat", "rounder please");

  // One the server refuses (its part is gone) stays, with a reason; the other one goes
  await add("leg_1", "thinner");
  await page.evaluate(() => { const k = "atelier.queue.stool", q = JSON.parse(localStorage.getItem(k)); q[1].part = "leg_9"; localStorage.setItem(k, JSON.stringify(q)); });
  await page.reload(); await ready(page);
  await page.waitForFunction(() => !document.querySelector("#end").hidden);
  await send().click();
  await sent(2);
  await page.locator(".q-problem").waitFor();
  out.refused = { left: await texts(), why: await page.locator(".q-problem").innerText(), send: await send().innerText() };
  await page.locator("#end-btn").click(); await page.locator("#end-yes").click();      // and it holds up Send and end
  await page.waitForFunction(() => /Not everything/.test(document.querySelector("#end-status").textContent));
  out.refused.end = [await page.locator("#ended").count(), await page.locator("#end-yes").innerText(), await page.locator("#end-yes").isEnabled()];
  await page.locator("#end-no").click();
  await page.locator(".q-remove").click();

  // Too big for the server with its pictures: sent again without them. Pressing Send twice sends once.
  const tries = [];
  await page.route("**/api/batch", (r) => { const pics = r.request().postDataJSON().records.filter((x) => x.picture).length; tries.push(pics);
    return pics ? r.fulfill({ status: 413, json: { error: "too large or empty" } }) : r.continue(); });
  await add("leg_2", "one"); await add("leg_3", "two");
  await page.evaluate(() => { const b = document.querySelector("#send-all"); b.click(); b.click(); });
  await sent(4);
  await settle(page, 300);
  out.tooBig = { tries, left: await texts() };
  await page.unroute("**/api/batch");

  // The connection is lost during a Send: what was sent waits for Studio, and one added meanwhile stays queued.
  // Then a refresh: an edit under way is kept, and one Studio refuses by now comes back to the queue.
  let cut;
  const held = new Promise((r) => { cut = r; });
  await page.route("**/api/batch", async (r) => { await held; await r.abort("connectionreset"); });
  await add("leg_2", "first");
  await send().click();
  await add("leg_3", "meanwhile");
  cut();
  await page.waitForFunction(() => window.atelierOutbox().length === 1);
  out.lost = { outbox: await page.evaluate(() => window.atelierOutbox().map((r) => r.text)), queue: await texts() };
  await page.evaluate(() => { const k = "atelier.outbox.stool", q = JSON.parse(localStorage.getItem(k)); q.push({ ...q[0], part: "leg_9", text: "gone", created: "2026-12-21T00:00:01.000Z" }); localStorage.setItem(k, JSON.stringify(q)); });
  await page.locator(".q-edit").click(); await page.locator(".q-text").fill("meanwhile, edited");
  await page.unroute("**/api/batch");
  await page.reload(); await ready(page);
  await page.waitForFunction(() => window.atelierOutbox().length === 0);
  out.lost.after = { queue: await texts(), problems: await page.locator(".q-problem").count() };
  while (await page.locator(".q-remove").count()) await page.locator(".q-remove").first().click();

  // The tab, the folded groups, the queue and a half-typed size change come through a refresh
  await add("seat", "keep this one");
  await page.locator("[data-group=legs]").click();
  await page.locator("label[for=k2]").click();
  await page.locator("select[name=param]").selectOption("length");
  await page.locator("input[name=to]").fill("280"); await page.locator("#fb textarea").fill("a little lon");
  await page.locator("#collapse-all").click();
  out.side = { rows: await page.locator("#parts .row.child").count(), button: await page.locator("#collapse-all").getAttribute("aria-label") };
  await page.locator("label[for=sd2]").click();
  out.side.versions = [await page.locator("#versions").isVisible(), await page.locator("#parts").isVisible(), await page.locator("#collapse-all").isVisible()];
  await page.reload(); await ready(page);
  out.kept = { versions: await page.locator("#versions").isVisible(), parts: await page.locator("#parts").isVisible(), queue: await texts(),
    title: await page.locator("#p-title").innerText(), size: await page.locator("select[name=param]").inputValue(),
    to: await page.locator("input[name=to]").inputValue(), note: await page.locator("#fb textarea").inputValue(), sizeShown: await page.locator("#size-row").isVisible() };
  await page.locator("label[for=sd1]").click();
  out.kept.folded = [await page.locator("#parts .row.child").count(), await page.locator("#collapse-all").getAttribute("aria-label")];
  await page.locator("#collapse-all").click();
  out.kept.expanded = [await page.locator("#parts .row.child").count(), await page.locator("#collapse-all").getAttribute("aria-label")];
  await page.locator("#fb textarea").fill(""); await page.locator("input[name=to]").fill("");

  // End without sending: nothing goes, and the page says it's kept
  await page.waitForFunction(() => !document.querySelector("#end").hidden);
  await page.locator("#end-btn").click();
  out.end = { notes: await page.locator("#end-notes li").allInnerTexts(), buttons: await page.locator(".end-actions button:visible").allInnerTexts() };
  await page.locator("#end-nosend").click();
  await page.locator("#ended").waitFor();
  out.end.page = await page.locator("#ended-queue").innerText();
  out.end.queue = await texts();
} catch (e) {
  out.errors.push(e.stack || String(e));
} finally {
  await browser.close();
  console.log(JSON.stringify(out));
}
