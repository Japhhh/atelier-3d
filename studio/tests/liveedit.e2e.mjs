// Browser test for "Try sizes" (live edits, roadmap stage 4). Run by tests/test_live_edit.py,
// which starts the Studio server on a bundled stool; prints one JSON result line.
// Usage: node liveedit.e2e.mjs <url of the Studio server>
import { chromium } from "playwright-core";

const CHROME = process.env.CHROME || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const [url] = process.argv.slice(2);
const out = { errors: [] };
const browser = await chromium.launch({ executablePath: CHROME, args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"] });
const status = (p) => p.locator("#live-status").innerText();

try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  page.on("pageerror", (e) => out.errors.push(String(e)));
  page.on("console", (m) => { if (m.type() === "error") out.errors.push(m.text()); });
  await page.goto(url);
  await page.waitForFunction(() => window.atelierReady === true, null, { timeout: 30000 });
  await page.evaluate(() => localStorage.clear());
  out.bodyHidden = await page.locator("#live-body").isHidden();
  await page.locator("#live-toggle").click();
  await page.waitForFunction(() => document.querySelectorAll("#live .tag.agreed").length > 0, null, { timeout: 15000 });
  out.labels = await page.locator("#live .live-rows td:first-child").allInnerTexts();
  out.agreedRows = await page.locator("#live tr:has(.tag.agreed) td:first-child").allInnerTexts();
  out.sendDisabled = await page.locator("#live-send").isDisabled();

  const legs = async () => page.evaluate(() => window.atelierTest.legWidth());
  out.legBefore = await legs();
  await page.locator("[data-param=leg_diameter]").fill("200");
  await page.waitForFunction(() => document.querySelector("#live-status").textContent.includes("run into"), null, { timeout: 10000 });
  out.huge = await status(page);
  // the + button steps from what's typed
  await page.locator("[data-param=leg_diameter]").fill("35");
  await page.locator("[data-row=leg_diameter] [data-step='1']").click();
  await page.waitForFunction(() => document.querySelector("#live-status").textContent.includes("→ 36 mm"), null, { timeout: 10000 });
  out.ok = await status(page);
  out.draft = await page.evaluate(() => window.atelierDraft());
  out.legDraft = await legs();
  out.hint = await page.locator("#hint").innerText();

  await page.locator("#live-note").fill("A bit sturdier");
  await page.locator("#live-send").click();
  await page.locator("#thread .msg.you").first().waitFor({ timeout: 10000 });
  out.bubble = await page.locator("#thread .msg.you").first().innerText();

  await page.locator("#live-reset").click();
  await page.waitForTimeout(300);
  out.afterReset = { draft: await page.evaluate(() => window.atelierDraft()), leg: await legs(),
    value: await page.locator("[data-param=leg_diameter]").inputValue() };
  await page.close();
} catch (e) {
  out.errors.push(String(e));
} finally {
  await browser.close();
  console.log(JSON.stringify(out));
}
