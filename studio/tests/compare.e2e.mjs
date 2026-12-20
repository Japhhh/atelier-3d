// Browser test for comparing a model with its photo (milestone M4). Run by tests/test_compare.py,
// which bundles a stool whose "photo" is a Sculta render and serves it; prints one JSON line.
// Usage: node compare.e2e.mjs <url of the bundle>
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
  out.photoEnabled = await page.locator("#photo-btn").isEnabled();

  // Side by side: the photo on the left half, a spot on it pointed at, a comment without a part.
  await page.locator("#photo-btn").click();
  await page.waitForTimeout(300);
  const img = await page.locator("#cmp-side-img").boundingBox();
  const stage = await page.locator("#stage").boundingBox();
  out.side = { photoRight: img.x + img.width - stage.x, half: stage.width / 2, title: await page.locator("#p-title").innerText(),
    segShown: await page.locator("#fb .seg").isVisible() };
  await page.mouse.click(img.x + img.width * 0.5, img.y + img.height * 0.25);
  out.side.label = await page.locator("#cmp-label").innerText();
  await page.locator("textarea[name=text]").fill("The seat looks thicker in the photo");
  await page.locator("#fb .primary").click();
  await page.waitForTimeout(200);
  out.side.pinAfterSend = await page.locator("#cmp-pin").isVisible();

  // Over the model: the photo's object box lands on the model's outline; it can be moved and lined up again.
  await page.locator("label[for=cm2]").click();
  await page.waitForTimeout(500);
  const fit = await page.evaluate(() => ({ s: window.atelierTest.screenBox(), r: window.atelierTest.overRect() }));
  out.over = { fit, opacity: await page.locator("#cmp-over").evaluate((e) => Number(e.style.opacity)) };
  await page.locator("#cut-btn").click();
  await page.waitForTimeout(400);
  out.over.withCut = await page.evaluate(() => ({ s: window.atelierTest.screenBox(), r: window.atelierTest.overRect() }));
  await page.locator("#cut-btn").click();
  await page.waitForTimeout(400);
  await page.locator("#cmp-move").click();
  const r0 = await page.locator("#cmp-over").boundingBox();
  await page.mouse.move(r0.x + r0.width / 2, r0.y + r0.height / 2);
  await page.mouse.down(); await page.mouse.move(r0.x + r0.width / 2 + 40, r0.y + r0.height / 2 + 25, { steps: 4 }); await page.mouse.up();
  out.over.moved = await page.evaluate(() => window.atelierTest.overRect());
  await page.locator("#cmp-fit").click();
  out.over.refit = await page.evaluate(() => window.atelierTest.overRect());
  // a part picked while comparing: the comment is a compare record on that part
  await page.locator("[data-part=seat]").click();
  out.over.segShown = await page.locator("#fb .seg").isVisible();
  out.over.kindLabel = await page.locator("label[for=k1]").innerText();
  await page.locator("textarea[name=text]").fill("Edge is rounder in the photo");
  await page.locator("#fb .primary").click();
  await page.waitForTimeout(200);

  // Off again: back to the normal view.
  await page.locator("#photo-btn").click();
  out.off = { sideShown: await page.locator("#cmp-side").isVisible(), barShown: await page.locator("#cmp-bar").isVisible(),
    title: await page.locator("#p-title").innerText(), kindLabel: await page.locator("label[for=k1]").innerText() };
  out.records = await page.evaluate(() => window.atelierOutbox());
  out.thread = (await page.locator("#thread").innerText()).split("\n").filter(Boolean);
  await page.close();
} catch (e) {
  out.errors.push(String(e));
} finally {
  await browser.close();
  console.log(JSON.stringify(out));
}
