"""Atelier without the internet: the bundle carries three.js with its licence and the page asks
nothing of any other computer; without `npm install` it falls back to the CDN; and Sculta runs from
studio/node_modules when that is exactly the pinned version.
The browser part needs node, studio/node_modules and Chrome. Run: python3 -m unittest discover tests
"""
import functools
import json
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "studio"))
sys.path.insert(0, str(ROOT / "skill" / "scripts"))
import bundle  # noqa: E402
import portable  # noqa: E402
from support import HAVE_BROWSER, HAVE_ENGINE, HAVE_NODE, last_json, remove_tree, run_node  # noqa: E402
from test_studio import copy_stool  # noqa: E402

E2E = ROOT / "studio" / "tests" / "offline.e2e.mjs"
HAVE_THREE = bundle.package_version(bundle.THREE_PKG) == bundle.THREE_VERSION
IMPORT = re.compile(r"""(?:^|[;}\s])(?:import|export)\s*(?:[\w*$\s{},]*?\bfrom\s*)?["']([^"'\s]+)["']|\bimport\(\s*["']([^"']+)["']""")


def import_map(out):
    html = (out / "index.html").read_text(encoding="utf-8")
    return json.loads(re.search(r'<script type="importmap">(.*?)</script>', html, re.S).group(1))["imports"]


def files(folder):
    return {p.relative_to(folder).as_posix(): p.stat().st_mtime_ns for p in folder.rglob("*") if p.is_file()}


@unittest.skipUnless(HAVE_NODE, "needs node")
class OfflineBundleTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.addClassCleanup(remove_tree, cls.tmp)
        cls.spec = copy_stool(cls.tmp / "models" / "stool")
        cls.out, _ = bundle.bundle(cls.spec, cls.tmp / "a")
        with mock.patch.object(bundle, "THREE_PKG", cls.tmp / "no" / "three"), \
             mock.patch.object(bundle, "SCULTA_PKG", cls.tmp / "no" / "sculta-3d"):
            cls.bare, cls.bare_data = bundle.bundle(cls.spec, cls.tmp / "b")

    def test_versions_agree(self):
        studio = json.loads((ROOT / "studio" / "package.json").read_text(encoding="utf-8"))["dependencies"]
        lock = json.loads((ROOT / "studio" / "package-lock.json").read_text(encoding="utf-8"))["packages"]
        for name, pinned in (("three", bundle.THREE_VERSION), ("sculta-3d", portable.SCULTA_VERSION)):
            self.assertEqual((studio[name], lock[f"node_modules/{name}"]["version"]), (pinned, pinned))
        skill = (ROOT / "skill" / "SKILL.md").read_text(encoding="utf-8")
        self.assertEqual(set(re.findall(r"sculta-3d@([\d.]+)", skill)), {portable.SCULTA_VERSION})

    @unittest.skipUnless(HAVE_THREE, "needs studio/node_modules/three")
    def test_every_import_is_in_the_bundle(self):
        imports, seen, todo = import_map(self.out), set(), [self.out / "viewer.js"]
        while todo:
            f = todo.pop()
            if f in seen:
                continue
            seen.add(f)
            self.assertTrue(f.is_file(), f)
            for a, b in IMPORT.findall(f.read_text(encoding="utf-8")):
                name = a or b
                if name.startswith("."):
                    todo.append((f.parent / name).resolve())
                else:
                    key = max((k for k in imports if name == k or k.endswith("/") and name.startswith(k)), key=len)
                    todo.append((self.out / (imports[key] + name[len(key):])).resolve())
        vendor = (self.out / "vendor" / "three").resolve()
        used = {f.relative_to(vendor).as_posix() for f in seen if vendor in f.parents}
        self.assertEqual(used | {"LICENSE"}, set(bundle.THREE_FILES))         # nothing missing, nothing extra

    @unittest.skipUnless(HAVE_THREE, "needs studio/node_modules/three")
    def test_three_comes_with_its_licence_and_source(self):
        vendor = self.out / "vendor" / "three"
        self.assertEqual((vendor / "LICENSE").read_bytes(), (bundle.THREE_PKG / "LICENSE").read_bytes())
        self.assertIn("MIT", (vendor / "LICENSE").read_text(encoding="utf-8"))
        source = (vendor / "SOURCE.txt").read_text(encoding="utf-8")
        self.assertIn(bundle.THREE_VERSION, source)
        self.assertIn("https://github.com/mrdoob/three.js", source)

    @unittest.skipUnless(HAVE_THREE, "needs studio/node_modules/three")
    def test_a_rebuild_leaves_unchanged_files_alone(self):
        before = files(self.out)
        bundle.bundle(self.spec, self.out)
        changed = {f for f, t in files(self.out).items() if before.get(f) != t}
        self.assertEqual({f for f in changed if not f.startswith("builds/")}, {"model.glb", "model.json"})

    def test_without_npm_install_three_comes_from_the_cdn(self):
        self.assertEqual(import_map(self.bare), {"three": bundle.THREE_CDN + "build/three.module.min.js",
                                                 "three/addons/": bundle.THREE_CDN + "examples/jsm/"})
        self.assertFalse((self.bare / "vendor").exists())
        self.assertIsNone(self.bare_data["live"])

    def test_another_three_version_is_not_used(self):
        pkg = self.tmp / "other" / "three"
        for f in bundle.THREE_FILES:
            (pkg / f).parent.mkdir(parents=True, exist_ok=True)
            (pkg / f).write_text("", encoding="utf-8")
        for version, used in (("0.171.0", False), (bundle.THREE_VERSION, True)):
            (pkg / "package.json").write_text(json.dumps({"version": version}), encoding="utf-8")
            with mock.patch.object(bundle, "THREE_PKG", pkg):
                self.assertEqual(bundle.add_three(self.tmp / "other" / version), used)

    @unittest.skipUnless(HAVE_BROWSER and HAVE_THREE and HAVE_ENGINE, "needs node, studio/node_modules and Chrome")
    def test_studio_works_with_no_internet(self):
        server = bundle.LocalServer(("127.0.0.1", 0), functools.partial(bundle.ViewerHandler, directory=str(self.tmp)))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            url = f"http://127.0.0.1:{server.server_address[1]}"
            proc = run_node(E2E, f"{url}/a/", f"{url}/b/", bundle.THREE_PKG, timeout=600)
        finally:
            server.shutdown()
            server.server_close()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        r = last_json(proc)
        self.assertEqual(r["errors"], [])
        self.assertEqual(r["asked"], [])                     # nothing outside this computer, even tried
        self.assertEqual((r["title"], r["picked"]), ("Low stool", "Seat"))
        self.assertIn("Cut at", r["cut"])
        self.assertTrue(r["reference"])
        self.assertAlmostEqual(r["legTried"], 36, delta=0.2)
        self.assertEqual(set(r["downloads"]), {"3mf", "step", "glb", "stl"})
        self.assertGreater(min(r["downloads"].values()), 1000)
        self.assertIn("refresh this page", r["lostHere"])
        self.assertNotIn("internet", r["lostHere"])
        self.assertEqual((r["cdn"]["picked"], r["cdn"]["trySizes"]), ("Seat", False))
        self.assertEqual(r["cdn"]["asked"], sorted(bundle.THREE_CDN + f for f in bundle.THREE_FILES if f != "LICENSE"))
        self.assertIn("Check your internet connection", r["cdnLost"])


