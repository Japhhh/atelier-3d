// Browser test for models too heavy to try every setting on (live.js, PROBE_LIMIT_MS): the limit is
// set to 0, so any model counts as heavy. Clicking a part must not queue one rebuild per setting,
// and Try sizes must still work. Run by tests/test_handles.py; prints one JSON result line.
// Usage: node heavy.e2e.mjs <url of the Studio server>
import { launch, open, settle } from "./browser.mjs";

const out = { errors: [] };
const browser = await launch();
try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  page.on("pageerror", (e) => out.errors.push(String(e)));
  page.on("console", (m) => { if (m.type() === "error") out.errors.push(m.text()); });
  await page.route("**/live.js*", async (route) => {
    const r = await route.fetch(), body = await r.text();
    out.limitFound = body.includes("PROBE_LIMIT_MS = 6000");
    // count rebuilds too: each one makes an engine session
    await route.fulfill({ response: r, body: body.replace("PROBE_LIMIT_MS = 6000", "PROBE_LIMIT_MS = 0")
      .replace("s = engine.createSession();", "s = engine.createSession(); window.rebuilds = (window.rebuilds || 0) + 1;") });
  });
  await open(page, process.argv[2]);
  await page.locator("[data-part=seat]").click();
  await page.waitForFunction(() => window.rebuilds >= 1);
  await settle(page, 500);
  out.afterClick = await page.evaluate(() => window.rebuilds);
  out.grips = (await page.evaluate(() => window.atelierHandles())).length;
  await page.locator("[data-part=leg_1]").click();
  await settle(page, 500);
  out.afterSecond = await page.evaluate(() => window.rebuilds);
  await page.locator("#live-toggle").click();
  await page.waitForFunction((n) => window.rebuilds > n, out.afterSecond);
  await settle(page, 500);
  out.afterPanel = await page.evaluate(() => window.rebuilds);
  await page.locator("[data-param=seat_thickness]").fill("30");
  await page.waitForFunction(() => document.querySelector("#live-status").textContent.includes("Checked"));
  out.status = await page.locator("#live-status").innerText();
} finally {
  await browser.close();
}
console.log(JSON.stringify(out));
