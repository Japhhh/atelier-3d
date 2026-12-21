// Browser test for the Studio viewer. Run by tests/test_studio.py, which bundles the models and
// serves them; this script drives Chrome (or $CHROME) headless and prints one JSON result line.
// Usage: node viewer.e2e.mjs <url of the bundle> [<url of a rebuilt bundle>]
import { launch, open, settle } from "./browser.mjs";

const [url, rebuiltUrl] = process.argv.slice(2);
const out = { errors: [] };
const browser = await launch();

async function openPage(u) {
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  page.on("pageerror", (e) => out.errors.push(String(e)));
  await open(page, u);
  await page.evaluate(() => localStorage.clear());
  return page;
}

try {
  const page = await openPage(url);
  out.title = await page.locator("#model-title").innerText();
  out.version = await page.locator("#version-label").innerText();
  out.check = await page.locator("#check-label").innerText();
  out.parts = await page.evaluate(() => window.atelierTest.parts());
  out.sidebar = (await page.locator("#parts").innerText()).split("\n").filter(Boolean);

  // Nothing moves, nothing is drawn; turning the view draws it, and then it rests again.
  const drawn = () => page.evaluate(() => window.atelierTest.drawn());
  await settle(page, 300);
  const rest = await drawn();
  await page.evaluate(() => { window.touched = 0; new MutationObserver((l) => { window.touched += l.length; }).observe(document.body, { subtree: true, childList: true, attributes: true, characterData: true }); });
  await settle(page, 1000);
  out.drawnAtRest = await drawn() - rest; out.touchedAtRest = await page.evaluate(() => window.touched);
  const at = () => page.evaluate(() => window.atelierTest.project([100, 0, 300]));
  const before = await at();
  await page.mouse.move(720, 800); await page.mouse.down(); await page.mouse.move(800, 800, { steps: 4 }); await page.mouse.up();
  await settle(page, 200);
  out.drawnTurning = await drawn() - rest; out.turned = JSON.stringify(before) !== JSON.stringify(await at());
  let last = -1;
  while (last !== await drawn()) { last = await drawn(); await settle(page, 300); }      // the turn eases out, then rests
  await page.locator("[data-tool=reset]").click(); await settle(page, 300);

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
  await settle(page, 300);
  // They wait, numbered, until Send; nothing has gone anywhere yet. Without a server they're then kept here.
  out.queued = { sent: await page.evaluate(() => window.atelierOutbox().length), bubbles: await page.locator("#queue .msg.you.queued > b").allInnerTexts(),
    pins: await page.locator("#overlays .pin.queued").allInnerTexts(), button: await page.locator("#send-all").innerText(), records: await page.evaluate(() => window.atelierQueue()) };
  await page.locator("#send-all").click();
  await page.waitForFunction(() => window.atelierOutbox().length === 3);
  await settle(page, 100);
  out.queued.after = [await page.evaluate(() => window.atelierQueue().length), await page.locator("#overlays .pin").allInnerTexts(), await page.locator("#send-all").isDisabled()];
  out.records = await page.evaluate(() => window.atelierOutbox());
  out.connection = await page.locator("#conn-text").innerText();
  out.lastReply = await page.locator("#thread .notice").last().innerText();
  out.claudeBubbles = await page.locator("#thread .msg.them").count();
  out.beforeEnabled = await page.locator("#ghost-btn").isEnabled();
  await page.close();

  if (rebuiltUrl) {
    const p2 = await openPage(rebuiltUrl);
    out.rebuilt = { version: await p2.locator("#version-label").innerText(), ghosts: await p2.evaluate(() => window.atelierTest.ghosts()),
      beforeEnabled: await p2.locator("#ghost-btn").isEnabled(), key: await p2.locator("#key-text").innerText() };
    await p2.locator("label[for=sd2]").click();
    out.rebuilt.versions = (await p2.locator("#versions .row").allInnerTexts()).map((t) => t.replace(/\s+/g, " ").trim());
    await p2.locator("#ghost-btn").click();
    out.rebuilt.keyShown = await p2.locator("#key").isVisible();
    // an earlier version can be looked at, and comments wait until you're back to now
    const leg = () => p2.evaluate(() => window.atelierTest.legWidth());
    out.rebuilt.legNow = await leg();
    await p2.locator("[data-version='1']").click();
    await p2.waitForFunction(() => window.atelierViewing() === 1);
    out.rebuilt.legVersion1 = await leg();
    out.rebuilt.hintVersion1 = await p2.locator("#hint").innerText();
    await p2.locator("label[for=sd1]").click(); await p2.locator("[data-part=seat]").click(); await p2.locator("label[for=sd2]").click();
    await p2.locator("textarea[name=text]").fill("looks good");
    await p2.locator("#fb .primary").click();
    out.rebuilt.heldBack = await p2.locator("#thread .notice").last().innerText();
    out.rebuilt.queued = await p2.evaluate(() => window.atelierQueue().length + window.atelierOutbox().length);
    out.rebuilt.noteKept = await p2.locator("textarea[name=text]").inputValue();
    await p2.locator("[data-version='now']").click();
    out.rebuilt.legBack = await leg();
    // a try survives looking at an old version; a fast "now" beats a slow load; no handles on old versions
    await p2.locator("#live-toggle").click();
    await p2.locator("[data-param=seat_thickness]").fill("40");
    await p2.waitForFunction(() => window.atelierDraft());
    await p2.locator("[data-version='1']").click();
    await p2.waitForFunction(() => window.atelierViewing() === 1);
    await p2.locator("label[for=sd1]").click(); await p2.locator("[data-part=seat]").click(); await p2.locator("label[for=sd2]").click();
    out.rebuilt.gripsOnOld = await p2.locator(".grip").count();
    await p2.locator("[data-version='now']").click();
    await settle(p2, 400);
    out.rebuilt.tryBack = await p2.evaluate(() => window.atelierDraft() && window.atelierViewing() === null);
    await p2.evaluate(() => { document.querySelector("[data-version='1']").click(); document.querySelector("[data-version='now']").click(); });
    await settle(p2, 600);
    out.rebuilt.raceViewing = await p2.evaluate(() => window.atelierViewing());
    await p2.close();
  }

  // A script that doesn't arrive: Studio tries again by itself, and says so if it never does.
  const p3 = await browser.newPage();
  let lose = 1;
  await p3.route("**/handles.js", (r) => (lose-- > 0 ? r.abort("connectionrefused") : r.continue()));
  await open(p3, url);
  out.lostOnce = { left: lose, tries: await p3.evaluate(() => sessionStorage.getItem("atelier.tries")) };
  lose = Infinity;
  await p3.reload();
  await p3.waitForFunction(() => document.querySelector("#hint")?.textContent.includes("couldn't load"));
  out.lostAlways = await p3.locator("#hint").innerText();
  await p3.close();
} catch (e) {
  out.errors.push(String(e));
} finally {
  await browser.close();
  console.log(JSON.stringify(out));
}