@unittest.skipUnless(HAVE_NODE, "needs node")
class LocalScultaTest(unittest.TestCase):
    NPX = ["-y", "-p", f"sculta-3d@{portable.SCULTA_VERSION}", "sculta"]

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(remove_tree, self.tmp)

    def install(self, version, leave_out=()):
        package = self.tmp / "node_modules" / "sculta-3d"
        for f in ("bin/sculta.mjs", "wasm/sculta.wasm"):
            (package / f).parent.mkdir(parents=True, exist_ok=True)
            if f not in leave_out:
                (package / f).write_bytes(b"")
        (package / "package.json").write_text(version if version.startswith("{") else json.dumps({"version": version}),
                                              encoding="utf-8")
        return package

    def test_the_pinned_version_runs_with_node_itself(self):
        package = self.install(portable.SCULTA_VERSION)
        node, *rest = portable.sculta(self.tmp)
        self.assertEqual(rest, [str(package / "bin" / "sculta.mjs")])
        self.assertIn(Path(node).name.lower(), ("node", "node.exe"))          # never a .cmd

    def test_anything_else_runs_with_npx(self):
        def assert_npx():
            self.assertEqual(portable.sculta(self.tmp), [*portable.npx(), *self.NPX])
        assert_npx()                                                            # not installed
        for version, leave_out in (("0.4.6", ()), ("0.4.70", ()), ("{half a file", ()),
                                   (portable.SCULTA_VERSION, ("wasm/sculta.wasm",))):
            with self.subTest(version, leave_out=leave_out):
                shutil.rmtree(self.tmp / "node_modules", ignore_errors=True)
                self.install(version, leave_out)
                assert_npx()

    def test_a_skill_installed_on_its_own_uses_npx(self):
        shutil.copytree(ROOT / "skill", self.tmp / "skills" / "atelier", ignore=shutil.ignore_patterns("__pycache__"))
        proc = subprocess.run([sys.executable, "-c", "import check_spec, json; print(json.dumps(check_spec.SCULTA))"],
                              capture_output=True, text=True, encoding="utf-8", timeout=60,
                              cwd=self.tmp / "skills" / "atelier" / "scripts")
        self.assertEqual(json.loads(proc.stdout), [*portable.npx(), *self.NPX], proc.stderr)

    @unittest.skipUnless(HAVE_ENGINE, "needs studio/node_modules/sculta-3d")
    def test_both_run_and_build_the_same_model(self):
        script, built = ROOT / "models" / "stool" / "stool.sculta", []
        self.assertEqual(portable.sculta()[1:], [str(bundle.SCULTA_PKG / "bin" / "sculta.mjs")])
        for name, command in (("here", portable.sculta()), ("npx", portable.sculta(self.tmp))):
            glb = self.tmp / f"a & b {name}.glb"                                # & is what a .cmd would trip on
            proc = subprocess.run([*command, "eval", "--scene", "--out", str(glb), str(script)],
                                  capture_output=True, text=True, encoding="utf-8", timeout=600)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            built.append(glb.read_bytes())
        self.assertEqual(*built)


if __name__ == "__main__":
    unittest.main()
