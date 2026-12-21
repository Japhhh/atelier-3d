// Browser test: Studio without the internet. Run by tests/test_offline.py, which serves two bundles:
// one with three.js in it, one made without `npm install`. Prints one JSON result line.
// Usage: node offline.e2e.mjs <url of the bundle> <url of the bundle without three.js> <three's folder>
import { readFileSync } from "node:fs";
import { launch, open, settle } from "./browser.mjs";

const [url, cdnUrl, three] = process.argv.slice(2);
const out = { errors: [] };
const browser = await launch();
const CDN = "https://cdn.jsdelivr.net/npm/three@0.170.0/";

// A page that can only reach this computer; `answer` may stand in for the internet. asked: what it tried.
async function newPage(answer) {
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 } });
  const page = await context.newPage(), asked = [], local = [];
  await context.route("**/*", (r) => {
    const u = r.request().url();
    if (new URL(u).hostname === "127.0.0.1") { local.push(u); return r.continue(); }
    asked.push(u);
    return answer ? answer(r, u) : r.abort("internetdisconnected");
  });
  return { page, asked, local };
}
const clickAt = async (page, mm) => { const [x, y] = await page.evaluate((p) => window.atelierTest.project(p), mm); await page.mouse.click(x, y); };

try {
  const { page, asked, local } = await newPage();
  page.on("pageerror", (e) => out.errors.push(String(e)));
  await open(page, url);
  console.error(`${local.length} files to open`);
  out.title = await page.locator("#model-title").innerText();
  await clickAt(page, [-100, 0, 300]);
  out.picked = await page.locator("#p-title").innerText();
  await page.locator("#cut-btn").click();
  await settle(page, 300);
  out.cut = await page.locator("#cut-label").innerText();
  await page.locator("#cut-btn").click();
  await page.locator("#ref-btn").click();
  await settle(page, 300);
  out.reference = await page.evaluate(() => !!window.atelierTest.reference());
  await page.locator("#live-toggle").click();
  await page.locator("[data-param=leg_diameter]").fill("36");
  await page.waitForFunction(() => document.querySelector("#live-status").textContent.includes("→ 36 mm"));
  out.legTried = await page.evaluate(() => window.atelierTest.legWidth());
  out.downloads = {};
  for (const ext of ["3mf", "step", "glb", "stl"]) {
    await page.locator("#dl-btn").click();                      // the menu closes after each file
    const [dl] = await Promise.all([page.waitForEvent("download"), page.locator(`.dl-item[data-ext='${ext}']`).click()]);
    out.downloads[ext] = readFileSync(await dl.path()).length;
  }
  out.asked = asked;

  // a script that never arrives, with nothing coming from the internet: the message doesn't blame it
  const lost = await newPage();
  await lost.page.route("**/vendor/three/build/*", (r) => r.abort("connectionrefused"));
  await lost.page.goto(url);
  await lost.page.waitForFunction(() => document.querySelector("#hint")?.textContent.includes("couldn't load"));
  out.lostHere = await lost.page.locator("#hint").innerText();

  // Without npm install: three.js comes from the internet (played here by the installed copy) ...
  const cdn = await newPage((r, u) => (u.startsWith(CDN)
    ? r.fulfill({ contentType: "text/javascript", headers: { "Access-Control-Allow-Origin": "*" }, body: readFileSync(`${three}/${u.slice(CDN.length)}`) })
    : r.abort()));
  cdn.page.on("pageerror", (e) => out.errors.push(String(e)));
  await open(cdn.page, cdnUrl);
  await clickAt(cdn.page, [-100, 0, 300]);
  out.cdn = { picked: await cdn.page.locator("#p-title").innerText(), asked: [...new Set(cdn.asked)].sort(),
    trySizes: await cdn.page.locator("#live-toggle").isVisible() };
  // ... and without the internet the page says so
  const none = await newPage();
  await none.page.goto(cdnUrl);
  await none.page.waitForFunction(() => document.querySelector("#hint")?.textContent.includes("couldn't load"));
  out.cdnLost = await none.page.locator("#hint").innerText();
} catch (e) {
  out.errors.push(String(e));
} finally {
  await browser.close();
  console.log(JSON.stringify(out));
}
