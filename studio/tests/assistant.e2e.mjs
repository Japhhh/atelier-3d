// The assistant's own name on the page (studio/viewer/assistant.js): named, unnamed, changing while the
// page is open, and replies kept from sessions before other assistants. Run by tests/test_assistants.py,
// which starts one Studio server for each case; this script is the person in headless Chrome and, through
// the real studio.py commands, the assistant too. Prints one JSON result line.
// Usage: node assistant.e2e.mjs '{"python": ..., "studio": <studio.py>, "long": <a 30-character name>,
//          "named" | "unnamed" | "changing": {"url": ..., "spec": <spec.yaml>}}'
import { execFile } from "node:child_process";
import { launch, open, ready, settle } from "./browser.mjs";

const args = JSON.parse(process.argv[2]);
const out = { errors: [] };
const browser = await launch();
const LARGE = { width: 1440, height: 1160 }, SMALL = { width: 1024, height: 700 };       // SMALL: a small laptop

// One studio.py command, as an assistant that isn't Claude Code would run it (3: wait timed out)
const env = { ...process.env }; delete env.CLAUDECODE;
const cli = (command, where, ...rest) => new Promise((done, fail) => execFile(args.python, [args.studio, command, where.spec, ...rest], { env },
  (e, stdout, stderr) => (e && e.code !== 3 ? fail(new Error(`studio.py ${command}: ${stdout}${stderr}`)) : done(stdout))));
const listen = (where, name) => cli("wait", where, "--timeout", "0.1", ...(name ? ["--as", name] : []));

const text = (page, selector) => page.locator(selector).innerText();
const says = (page, selector, what) => page.waitForFunction(([s, w]) => document.querySelector(s)?.textContent.includes(w), [selector, what]);
const replied = (page, n) => page.waitForFunction((k) => document.querySelectorAll("#thread .msg.them:not(#typing)").length === k, n);
// who said each thing, as the thread shows it
const thread = (page) => page.evaluate(() => [...document.querySelectorAll("#thread .msg:not(#typing, .queued)")].map((m) => [m.previousElementSibling.textContent, m.firstChild.textContent]));
const shot = (page, name, selector) => process.env.SHOTS && (selector ? page.locator(selector) : page).screenshot({ path: `${process.env.SHOTS}/assistant-${name}.png` });

// Every piece of text on the page, hidden or not, and every tooltip, label and placeholder
const words = (page) => page.evaluate(() => {
  const all = [document.title], walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walk.nextNode()) if (!walk.currentNode.parentElement.closest("script, style")) all.push(walk.currentNode.data);
  for (const e of document.querySelectorAll("*")) for (const a of ["title", "aria-label", "placeholder", "alt"]) if (e.hasAttribute(a)) all.push(e.getAttribute(a));
  return [...new Set(all.map((t) => t.replace(/\s+/g, " ").trim()).filter(Boolean))];
});
// Text that's cut off, runs over what's beside it, or takes two lines where there's room for one
// (once arrows have finished turning: halfway round, one sticks out of its row for a moment)
const misfits = (page) => page.evaluate(async () => {
  await Promise.allSettled(document.getAnimations().filter((a) => a instanceof CSSTransition).map((a) => a.finished));
  const bad = [], box = (e) => e.getBoundingClientRect(), panel = box(document.querySelector(".inspector"));
  // (a parts list row holds two texts; a very long name in the title bar, and the hint in a small window, may end in "...")
  for (const e of document.querySelectorAll("button:not(.row), .seg label, #conn-text, #round-label, .who, #p-helper, #note, #outbox-note, .q-state, #hint, #guide b, #guide p, .msg")) {
    if (!e.checkVisibility({ visibilityProperty: true }) || !e.textContent.trim()) continue;
    const range = document.createRange(); range.selectNodeContents(e);
    const lines = new Set([...range.getClientRects()].filter((r) => r.width).map((r) => Math.round(r.bottom / 6))).size, b = box(e), t = range.getBoundingClientRect(), what = e.textContent.trim(), shortened = getComputedStyle(e).textOverflow === "ellipsis" && (e.id === "conn-text" ? what.length > 30 : innerWidth < 1300);
    if (e.matches("button, label, #conn-text, .who, #hint") && !e.matches(".live-head") && lines > 1) bad.push(`two lines: ${what}`);
    if (!shortened && (e.scrollWidth > e.clientWidth + 1 && e.clientWidth || t.right > b.right + 1 || t.left < b.left - 1 || e.matches("button") && t.height > b.height + 1)) bad.push(`cut off: ${what}`);
    if (e.closest(".inspector") && (b.right > panel.right + 1 || b.left < panel.left - 1)) bad.push(`outside the inspector: ${what}`);
    if (b.right > innerWidth + 1 || b.left < -1) bad.push(`outside the window: ${what}`);
  }
  const title = document.createRange(); title.selectNodeContents(document.querySelector("#check-label"));
  if (title.getBoundingClientRect().right > box(document.querySelector(".titlebar .right").firstElementChild).left) bad.push("the title bar's buttons run over the model's title");
  return bad;
});

async function visit(where, options) {
  const page = await (await browser.newContext({ viewport: LARGE })).newPage();
  page.on("pageerror", (e) => out.errors.push(String(e)));
  await open(page, where.url, options);
  return page;
}

