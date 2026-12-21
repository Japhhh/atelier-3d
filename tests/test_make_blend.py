"""make_blend.py must turn Sculta's OBJ + GLB into a .blend with quads, pivot origins and mm units.

Each .blend is opened again in a fresh Blender and compared with Sculta's own measurements and
with the GLB's origins read straight from the file (not through Blender's glTF importer).
Skipped when Blender isn't installed (set BLENDER=/path/to/blender to point at one).
Run: python3 -m unittest discover tests
"""
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAKE_BLEND = ROOT / "skill" / "scripts" / "make_blend.py"
SCRIPT = ROOT / "models" / "stool" / "stool.sculta"

sys.path.insert(0, str(ROOT / "skill" / "scripts"))
from check_spec import SCULTA, glb_origins  # noqa: E402  (GLB origins in mm, Z-up: the same axes as Blender)


def find_blender():
    for candidate in (os.environ.get("BLENDER"), shutil.which("blender"),
                      "/Applications/Blender.app/Contents/MacOS/Blender"):
        if candidate and Path(candidate).exists():
            return candidate
    return None


BLENDER = find_blender()

# A box whose lid is pivoted at a hinge: the right-hand end of its top back edge. The box sits off
# the world origin, and the hinge's x, y and z all differ from the lid's bottom centre, so an origin
# left at 0,0,0, put at the bottom centre, or read with swapped axes can't pass. The lid also sits
# in a group of the same name with its own pivot: its origin must come through the group parent,
# and Blender renaming the part "lid.001" on import (the group takes "lid" first) must not matter.
HINGED_BOX = """units("mm")
pivot("base")
box_x = 30
box_y = -20
box_width = 120
box_depth = 80
box_height = 40
lid_thickness = 10
base = box(box_width, box_depth, box_height, z0=0) | move(box_x, box_y, 0) | mat("base", color=(0.60, 0.60, 0.65))
lid = box(box_width, box_depth, lid_thickness, z0=box_height) | move(box_x, box_y, 0) | mat("lid", color=(0.30, 0.45, 0.70)) | pivot((box_x + box_width / 2, box_y + box_depth / 2, box_height + lid_thickness))
group("lid", ["lid"], pivot="base")
"""
HINGE = (90, 20, 50)  # mm: (30 + 120/2, -20 + 80/2, 40 + 10)
BOTTOM_CENTRE = {"base": (30, -20, 0), "lid": (30, -20, 40)}

# Runs inside Blender on the saved file and prints one JSON line describing it.
INSPECT = r"""
import bmesh, bpy, json, math
out = {"units": [bpy.context.scene.unit_settings.system, bpy.context.scene.unit_settings.scale_length,
                 bpy.context.scene.unit_settings.length_unit],
       "meshes": sorted(m.name for m in bpy.data.meshes), "objects": {}}
for ob in bpy.data.objects:
    if ob.type != "MESH":
        out["objects"][ob.name] = {"type": ob.type}
        continue
    world = [ob.matrix_world @ v.co for v in ob.data.vertices]
    bm = bmesh.new(); bm.from_mesh(ob.data)
    wrong_shading = sum(1 for e in bm.edges
                        if e.smooth != (e.calc_face_angle(math.pi) <= math.radians(35)))
    flat_faces = sum(1 for f in bm.faces if not f.smooth)
    bm.free()
    mat = ob.data.materials[0] if ob.data.materials else None
    bsdf = mat.node_tree.nodes.get("Principled BSDF") if mat and mat.use_nodes else None
    out["objects"][ob.name] = {
        "type": ob.type, "location": list(ob.location), "scale": list(ob.scale),
        "rotation": list(ob.rotation_euler),
        "world_min": [min(v[i] for v in world) for i in range(3)],
        "world_max": [max(v[i] for v in world) for i in range(3)],
        "sides": sorted(len(p.vertices) for p in ob.data.polygons),
        "wrong_shading": wrong_shading, "flat_faces": flat_faces,
        "materials": [m.name for m in ob.data.materials],
        "color": list(bsdf.inputs["Base Color"].default_value)[:3] if bsdf else None,
    }
print("INSPECT " + json.dumps(out))
"""


