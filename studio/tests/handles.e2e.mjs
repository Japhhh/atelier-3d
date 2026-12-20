// Browser test for the drag handles (handles.js, roadmap stage 4). Run by tests/test_handles.py,
// which starts the Studio server on a bundled stool; prints one JSON result line.
// Usage: node handles.e2e.mjs <url of the Studio server> [folder for screenshots]
import { chromium } from "playwright-core";

const CHROME = process.env.CHROME || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const [url, shots] = process.argv.slice(2);
const out = { errors: [] };
const browser = await chromium.launch({ executablePath: CHROME, args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"] });

try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  page.on("pageerror", (e) => out.errors.push(String(e)));
  page.on("console", (m) => { if (m.type() === "error") out.errors.push(m.text()); });
  await page.goto(url);
  await page.waitForFunction(() => window.atelierReady === true, null, { timeout: 30000 });
  await page.evaluate(() => { localStorage.clear(); document.documentElement.dataset.theme = "light"; });
  const handles = () => page.evaluate(() => window.atelierHandles());
  const waitHandles = (part) => page.waitForFunction((p) => { const h = window.atelierHandles(); return h.length && h.every((x) => x.part === p); }, part, { timeout: 20000 });
  const value = (p) => page.locator(`[data-param=${p}]`).inputValue();
  const top = (n) => page.evaluate((x) => window.atelierTest.partBox(x).max[2], n);
  const bottom = (n) => page.evaluate((x) => window.atelierTest.partBox(x).min[2], n);
  const settle = () => page.waitForTimeout(400);
  // drag a handle `px` pixels outward along its face's direction on screen
  async function drag(face, px, { cancel = false, shot = null } = {}) {
    const h = (await handles()).find((x) => x.face === face);
    if (!h?.shown) throw new Error(`no ${face} handle to drag`);
    await page.mouse.move(h.x, h.y); await page.mouse.down();
    for (let i = 1; i <= 8; i++) await page.mouse.move(h.x + h.u[0] * px * i / 8, h.y + h.u[1] * px * i / 8);
    await settle();
    const during = { label: await page.evaluate(() => window.atelierHandleLabel()), field: await value(h.param) };
    if (shot) await page.screenshot({ path: `${shots}/${shot}` });
    if (cancel) await page.keyboard.press("Escape");
    await page.mouse.up(); await settle();
    return { ...h, ...during };
  }

  out.none = (await handles()).length;
  await page.locator("[data-part=seat]").click();
  await waitHandles("seat");
  out.seat = Object.fromEntries((await handles()).map((h) => [h.face, { param: h.param, agreed: h.agreed, shown: h.shown, perUnit: h.perUnit }]));
  if (shots) await page.screenshot({ path: `${shots}/handles-seat-light.png` });

  // the top follows the seat height; pulling it up 60 px raises the seat
  const seatTop0 = await top("seat"), cam0 = await page.evaluate(() => window.atelierTest.project([0, 0, 0]));
  const t = await drag("top", 60, { shot: shots && "handles-drag-light.png" });
  out.topDrag = { param: t.param, label: t.label, field: await value(t.param), seatTop0, seatTop: await top("seat"),
    draft: await page.evaluate(() => window.atelierDraft()), status: await page.locator("#live-status").innerText(),
    panelOpen: !(await page.locator("#live-body").isHidden()), labelAfter: await page.evaluate(() => window.atelierHandleLabel()),
    cameraStill: JSON.stringify(cam0) === JSON.stringify(await page.evaluate(() => window.atelierTest.project([0, 0, 0]))) };

  // Escape puts it back where the drag started
  const before = await value(t.param);
  const c = await drag("top", 80, { cancel: true });
  out.cancel = { during: c.field, before, after: await value(t.param) };
  await page.locator("#live-reset").click(); await settle();

  // the underside follows the seat thickness: pulling it down makes the seat thicker
  const b0 = await bottom("seat");
  const b = await drag("bottom", 40);
  out.bottomDrag = { param: b.param, label: b.label, field: await value(b.param), bottom0: b0, bottom: await bottom("seat") };

  // dark mode, mid-drag
  await page.evaluate(() => { document.documentElement.dataset.theme = "dark"; });
  if (shots) {
    const h = (await handles()).find((x) => x.face === "right");
    await page.mouse.move(h.x, h.y); await page.mouse.down();
    await page.mouse.move(h.x + h.u[0] * 30, h.y + h.u[1] * 30, { steps: 6 }); await settle();
    await page.screenshot({ path: `${shots}/handles-drag-dark.png` });
    await page.keyboard.press("Escape"); await page.mouse.up(); await settle();
  }
  await page.evaluate(() => { document.documentElement.dataset.theme = "light"; });

  // a leg: what each face follows is up to the probe
  await page.locator("[data-part=leg_1]").click();
  await waitHandles("leg_1");
  await page.waitForTimeout(300);
  out.leg = Object.fromEntries((await handles()).map((h) => [h.face, { param: h.param, perUnit: h.perUnit, agreed: h.agreed, shown: h.shown }]));
  out.legBehind = await page.evaluate(() => [...document.querySelectorAll(".grip")].filter((g) => g.style.display !== "none").map((g) => [g.dataset.face, g.classList.contains("behind")]));
  if (shots) await page.screenshot({ path: `${shots}/handles-leg-light.png` });

  // hidden while cutting
  await page.locator("#cut-btn").click(); await settle();
  out.cutHidden = (await handles()).every((h) => !h.shown) && await page.locator("#handles").isHidden();
  await page.locator("#cut-btn").click(); await settle();
  out.cutBack = (await handles()).some((h) => h.shown);

  // back to the seat, drag the bottom again and send: the record carries the drag
  await page.locator("[data-part=seat]").click();
  await waitHandles("seat");
  await page.waitForTimeout(800);       // the probe at the new settings
  const s = await drag("bottom", 40);
  out.sent = { field: await value(s.param) };
  await page.locator("#live-note").fill("Chunkier seat");
  await page.locator("#live-send").click();
  await page.locator("#thread .msg.you").first().waitFor({ timeout: 10000 });
  out.bubble = await page.locator("#thread .msg.you").first().innerText();
  await page.close();
} catch (e) {
  out.errors.push(String(e.stack || e));
} finally {
  await browser.close();
  console.log(JSON.stringify(out));
}
