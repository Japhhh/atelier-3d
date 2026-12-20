// Browser test for the Studio viewer. Run by tests/test_studio.py, which bundles the models and
// serves them; this script drives Chrome (or $CHROME) headless and prints one JSON result line.
// Usage: node viewer.e2e.mjs <url of the bundle> [<url of a rebuilt bundle>]
import { chromium } from "playwright-core";

const CHROME = process.env.CHROME || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const [url, rebuiltUrl] = process.argv.slice(2);
const out = { errors: [] };
const browser = await chromium.launch({ executablePath: CHROME, args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"] });

async function open(u) {
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  page.on("pageerror", (e) => out.errors.push(String(e)));
  await page.goto(u);
  await page.waitForFunction(() => window.atelierReady === true, null, { timeout: 30000 });
  await page.evaluate(() => localStorage.clear());
  return page;
}

try {
  const page = await open(url);
  out.title = await page.locator("#model-title").innerText();
  out.round = await page.locator("#round-label").innerText();
  out.check = await page.locator("#check-label").innerText();
  out.parts = await page.evaluate(() => window.atelierTest.parts());
  out.sidebar = (await page.locator("#parts").innerText()).split("\n").filter(Boolean);

  // Clicks land where they should: two points on the seat's top face, 200 mm apart.
  const click = async (mm) => { const [x, y] = await page.evaluate((p) => window.atelierTest.project(p), mm); await page.mouse.click(x, y); };
  await click([-100, 0, 300]);
  out.picked = await page.locator("#p-title").innerText();
  await page.locator("[data-tool=measure]").click();
  await click([-100, 0, 300]); await click([100, 0, 300]);
  out.measure = await page.evaluate(() => window.atelierLastMeasure);
  await page.locator("[data-tool=point]").click();

  // A size change on the Legs group, an Agree on the seat, and a plain comment.
  await page.locator("[data-group=legs]").click();
  out.groupTitle = await page.locator("#p-title").innerText();
  await page.locator("label[for=k2]").click();
  await page.locator("select[name=param]").selectOption("diameter");
  await page.locator("input[name=to]").fill("32");
  out.agreedNote = await page.locator("#note").innerText();
  await page.locator("#fb .primary").click();
  await page.locator("[data-part=seat]").click();
  await page.locator("[data-agree=edge_fillet]").click();
  await click([0, 120, 300]);
  await page.locator("textarea[name=text]").fill("a bit rounder at the edge");
  await page.locator("#fb .primary").click();
  await page.waitForTimeout(300);
  out.records = await page.evaluate(() => window.atelierOutbox());
  out.connection = await page.locator("#conn-text").innerText();
  out.lastReply = await page.locator("#thread .notice").last().innerText();
  out.claudeBubbles = await page.locator("#thread .msg.them").count();
  out.beforeEnabled = await page.locator("#ghost-btn").isEnabled();
  await page.close();

  if (rebuiltUrl) {
    const p2 = await open(rebuiltUrl);
    out.rebuilt = { round: await p2.locator("#round-label").innerText(), ghosts: await p2.evaluate(() => window.atelierTest.ghosts()),
      beforeEnabled: await p2.locator("#ghost-btn").isEnabled(), key: await p2.locator("#key-text").innerText() };
    await p2.locator("#ghost-btn").click();
    out.rebuilt.keyShown = await p2.locator("#key").isVisible();
    // an earlier round can be looked at, and comments wait until you're back to now
    const leg = () => p2.evaluate(() => window.atelierTest.legWidth());
    out.rebuilt.legNow = await leg();
    await p2.locator("[data-round='2']").click();
    await p2.waitForFunction(() => window.atelierViewing() === 2, null, { timeout: 10000 });
    out.rebuilt.legRound2 = await leg();
    out.rebuilt.hintRound2 = await p2.locator("#hint").innerText();
    await p2.locator("[data-part=seat]").click();
    await p2.locator("textarea[name=text]").fill("looks good");
    await p2.locator("#fb .primary").click();
    out.rebuilt.heldBack = await p2.locator("#thread .notice").last().innerText();
    out.rebuilt.outbox = await p2.evaluate(() => window.atelierOutbox().length);
    await p2.locator("[data-round='now']").click();
    out.rebuilt.legBack = await leg();
    // a try survives looking at an old round; a fast "now" beats a slow load; no handles on old rounds
    await p2.locator("#live-toggle").click();
    await p2.locator("[data-param=seat_thickness]").fill("40");
    await p2.waitForFunction(() => window.atelierDraft(), null, { timeout: 10000 });
    await p2.locator("[data-round='2']").click();
    await p2.waitForFunction(() => window.atelierViewing() === 2, null, { timeout: 10000 });
    await p2.locator("[data-part=seat]").click();
    out.rebuilt.gripsOnOld = await p2.locator(".grip").count();
    await p2.locator("[data-round='now']").click();
    await p2.waitForTimeout(400);
    out.rebuilt.tryBack = await p2.evaluate(() => window.atelierDraft() && window.atelierViewing() === null);
    await p2.evaluate(() => { document.querySelector("[data-round='2']").click(); document.querySelector("[data-round='now']").click(); });
    await p2.waitForTimeout(600);
    out.rebuilt.raceViewing = await p2.evaluate(() => window.atelierViewing());
    await p2.close();
  }
} catch (e) {
  out.errors.push(String(e));
} finally {
  await browser.close();
  console.log(JSON.stringify(out));
}