def sculta_export(script, out_dir, stem, formats=("obj", "glb")):
    """Build `script` into out_dir/<stem>.<format> in one Sculta run; returns its per-part JSON."""
    outs = ",".join(str(Path(out_dir) / f"{stem}.{f}") for f in formats)
    proc = subprocess.run([*SCULTA, "eval", "--json", "--scene", "--out", outs, str(script)],
                          capture_output=True, text=True, encoding="utf-8", timeout=300)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return json.loads(proc.stdout)["parts"]


def make_blend(obj, *args):
    return subprocess.run([BLENDER, "-b", "--factory-startup", "--python-exit-code", "1",
                           "--python", str(MAKE_BLEND), "--", str(obj), *args],
                          capture_output=True, text=True, encoding="utf-8", timeout=300)


def inspect_blend(blend):
    proc = subprocess.run([BLENDER, "-b", str(blend), "--factory-startup", "--python-exit-code", "1",
                           "--python-expr", INSPECT], capture_output=True, text=True, encoding="utf-8", timeout=300)
    line = next((l for l in proc.stdout.splitlines() if l.startswith("INSPECT ")), None)
    assert line, proc.stdout + proc.stderr
    return json.loads(line[len("INSPECT "):])


def read_glb_colors(glb):
    data = Path(glb).read_bytes()
    gltf = json.loads(data[20:20 + struct.unpack("<I", data[12:16])[0]])
    return {m["name"]: m["pbrMetallicRoughness"]["baseColorFactor"][:3] for m in gltf["materials"]}


class BlendTestCase(unittest.TestCase):
    def assertPointMM(self, got_m, want_mm, msg=None):
        """A Blender point in metres equals a point in mm, to 0.001 mm."""
        for got, want in zip(got_m, want_mm):
            self.assertAlmostEqual(got * 1000, want, places=3, msg=msg)

    def assertGeometryInPlace(self, info, parts):
        """Setting origins must not move any geometry: world bounds equal Sculta's."""
        for name, part in parts.items():
            with self.subTest(part=name):
                self.assertPointMM(info["objects"][name]["world_min"], part["bbox_min"])
                self.assertPointMM(info["objects"][name]["world_max"], part["bbox_max"])


