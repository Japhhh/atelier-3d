// Browser test for one full feedback round through the Studio server (milestone M3).
// Run by tests/test_server.py, which starts the server and plays Claude (wait, reply, rebuild);
// this script plays the person in headless Chrome and prints one JSON result line.
// Usage: node loop.e2e.mjs <url of the Studio server>
import { chromium } from "playwright-core";

const CHROME = process.env.CHROME || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const [url] = process.argv.slice(2);
const out = { errors: [] };
const browser = await chromium.launch({ executablePath: CHROME, args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader"] });
const thread = (page) => page.locator("#thread").innerText();

try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  page.on("pageerror", (e) => out.errors.push(String(e)));
  await page.goto(url);
  await page.waitForFunction(() => window.atelierReady === true, null, { timeout: 30000 });
  await page.evaluate(() => localStorage.clear());
  await page.waitForFunction(() => document.querySelector("#conn-text").textContent === "Connected to Claude", null, { timeout: 10000 });
  out.connection = await page.locator("#conn-text").innerText();
  out.build = await page.evaluate(() => window.atelierTest.build());

  // The person asks for thicker legs on the Legs group.
  await page.locator("[data-group=legs]").click();
  await page.locator("label[for=k2]").click();
  await page.locator("select[name=param]").selectOption("diameter");
  await page.locator("input[name=to]").fill("32");
  await page.locator("textarea[name=text]").fill("The legs look a bit thin");
  await page.locator("#fb .primary").click();

  // Claude's question arrives with answer buttons.
  await page.locator("#thread .msg.them .pill").first().waitFor({ timeout: 30000 });
  out.youBubbles = await page.locator("#thread .msg.you").count();
  out.question = await page.locator("#thread .msg.them").last().innerText();
  out.pills = await page.locator("#thread .pill").allInnerTexts();
  out.outbox = await page.evaluate(() => window.atelierOutbox().length);

  // Yes: Claude rebuilds, and the page reloads by itself, showing what changed.
  const reloaded = page.waitForEvent("load", { timeout: 120000 });
  await page.locator("#thread .pill.main").click();
  await reloaded;
  await page.waitForFunction(() => window.atelierReady === true, null, { timeout: 30000 });
  await page.waitForFunction(() => document.querySelectorAll("#thread .notice").length > 0, null, { timeout: 10000 });
  out.after = {
    build: await page.evaluate(() => window.atelierTest.build()),
    ghosts: await page.evaluate(() => window.atelierTest.ghosts()),
    beforeOn: await page.locator("#ghost-btn").evaluate((b) => b.classList.contains("on")),
    check: await page.locator("#check-label").innerText(),
    thread: (await thread(page)).split("\n").filter(Boolean),
    pills: await page.locator("#thread .pill").count(),
    chose: await page.locator("#thread .chose").allInnerTexts(),
  };
  await page.waitForFunction(() => [...document.querySelectorAll("#thread .msg.them")].some((m) => m.textContent.startsWith("Done")), null, { timeout: 30000 });
  out.done = await page.locator("#thread .msg.them").last().innerText();
  await page.close();
} catch (e) {
  out.errors.push(String(e));
} finally {
  await browser.close();
  console.log(JSON.stringify(out));
}
