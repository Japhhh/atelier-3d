// Draw only when the picture would change. Studio used to redraw the whole scene, soft shadows
// included, on every frame even with nobody touching it: heat and lag on a laptop without a strong
// graphics chip. Each frame now compares what's about to be drawn with what was drawn last, so
// nothing that changes the scene has to remember to ask for a redraw.
const UNEVEN = 21, SLOW = 50, RUN = 15;   // ms between frames (48 and 20 a second), over this many in a row
const NEAR = 1e-7;                        // smaller moves can't be seen (the end of a damped turn)
const same = (a, b) => a === b || (typeof a === "number" && typeof b === "number" && Math.abs(a - b) < NEAR);
const changed = (a, b) => a.length !== b.length || a.some((v, i) => !same(v, b[i]));

function describe(scene, sun) {
  const out = [sun.shadow.camera.right, sun.shadow.camera.far];
  scene.traverseVisible((o) => {
    out.push(o, o.renderOrder, ...o.matrixWorld.elements);
    if (!o.geometry) return;
    out.push(o.geometry, o.castShadow, o.geometry.attributes.position?.version);
    for (const m of Array.isArray(o.material) ? o.material : [o.material]) {
      out.push(m, m.version, m.opacity, m.side, m.color?.getHex(), m.emissive?.getHex());
      for (const p of m.clippingPlanes ?? []) out.push(p.normal.x, p.normal.y, p.normal.z, p.constant);
    }
  });
  return out;
}

// When turning the model isn't smooth, onUneven() is called once (viewer.js drops the frosted glass);
// if it's still slow after that, shadows go and onSlow() is called once.
export function initDraw({ renderer, scene, camera, sun, onUneven = () => {}, onSlow = () => {} }) {
  let lastScene = [], lastView = [], force = true, drawn = 0, lastAt = null, gaps = [], uneven = false;
  function pace(now) {                    // only frames drawn one straight after another say anything
    if (!sun.castShadow) return;
    if (lastAt !== null) gaps.push(now - lastAt);
    lastAt = now;
    if (gaps.length < RUN) return;
    const middle = [...gaps].sort((a, b) => a - b)[RUN >> 1]; gaps = [];
    if (middle > UNEVEN && !uneven) { uneven = true; onUneven(); return; }
    if (middle > SLOW) { sun.castShadow = false; force = true; onSlow(); }
  }
  const rest = () => { lastAt = null; gaps = []; };
  renderer.shadowMap.autoUpdate = false;  // shadows don't depend on where you look from
  renderer.domElement.addEventListener("webglcontextrestored", () => { force = true; });
  function draw(always = false, now = performance.now()) {
    scene.updateMatrixWorld(); camera.updateMatrixWorld();
    const s = describe(scene, sun), v = [...camera.matrixWorld.elements, ...camera.projectionMatrix.elements];
    const sceneChanged = force || changed(s, lastScene);
    if (!always && !sceneChanged && !changed(v, lastView)) { rest(); return false; }
    if (sceneChanged) renderer.shadowMap.needsUpdate = true;
    renderer.render(scene, camera);
    lastScene = s; lastView = v; force = false; drawn++; 
    if (!always) { pace(now); if (force) draw(true); }     // the switch clears the canvas: don't show it empty
    return true;
  }
  return { draw, again: () => { force = true; }, count: () => drawn, rest };   // again(): the canvas was cleared
}
