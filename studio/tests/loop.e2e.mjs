// Browser test for one full feedback round through the Studio server (milestone M3).
// Run by tests/test_server.py, which starts the server and plays Claude (wait, reply, rebuild);
// this script plays the person in headless Chrome and prints one JSON result line.
// Usage: node loop.e2e.mjs <url of the Studio server>
import { launch, open, ready } from "./browser.mjs";

const [url] = process.argv.slice(2);
const out = { errors: [] };
const browser = await launch();
let explain = async () => {};
const thread = (page) => page.locator("#thread").innerText();

try {
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } });   // two tabs share it
  const page = await context.newPage();
  page.on("pageerror", (e) => out.errors.push(String(e)));
  const said = [];                 // told only when the round fails
  page.on("console", (m) => said.push(m.text().slice(0, 200)));
  page.on("requestfailed", (r) => said.push(`${r.url()} ${r.failure()?.errorText}`));
  explain = async () => console.error("the page: " + JSON.stringify({ said: said.slice(-20), url: page.url(), ...await page.evaluate(() => ({
    connection: document.querySelector("#conn-text")?.textContent, thread: document.querySelector("#thread")?.innerText, build: window.atelierTest?.build(),
    state: document.readyState, requests: performance.getEntriesByType("resource").slice(-6).map((e) => [e.name.split("/").pop(), Math.round(e.startTime), Math.round(e.duration)]), now: Math.round(performance.now()) })).catch((e) => ({ gone: String(e) })) }));
  await open(page, url);
  await page.evaluate(() => localStorage.clear());
  await page.waitForFunction(() => document.querySelector("#conn-text").textContent === "Connected to Claude");
  out.connection = await page.locator("#conn-text").innerText();
  out.build = await page.evaluate(() => window.atelierTest.build());

  // The person asks for thicker legs on the Legs group.
  await page.locator("[data-group=legs]").click();
  await page.locator("label[for=k2]").click();
  await page.locator("select[name=param]").selectOption("diameter");
  await page.locator("input[name=to]").fill("32");
  await page.locator("textarea[name=text]").fill("The legs look a bit thin");
  await page.locator("#fb .primary").click();
  // Two more on the seat: one is reworded, one is thought better of. All of it is still there after a refresh.
  await page.locator("[data-part=seat]").click();
  for (const t of ["a bit rouner", "paint it blue"]) { await page.locator("textarea[name=text]").fill(t); await page.locator("#fb .primary").click(); }
  const queued = () => page.evaluate(() => window.atelierQueue().map((r) => r.text));
  out.queue = { three: [await queued(), await page.locator("#send-all").innerText()] };
  await page.locator(".msg.queued").nth(1).locator(".q-edit").click();
  await page.locator(".q-text").fill("a bit rounder");
  await page.locator(".q-save").click();
  await page.locator(".msg.queued").nth(2).locator(".q-remove").click();
  await page.reload(); await ready(page);
  await page.waitForFunction(() => document.querySelector("#conn-text").textContent === "Connected to Claude");
  out.queue.after = [await queued(), await page.locator("#send-all").innerText()];
  await page.locator("#send-all").click();

  // Claude's question arrives with answer buttons.
  await page.locator("#thread .msg.them .pill").first().waitFor();
  out.youBubbles = await page.locator("#thread .msg.you").count();
  out.question = await page.locator("#thread .msg.them").last().innerText();
  out.pills = await page.locator("#thread .pill").allInnerTexts();
  out.outbox = await page.evaluate(() => window.atelierOutbox().length);

  // Yes: Claude rebuilds, and the page reloads by itself, showing what changed.
  // Something half typed at that moment comes back with it.
  await page.locator("[data-part=seat]").click();
  await page.locator("#fb textarea[name=text]").fill("half a thou");
  const reloaded = page.waitForEvent("load");
  await page.locator("#thread .pill.main").click();
  await reloaded;
  await ready(page);
  await page.waitForFunction(() => document.querySelectorAll("#thread .notice").length > 0);
  out.after = { version: await page.locator("#version-label").innerText(), draft: [await page.locator("#p-title").innerText(), await page.locator("#fb textarea[name=text]").inputValue()],
    build: await page.evaluate(() => window.atelierTest.build()),
    ghosts: await page.evaluate(() => window.atelierTest.ghosts()),
    beforeOn: await page.locator("#ghost-btn").evaluate((b) => b.classList.contains("on")),
    check: await page.locator("#check-label").innerText(),
    thread: (await thread(page)).split("\n").filter(Boolean),
    pills: await page.locator("#thread .pill").count(),
    chose: await page.locator("#thread .chose").allInnerTexts(),
  };
  await page.waitForFunction(() => [...document.querySelectorAll("#thread .msg.them")].some((m) => m.textContent.startsWith("Done")));
  out.done = await page.locator("#thread .msg.them").last().innerText();

  // End session: it says what wasn't sent, Keep working goes back, and ending leaves a page that's safe
  // to close, in every open tab, with nothing left running.
  const other = await context.newPage();
  await open(other, url);
  out.end = { staleEnd: await page.locator("#ended").count() };
  await page.locator("[data-part=seat]").click();
  await page.locator("#fb textarea[name=text]").fill("half a thought");
  await page.locator("#end-btn").click();
  out.end.notes = await page.locator("#end-notes li").allInnerTexts();
  if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/end-ask.png` });
  await page.locator("#end-no").click();
  out.end.kept = [await page.locator("#end-menu").isVisible(), await page.locator("#fb textarea[name=text]").inputValue()];
  await page.locator("#fb textarea[name=text]").fill("");
  await page.locator("#end-btn").click();
  out.end.quiet = await page.locator("#end-notes").isVisible();
  out.end.plain = await page.locator(".end-actions button:visible").allInnerTexts();
  await page.locator("#end-no").click();
  await page.locator("#fb textarea[name=text]").fill("one last thing"); await page.locator("#fb .primary").click();
  await page.locator("#end-btn").click();
  out.end.queued = [await page.locator("#end-notes li").allInnerTexts(), await page.locator(".end-actions button:visible").allInnerTexts()];
  await page.locator("#end-yes").click();
  await page.locator("#ended").waitFor();
  out.end.page = await page.locator("#ended").innerText();
  await other.locator("#ended").waitFor();
  await page.waitForTimeout(2500);
  out.end.serverGone = await fetch(url).then(() => false, () => true);
  out.end.stillThere = await page.locator("#ended").isVisible();
  if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/end-done.png` });
  await page.close();
} catch (e) {
  out.errors.push(String(e));
  await explain();
} finally {
  await browser.close();
  console.log(JSON.stringify(out));
}
