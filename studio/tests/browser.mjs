// What the browser tests share: starting Chrome and opening Studio. Machines without a graphics chip
// (GitHub's) need seconds for one frame, so waits are for something to happen, with a generous limit.
// ATELIER_SLOW=6 makes the page's processor 6 times slower, to try that here.
import { chromium } from "playwright-core";

const CHROME = process.env.CHROME || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const LIMIT = Number(process.env.ATELIER_LIMIT || 120000);

// 3D is drawn by the processor, the same on every machine. The page around it isn't put through that
// slow path too (--disable-gpu-compositing), as on a real computer without a graphics chip: otherwise
// Chrome's own loading animation takes most of a small machine and Studio's server never gets a turn.
export const launch = () => chromium.launch({ executablePath: CHROME, args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--disable-gpu-compositing"] });

export const ready = (page) => page.waitForFunction(() => window.atelierReady === true);

export async function open(page, url, { guide = false } = {}) {
  if (!guide) await page.addInitScript(() => { try { localStorage.setItem("atelier.guide", "done"); } catch { /* not a page yet */ } });   // it has its own test
  page.setDefaultTimeout(LIMIT);
  if (process.env.ATELIER_SLOW) await (await page.context().newCDPSession(page)).send("Emulation.setCPUThrottlingRate", { rate: Number(process.env.ATELIER_SLOW) });
  const started = Date.now(), waiting = new Map(), took = [];
  page.on("request", (r) => waiting.set(r, Date.now()));
  const done = (r) => { if (waiting.has(r)) took.push([Date.now() - waiting.get(r), r.url()]); waiting.delete(r); };
  page.on("requestfinished", done); page.on("requestfailed", done);
  try {
    await page.goto(url); await ready(page);
  } catch (e) {                     // say what it was waiting for, not only that it waited
    const slow = took.sort((a, b) => b[0] - a[0]).slice(0, 5).map(([ms, u]) => `${ms} ms ${u}`);
    throw new Error(`${e.message}\nstill loading: ${[...waiting.keys()].map((r) => r.url()).join(", ") || "nothing"}\nslowest: ${slow.join("; ")}`);
  }
  console.error(`opened in ${Date.now() - started} ms`);
}

// a pause, then enough drawn frames for the page to have caught up (handles look behind parts every 6th)
export async function settle(page, ms = 0) {
  await page.waitForTimeout(ms);
  await page.evaluate(() => new Promise((r) => { let n = 8; const f = () => (n-- ? requestAnimationFrame(f) : r()); f(); }));
}
