// The first-run guide (studio/viewer/guide.js), in a bundle with no Studio server behind it.
// Run by tests/test_guide.py; prints one JSON line. Usage: node guide.e2e.mjs <bundle url>
import { launch, open, ready, settle } from "./browser.mjs";

const [url] = process.argv.slice(2);
const out = { errors: [] };
const browser = await launch();

async function fresh(options) {                    // somebody who has never opened Studio
  const page = await (await browser.newContext({ viewport: { width: 1360, height: 850 }, ...options })).newPage();
  page.on("pageerror", (e) => out.errors.push(String(e)));
  return page;
}
const now = (page) => page.evaluate(() => { const g = document.querySelector("#guide"); return g.hidden ? null : Number(document.querySelector("#guide-count").textContent[0]); });
// the card is inside the window, off the toolbar, and not on top of what it points at
const clear = (page) => page.evaluate(() => {
  const r = (e) => e.getBoundingClientRect(), g = r(document.querySelector("#guide")), hits = (a, b) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
  const lit = document.querySelector(".guide-lit");
  return { inside: g.left >= 0 && g.top >= 0 && g.right <= innerWidth && g.bottom <= innerHeight, toolbar: hits(g, r(document.querySelector(".toolbar"))), target: !!lit && hits(g, r(lit)) };
});

try {
  const page = await fresh();
  await open(page, url, { guide: true });
  out.first = [await now(page), await clear(page)];
  await page.locator("#guide-next").click();       // without picking: it says how to get the box
  out.nothingPicked = [await now(page), await page.locator("#guide-text").innerText()];
  await page.locator("#guide-back").click();
  const [x, y] = await page.evaluate(() => window.atelierTest.project([-100, 0, 300]));
  await page.mouse.click(x, y);                    // the model stays usable; picking moves it on
  await settle(page, 200);
  out.picked = [await now(page), await page.locator("#p-title").innerText(), await clear(page)];
  out.sentNothing = await page.evaluate(() => window.atelierOutbox().length + window.atelierQueue().length);
  await page.reload(); await ready(page);          // halfway: carries on
  out.reloaded = await now(page);
  await page.locator("[data-part=seat]").click();
  await page.locator("textarea[name=text]").first().fill("make this a bit thicker");
  await page.locator("#fb .primary").click();
  await settle(page, 200);
  out.queued = [await now(page), await page.locator("#guide-text").innerText(), await clear(page)];
  await page.locator("#send-all").click();
  await settle(page, 200);
  out.sent = [await now(page), await page.locator("#guide-text").innerText(), await clear(page)];
  await page.route("**/model.json", async (r) => { const j = await (await r.fetch()).json(); await r.fulfill({ json: { ...j, build: "aaaaaaaaaaaa" } }); });
  await page.reload(); await ready(page);          // Claude's new version
  out.updated = [await now(page), await page.locator("#guide-title").innerText(), await clear(page)];
  await page.evaluate(() => { window.touched = 0; new MutationObserver((l) => { window.touched += l.length; }).observe(document.body, { subtree: true, childList: true, attributes: true, characterData: true }); });
  await settle(page, 700);
  out.touchedAtRest = await page.evaluate(() => window.touched);
  await page.locator("#dl-btn").click();           // finding Download finishes it
  out.done = [await now(page), await page.locator("#dl-menu").isVisible(), await page.locator(".guide-lit").count()];
  await page.reload(); await ready(page);
  out.nextTime = await now(page);
  await page.keyboard.press("Escape");
  await page.locator("#guide-btn").click();        // and back again when asked
  out.again = [await now(page), await page.evaluate(() => document.activeElement.id)];
  await page.keyboard.press("Escape");
  out.escaped = [await now(page), await page.evaluate(() => document.activeElement.id)];

  const small = await fresh({ viewport: { width: 1024, height: 620 } });
  await open(small, url, { guide: true });
  out.small = [];
  for (let n = 1; n <= 5; n++) {
    out.small.push([await now(small), await clear(small)]);
    if (n === 1) await small.locator("[data-part=seat]").click(); else if (n < 5) await small.locator("#guide-next").click();
    await settle(small, 150);
  }
  await small.locator("#guide-x").click();
  await small.reload(); await ready(small);
  out.closed = await now(small);
  out.connLines = await small.evaluate(() => { const e = document.querySelector("#conn"); return Math.round(e.getBoundingClientRect().height / parseFloat(getComputedStyle(e).lineHeight) || 1); });
} catch (e) {
  out.errors.push(String(e));
} finally {
  await browser.close();
  console.log(JSON.stringify(out));
}
