// Browser test for the live viewing tools (roadmap stage 4): Cut (a section plane) and Size (a
// familiar object beside the model). Run by tests/test_live.py, which bundles the stool and
// serves it; prints one JSON line.
// Usage: node live.e2e.mjs <url of the bundle>
import { chromium } from "playwright-core";

const CHROME = process.env.CHROME || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const [url] = process.argv.slice(2);
const out = { errors: [] };
const browser = await chromium.launch({ executablePath: CHROME, args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"] });

try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  page.on("pageerror", (e) => out.errors.push(String(e)));
  page.on("console", (m) => { if (m.type() === "error") out.errors.push(m.text()); });
  await page.goto(url);
  await page.waitForFunction(() => window.atelierReady === true, null, { timeout: 30000 });
  await page.evaluate(() => localStorage.clear());
  const T = (fn, arg) => page.evaluate(([f, a]) => window.atelierTest[f](a), [fn, arg]);
  const screen = (mm) => T("project", mm);
  const under = async (mm) => { const [x, y] = await screen(mm); return page.evaluate(([a, b]) => window.atelierTest.under(a, b), [x, y]); };
  const click = async (mm) => { const [x, y] = await screen(mm); await page.mouse.click(x, y); await page.waitForTimeout(50); };
  const title = () => page.locator("#p-title").innerText();
  const SEAT = [-100, 0, 300];                  // on the seat's top face

  out.model = await T("modelBox");
  const legs = {};
  for (const n of ["leg_1", "leg_2", "leg_3"]) {
    const b = await T("partBox", n); legs[n] = [(b.min[0] + b.max[0]) / 2, (b.min[1] + b.max[1]) / 2];
  }
  out.before = { seat: (await under(SEAT)).part };

  // ---- Cut ----
  await page.locator("#cut-btn").click();
  out.cutOn = { state: await T("cut"), barShown: await page.locator("#cut-bar").isVisible(),
    label: await page.locator("#cut-label").innerText(), btnOn: await page.locator("#cut-btn").evaluate((b) => b.classList.contains("on")) };
  out.cutOn.at = await T("setCut", 150);
  out.cutOn.label150 = await page.locator("#cut-label").innerText();
  // above the cut: the seat is gone, a click there doesn't select it
  await page.locator("[data-part=leg_2]").click();
  out.above = { under: await under(SEAT) };
  await click(SEAT);
  out.above.title = await title();
  // below the cut: each leg's side still picks that leg (whichever leg is not hidden behind another)
  out.below = {};
  for (const [n, [x, y]] of Object.entries(legs)) out.below[n] = await under([x, y, 80]);
  // the cut face: the middle of a leg at the cut height is that leg's cut face
  out.face = {};
  for (const [n, [x, y]] of Object.entries(legs)) out.face[n] = await under([x, y, 150]);
  const [lx, ly] = legs.leg_1;
  await click([lx, ly, 150]);
  out.face.title = await title();
  out.face.where = await page.locator("#p-where").innerText();
  await page.locator("textarea[name=text]").fill("Is the leg solid all the way through?");
  await page.locator("#fb .primary").click();
  await page.waitForTimeout(200);
  // measuring across the cut face: the leg is 28 mm across
  await page.locator("[data-tool=measure]").click();
  await click([lx - 10, ly, 150]); await click([lx + 10, ly, 150]);
  out.face.measure = await page.evaluate(() => window.atelierLastMeasure);
  await page.locator("[data-tool=point]").click();
  // other directions and the other side
  await page.locator("label[for=cu2]").click();
  out.dirs = { x: await page.locator("#cut-label").innerText() };
  await T("setCut", 100);
  out.dirs.x100 = await page.locator("#cut-label").innerText();
  await page.locator("label[for=cu3]").click();
  out.dirs.y = await page.locator("#cut-label").innerText();
  await page.locator("#cut-flip").click();
  out.dirs.flip = (await T("cut")).flip;
  await page.locator("label[for=cu1]").click();
  out.dirs.z = await page.locator("#cut-label").innerText();
  // off: everything back
  await page.locator("#cut-btn").click();
  out.cutOff = { state: await T("cut"), clipped: await T("clippedAny"), barShown: await page.locator("#cut-bar").isVisible(), seat: (await under(SEAT)).part };

  // ---- Size ----
  await page.locator("#ref-btn").click();
  await page.waitForTimeout(100);
  const ref = async () => {
    const r = await T("reference");
    const c = [(r.box.min[0] + r.box.max[0]) / 2, (r.box.min[1] + r.box.max[1]) / 2, Math.min(r.box.max[2] / 2, 400)];
    return { ...r, under: await under(c), labelShown: await page.locator("#overlays .reflabel").isVisible(),
      labels: await page.locator("#overlays .reflabel").count(), barShown: await page.locator("#ref-bar").isVisible(), centre: c };
  };
  out.ref = { first: await ref() };
  // a click on it selects nothing and measures nothing
  await page.locator("[data-part=leg_3]").click();
  await click(out.ref.first.centre);
  out.ref.titleAfterClick = await title();
  await page.locator("[data-tool=measure]").click();
  await page.evaluate(() => { window.atelierLastMeasure = null; });
  await click(out.ref.first.centre); await click([out.ref.first.centre[0] + 20, out.ref.first.centre[1], out.ref.first.centre[2]]);
  out.ref.measure = await page.evaluate(() => window.atelierLastMeasure);
  await page.locator("[data-tool=point]").click();
  out.ref.kinds = {};
  for (const [i, k] of ["coin", "phone", "hand", "paper", "person"].entries()) {
    await page.locator(`label[for=rf${i + 1}]`).click();
    await page.waitForTimeout(50);
    out.ref.kinds[k] = await ref();
  }
  await page.locator("#ref-btn").click();
  out.refOff = { state: await T("reference"), labels: await page.locator("#overlays .reflabel").count(), barShown: await page.locator("#ref-bar").isVisible() };
  out.records = await page.evaluate(() => window.atelierOutbox());
  await page.close();
} catch (e) {
  out.errors.push(String(e));
} finally {
  await browser.close();
  console.log(JSON.stringify(out));
}
