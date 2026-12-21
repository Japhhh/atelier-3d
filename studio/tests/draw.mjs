// draw.js without a browser: a fake renderer and scene, and a clock we set. Prints one JSON line.
import { initDraw } from "../viewer/draw.js";
globalThis.performance ??= { now: () => 0 };
const I = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1];
function setup() {
  const mat = { version: 0, opacity: 1, side: 0, color: { getHex: () => 1 } };
  const mesh = { renderOrder: 0, castShadow: true, matrixWorld: { elements: [...I] }, geometry: { attributes: { position: { version: 0 } } }, material: mat };
  const scene = { updateMatrixWorld() {}, traverseVisible(f) { f(mesh); } };
  const camera = { updateMatrixWorld() {}, matrixWorld: { elements: [...I] }, projectionMatrix: { elements: [...I] } };
  const sun = { castShadow: true, shadow: { camera: { right: 1, far: 8 } } };
  const s = { mesh, mat, camera, sun, shadowRefresh: 0, slow: 0, uneven: 0 };
  const renderer = { shadowMap: {}, domElement: { addEventListener() {} },
    render() { if (this.shadowMap.needsUpdate) s.shadowRefresh++; this.shadowMap.needsUpdate = false; } };
  s.view = initDraw({ renderer, scene, camera, sun, onUneven: () => { s.uneven++; }, onSlow: () => { s.slow++; } });
  return s;
}
const turn = (s, gap, frames, from = 0) => { for (let i = 0; i < frames; i++) { s.camera.matrixWorld.elements[12] += 0.01; s.view.draw(false, from + i * gap); } };
const out = {};
let s = setup();
out.first = s.view.draw(false, 0); out.again = s.view.draw(false, 16);
s.camera.matrixWorld.elements[12] = 1; out.camera = s.view.draw(false, 32); out.refreshAfterCamera = s.shadowRefresh;
s.mat.opacity = 0.5; out.material = s.view.draw(false, 48); out.refreshAfterMaterial = s.shadowRefresh;
s.camera.matrixWorld.elements[12] += 1e-9; out.tiny = s.view.draw(false, 64);
s.view.again(); out.cleared = s.view.draw(false, 80);
s = setup(); turn(s, 16, 60); out.fast = [s.sun.castShadow, s.slow + s.uneven];
s = setup(); turn(s, 30, 60); out.uneven = [s.uneven, s.sun.castShadow, s.slow];
s = setup(); turn(s, 90, 40); out.slow = [s.sun.castShadow, s.slow]; out.redrawnAtSwitch = s.view.count() - 40;
s = setup(); for (let i = 0; i < 40; i++) { turn(s, 16, 1, i * 1000); s.view.draw(false, i * 1000 + 500); } out.nowAndThen = [s.sun.castShadow, s.slow];
console.log(JSON.stringify(out));