@unittest.skipIf(BLENDER is None, "Blender not installed")
class StoolBlendTest(BlendTestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        tmp = Path(cls.tmp.name)
        cls.parts = sculta_export(SCRIPT, tmp, "stool")
        cls.glb_colors = read_glb_colors(tmp / "stool.glb")
        cls.glb_origins = glb_origins(tmp / "stool.glb", 1000)
        made = make_blend(tmp / "stool.obj")
        assert made.returncode == 0, made.stdout + made.stderr
        cls.make_output = made.stdout
        cls.blend_info = inspect_blend(tmp / "stool.blend")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_units_are_millimetres(self):
        self.assertEqual(self.blend_info["units"], ["METRIC", 1.0, "MILLIMETERS"])

    def test_one_object_per_part_and_nothing_else(self):
        self.assertEqual(sorted(self.blend_info["objects"]), sorted(self.parts))
        self.assertEqual(self.blend_info["meshes"], sorted(self.parts))  # no leftover GLB meshes

    def test_origin_at_bottom_centre_from_glb(self):
        # The stool uses pivot("base"), so the GLB origins are the bottom centres.
        for name, part in self.parts.items():
            ob = self.blend_info["objects"][name]
            lo, hi = part["bbox_min"], part["bbox_max"]
            with self.subTest(part=name):
                self.assertEqual(ob["scale"], [1.0, 1.0, 1.0])
                self.assertEqual(ob["rotation"], [0.0, 0.0, 0.0])
                self.assertPointMM(ob["location"], self.glb_origins[name])
                self.assertPointMM(ob["location"], [(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]])
                self.assertRegex(self.make_output, rf"{name}: location=.* origin=GLB")
        self.assertNotIn("WARNING", self.make_output)

    def test_geometry_in_place(self):
        self.assertGeometryInPlace(self.blend_info, self.parts)

    def test_quads_not_triangles(self):
        for name, part in self.parts.items():
            sides = self.blend_info["objects"][name]["sides"]
            with self.subTest(part=name):
                self.assertNotIn(3, sides)
                self.assertEqual(len(sides), part["faces"])  # Sculta's face count, not triangles

    def test_curved_sides_smooth_and_rims_sharp(self):
        for name, ob in self.blend_info["objects"].items():
            with self.subTest(part=name):
                self.assertEqual(ob["flat_faces"], 0)
                self.assertEqual(ob["wrong_shading"], 0)

    def test_materials_carried_over_from_glb(self):
        for name, ob in self.blend_info["objects"].items():
            with self.subTest(part=name):
                self.assertEqual(ob["materials"], [name])
                for got, want in zip(ob["color"], self.glb_colors[name]):
                    self.assertAlmostEqual(got, want, places=4)


@unittest.skipIf(BLENDER is None, "Blender not installed")
class HingeOriginTest(BlendTestCase):
    """A part pivoted at a hinge keeps that origin in the .blend; without the GLB it falls back."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        tmp = Path(cls.tmp.name)
        cls.script = tmp / "hinged_box.sculta"
        cls.script.write_text(HINGED_BOX, encoding="utf-8")
        cls.with_glb, without_glb = tmp / "with_glb", tmp / "without_glb"
        cls.with_glb.mkdir()
        without_glb.mkdir()
        cls.parts = sculta_export(cls.script, cls.with_glb, "hinged_box")
        shutil.copy(cls.with_glb / "hinged_box.obj", without_glb)
        cls.glb_origins = glb_origins(cls.with_glb / "hinged_box.glb", 1000)
        cls.made = make_blend(cls.with_glb / "hinged_box.obj")
        cls.fallback = make_blend(without_glb / "hinged_box.obj")
        cls.info = inspect_blend(cls.with_glb / "hinged_box.blend") if cls.made.returncode == 0 else None
        cls.fallback_info = (inspect_blend(without_glb / "hinged_box.blend")
                             if cls.fallback.returncode == 0 else None)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_glb_has_the_hinge(self):
        # Checks the fixture, not make_blend: Sculta put the lid's pivot where the script says.
        for got, want in zip(self.glb_origins["lid"], HINGE):
            self.assertAlmostEqual(got, want, places=3)

    def test_blend_origins_match_glb(self):
        self.assertEqual(self.made.returncode, 0, self.made.stdout + self.made.stderr)
        for name in self.parts:
            ob = self.info["objects"][name]
            with self.subTest(part=name):
                self.assertPointMM(ob["location"], self.glb_origins[name])
                self.assertEqual(ob["scale"], [1.0, 1.0, 1.0])
                self.assertEqual(ob["rotation"], [0.0, 0.0, 0.0])
                self.assertEqual(ob["materials"], [name])
        self.assertPointMM(self.info["objects"]["lid"]["location"], HINGE)
        self.assertPointMM(self.info["objects"]["base"]["location"], BOTTOM_CENTRE["base"])
        self.assertRegex(self.made.stdout, r"lid: location=\(90, 20, 50\) .* origin=GLB")

    def test_one_object_per_part_and_no_group_empties(self):
        self.assertEqual(self.made.returncode, 0, self.made.stdout + self.made.stderr)
        for info in (self.info, self.fallback_info):
            self.assertEqual(sorted(info["objects"]), sorted(self.parts))
            self.assertEqual({ob["type"] for ob in info["objects"].values()}, {"MESH"})

    def test_geometry_in_place(self):
        self.assertEqual(self.made.returncode, 0, self.made.stdout + self.made.stderr)
        self.assertGeometryInPlace(self.info, self.parts)

    def test_without_glb_falls_back_to_bottom_centre(self):
        self.assertEqual(self.fallback.returncode, 0, self.fallback.stdout + self.fallback.stderr)
        self.assertIn("WARNING hinged_box.glb not found", self.fallback.stdout)
        for name, want in BOTTOM_CENTRE.items():
            with self.subTest(part=name):
                self.assertPointMM(self.fallback_info["objects"][name]["location"], want)
                self.assertEqual(self.fallback_info["objects"][name]["materials"], [name])
                self.assertRegex(self.fallback.stdout, rf"{name}: location=.* origin=bottom centre")
        self.assertGeometryInPlace(self.fallback_info, self.parts)

    def assertStoppedAndOlderBlendKept(self, made, message, tmp):
        """A refused run exits 1, says why, and leaves no .blend: the older one is now .blend1."""
        self.assertEqual(made.returncode, 1, made.stdout + made.stderr)
        self.assertIn(message, made.stdout + made.stderr)
        self.assertFalse((tmp / "hinged_box.blend").exists())
        self.assertEqual((tmp / "hinged_box.blend1").read_text(encoding="utf-8"), "an older build")

    def test_files_from_another_build_stop(self):
        original = self.script.read_text(encoding="utf-8")
        with_knob = original + 'knob = box(10, 10, 5, z0=50) | mat("knob")\n'
        # A hole keeps every vertex of the plain lid and adds more, so only a check in both
        # directions (OBJ -> GLB and GLB -> OBJ) sees it, whichever file has the hole.
        with_hole = original.replace(
            '| mat("lid"', '| cut(cyl(5, 20, at=(box_x, box_y, 0), z0=box_height - 5)) | mat("lid"')
        cases = [  # (case, file exported from the changed script, what make_blend must say, script)
            ("lid 2 mm thicker", "glb", "geometry differs",
             original.replace("lid_thickness = 10", "lid_thickness = 12")),
            ("base 0.1 mm wider on one side", "glb", "geometry differs", original.replace(
                "box(box_width, box_depth, box_height, z0=0) | move(box_x, box_y, 0)",
                "box(box_width + 0.1, box_depth, box_height, z0=0) | move(box_x - 0.05, box_y, 0)")),
            ("lid filleted, same bounds", "glb", "geometry differs",
             original.replace('| mat("lid"', '| bevel(top_rim, 2) | mat("lid"')),
            ("GLB lid has a hole the OBJ lacks", "glb", "geometry differs", with_hole),
            ("OBJ lid has a hole the GLB lacks", "obj", "geometry differs", with_hole),
            ("GLB has an extra part", "glb", "different parts", with_knob),
            ("OBJ has an extra part", "obj", "different parts", with_knob),
        ]
        for case, changed_file, message, changed in cases:
            with self.subTest(case=case), tempfile.TemporaryDirectory() as tmp:
                tmp = Path(tmp)
                self.assertNotEqual(changed, original)
                (tmp / "changed.sculta").write_text(changed, encoding="utf-8")
                sculta_export(tmp / "changed.sculta", tmp, "hinged_box", formats=(changed_file,))
                other = "obj" if changed_file == "glb" else "glb"
                shutil.copy(self.with_glb / f"hinged_box.{other}", tmp)
                (tmp / "hinged_box.blend").write_text("an older build", encoding="utf-8")
                self.assertStoppedAndOlderBlendKept(make_blend(tmp / "hinged_box.obj"), message, tmp)

    def test_files_written_apart_warn(self):
        # A pivot- or colour-only change leaves the OBJ identical, so only the times can show it.
        warning = "WARNING hinged_box.obj and hinged_box.glb were written"
        for glb_age, warns in ((600, True), (-600, True), (30, False)):
            with self.subTest(glb_older_by=glb_age), tempfile.TemporaryDirectory() as tmp:
                tmp = Path(tmp)
                for ext in ("obj", "glb"):
                    shutil.copy(self.with_glb / f"hinged_box.{ext}", tmp)
                now = time.time()
                os.utime(tmp / "hinged_box.obj", (now, now))
                os.utime(tmp / "hinged_box.glb", (now - glb_age, now - glb_age))
                made = make_blend(tmp / "hinged_box.obj")
                self.assertEqual(made.returncode, 0, made.stdout + made.stderr)
                if warns:
                    self.assertIn(f"{warning} {abs(glb_age)} s apart", made.stdout)
                else:
                    self.assertNotIn(warning, made.stdout)

    def test_model_not_in_mm_stops(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "cm.sculta").write_text(HINGED_BOX.replace('units("mm")', 'units("cm")'), encoding="utf-8")
            sculta_export(tmp / "cm.sculta", tmp, "hinged_box")
            (tmp / "hinged_box.blend").write_text("an older build", encoding="utf-8")
            self.assertStoppedAndOlderBlendKept(make_blend(tmp / "hinged_box.obj"),
                                                'make_blend needs units("mm")', tmp)

    def test_corrupt_glb_stops(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            shutil.copy(self.with_glb / "hinged_box.obj", tmp)
            (tmp / "hinged_box.glb").write_bytes((self.with_glb / "hinged_box.glb").read_bytes()[:200])
            (tmp / "hinged_box.blend").write_text("an older build", encoding="utf-8")
            self.assertStoppedAndOlderBlendKept(make_blend(tmp / "hinged_box.obj"),
                                                "hinged_box.glb is not a valid GLB", tmp)

    def test_what_cant_be_carried_over_warns(self):
        # Vertex colours and UVs are only in the GLB; an inst() origin is its at= point, off the part.
        base_mat, lid_mat = '| mat("base", color=(0.60, 0.60, 0.65))', '| mat("lid", color=(0.30, 0.45, 0.70))'
        script = (HINGED_BOX
                  .replace(base_mat, base_mat + " | vcolor(low=(0.9, 0.1, 0.1), high=(0.1, 0.1, 0.9), axis=z)")
                  .replace(lid_mat, lid_mat + " | unwrap()")
                  + '_knob = cyl(4, 6, z0=50) | mat("knob")\ninst(_knob, at=[(0, 0, 0)], name="knob")\n')
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "warn.sculta").write_text(script, encoding="utf-8")
            sculta_export(tmp / "warn.sculta", tmp, "hinged_box")
            made = make_blend(tmp / "hinged_box.obj")
        self.assertEqual(made.returncode, 0, made.stdout + made.stderr)
        for part in ("base", "lid"):
            self.assertIn(f"WARNING {part}: vertex colours and UVs in hinged_box.glb aren't carried over",
                          made.stdout)
        self.assertIn("WARNING knob: its origin in hinged_box.glb is outside the part", made.stdout)
        self.assertNotRegex(made.stdout, r"WARNING (base|lid): its origin")

    def test_out_option(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            out = tmp / "new folder" / "custom.blend"
            made = make_blend(self.with_glb / "hinged_box.obj", "--out", str(out))
            self.assertEqual(made.returncode, 0, made.stdout + made.stderr)
            self.assertTrue(out.exists())
            self.assertIn(f"saved {out}", made.stdout)
            obj = tmp / "hinged_box.obj"
            shutil.copy(self.with_glb / "hinged_box.obj", obj)
            before = obj.read_bytes()
            refused = make_blend(obj, "--out", str(obj))  # would replace the input with a .blend
            self.assertEqual(refused.returncode, 1)
            self.assertIn("usage:", refused.stdout + refused.stderr)
            self.assertEqual(obj.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