// Try a thicker leg, a size that's been agreed, so that everything about the assistant is on screen
async function tryLegs(page) {
  await page.locator("#live-toggle").click();
  await page.locator("[data-param=leg_diameter]").fill("32");
  await says(page, "#live-status", "→ 32 mm");
}
async function changeLegs(page) {
  await page.locator("[data-group=legs]").click();
  await page.locator("label[for=k2]").click();
  await page.locator("select[name=param]").selectOption("diameter");
}

// One session from the first-run guide to the closing page, with an assistant called `name` (or nothing)
async function session(where, name, shots) {
  const seen = new Set(), look = async () => { for (const w of await words(page)) seen.add(w); };
  const r = { guide: {} }, page = await visit(where, { guide: true });
  const card = async () => [await text(page, "#guide-title"), await text(page, "#guide-text")];
  r.away = [await text(page, "#conn-text"), await page.locator("#conn").getAttribute("title"), await text(page, "#outbox-note")];
  await look();
  for (let n = 0; n < 3; n++) { await page.locator("#guide-next").click(); await look(); }
  r.guide.away = await card(); await look();
  await listen(where, name);                                    // it's back: the card says so by itself
  await says(page, "#conn-text", "Connected");
  r.connected = [await text(page, "#conn-text"), await page.locator("#conn").getAttribute("title"), await text(page, "#outbox-note")];
  r.guide.connected = await card(); await look();
  await page.locator("#guide-back").click();
  r.guide.send = await card();
  await page.locator("#guide-x").click();

  await page.locator("[data-part=seat]").click();
  r.add = await text(page, "#fb .primary"); r.nothing = await text(page, "#send-all");
  await look();
  await changeLegs(page);
  r.agreed = await text(page, "#note");
  await tryLegs(page);
  r.ask = await text(page, "#live-send"); r.tried = await text(page, "#live-status .note"); r.hint = await text(page, "#hint");
  await look();
  await shot(page, `${shots}-inspector`, ".inspector"); await shot(page, `${shots}-page`);
  r.misfits = await misfits(page);
  await page.setViewportSize(SMALL); await settle(page);
  r.misfitsSmall = await misfits(page); await shot(page, `${shots}-small`);
  await page.setViewportSize(LARGE);
  await page.locator("#live-send").click();
  r.send = await text(page, "#send-all"); await look(); await shot(page, `${shots}-queue`);
  r.misfitsQueue = await misfits(page);
  await page.locator("#send-all").click();
  await page.locator("#thread .msg.you:not(.queued)").waitFor();
  await listen(where, name);                                    // reads it, and says it's reading
  await page.locator("#typing").waitFor();
  r.typing = await text(page, "#typing-who"); await look();
  await cli("reply", where, "Shall I make the legs 32 mm?", "--ask");
  await replied(page, 1);
  r.thread = await thread(page);
  await page.locator("#end-btn").click();
  r.notes = await page.locator("#end-notes li").allInnerTexts();
  await look(); await shot(page, `${shots}-reply`);
  await page.locator("#end-yes").click();
  await page.locator("#ended").waitFor();
  r.ended = await text(page, "#ended"); await look();
  await shot(page, `${shots}-ended`);
  await page.context().close();
  return { ...r, words: [...seen] };
}

// Replies from before other assistants, then Codex, then another one taking over with the page open
async function changing(where) {
  const page = await visit(where), r = {};
  await page.evaluate(() => { window.samePage = true; });
  await replied(page, 1);
  r.old = await thread(page);
  r.unnamed = await text(page, "#conn-text");
  await cli("reply", where, "Hello from nobody in particular");
  await replied(page, 2);
  await listen(where, "Codex");
  await says(page, "#conn-text", "Codex");
  await cli("reply", where, "Hello from the first");
  await replied(page, 3);
  await changeLegs(page);
  await page.locator("#fb textarea").fill("sturdier"); await page.locator("input[name=to]").fill("32"); await page.locator("#fb .primary").click();
  await changeLegs(page);
  await tryLegs(page);
  const places = async () => ({ connection: await text(page, "#conn-text"), tooltip: await page.locator("#conn").getAttribute("title"), below: await text(page, "#outbox-note"),
    send: await text(page, "#send-all") });
  const kept = async () => ({ note: await text(page, "#note"), tried: await text(page, "#live-status .note"), hint: await text(page, "#hint"), guide: await text(page, "#guide-text") });
  await page.locator("#guide-btn").click(); await page.locator("#guide-next").click(); await page.locator("#guide-next").click();
  r.before = { ...await places(), ...await kept() };
  await listen(where, args.long);
  await says(page, "#conn-text", args.long);
  r.after = await places(); r.afterOpen = await kept();
  await page.locator("#guide-x").click();
  await cli("reply", where, "Hello from the second");
  await replied(page, 4);
  r.thread = await thread(page);
  await shot(page, "long-inspector", ".inspector"); await shot(page, "long-page");
  r.misfits = await misfits(page);
  r.samePage = await page.evaluate(() => window.samePage === true);
  await page.reload(); await ready(page); await replied(page, 4);
  r.reloaded = await thread(page);
  await page.setViewportSize(SMALL);
  await settle(page);
  r.misfitsSmall = await misfits(page);
  await shot(page, "long-small");
  await page.context().close();
  return r;
}

try {
  [out.named, out.unnamed, out.changing] = await Promise.all([session(args.named, "Codex", "named"), session(args.unnamed, null, "unnamed"), changing(args.changing)]);
} catch (e) {
  out.errors.push(e.stack || String(e));        // which wait gave up
} finally {
  await browser.close();
  console.log(JSON.stringify(out));
}
