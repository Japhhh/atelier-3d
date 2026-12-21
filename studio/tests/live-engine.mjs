// Node check of studio/viewer/live.js against the real Sculta engine (run by tests/test_live_edit.py).
// Usage: node live-engine.mjs <bundle dir>   — prints one JSON line.
import { readFileSync } from "node:fs";
import { loadSculta } from "sculta-3d";
import { override, problems, changedSizes } from "../viewer/live.js";

const dir = process.argv[2];
const M = JSON.parse(readFileSync(`${dir}/model.json`, "utf8"));
const src = readFileSync(`${dir}/${M.live.script}`, "utf8");
const engine = await loadSculta();
function build(params) {
  const s = engine.createSession();
  try {
    const t = performance.now(); const obs = s.eval(override(src, params), { strict: true }); const lint = s.lint();
    const glb = s.exportSceneBytes("glb");
    return { ok: obs.ok, problems: problems(M, obs.parts, lint), changed: changedSizes(M, obs.parts), glb: glb.length, ms: performance.now() - t };
  } catch (e) { return { error: String(e.message || e) }; } finally { s.free(); }
}
const out = { same: build({}), thicker: build({ leg_diameter: 32 }), huge: build({ leg_diameter: 200 }),
  lifted: build({ seat_height: 320 }), bad: build({ leg_diameter: -5 }) };
try { override(src, { nope: 1 }); out.missing = "no error"; } catch (e) { out.missing = e.message; }
out.lastWins = override("x = 2 # a\nx = 3 # b\n", { x: 7 });
out.fastest = Math.min(...Array.from({ length: 5 }, (_, i) => build({ leg_diameter: 30 + i }).ms));
console.log(JSON.stringify(out));
