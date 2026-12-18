"""Build a Blender file from Sculta's OBJ and GLB exports: quads, pivot origins, millimetre units.

Usage:
  blender -b --factory-startup --python-exit-code 1 --python make_blend.py -- \\
      exports/<model>/<model>.obj [--out exports/<model>/<model>.blend]

Sculta's GLB/.blend exports keep per-part origins but are all triangles. Its OBJ keeps quads and
n-gon caps (booleans with curved solids, e.g. a box minus a cylinder, come out triangulated even
there) but has no origins, materials, smoothing, vertex colours or UVs. This script takes the OBJ
geometry and adds back the rest from <model>.glb next to it:
  - geometry scaled 0.001 (the script must use units("mm"); Blender works in metres), scale 1,
  - each object's origin where the GLB has it, i.e. the script's pivot ("base", a hinge point...),
    with its position in Location; objects come in flat (no group parents) and unrotated,
  - each part's material (only the first, with a warning, if a part has several; vertex colours
    and UVs can't be carried over, so it warns about those too),
  - smooth shading on curved sides, sharp edges where faces meet at more than SMOOTH_ANGLE,
  - scene units metric, displayed in millimetres.
Without the GLB it warns, puts each origin at the part's bottom centre and uses plain materials.
It stops if the GLB's parts or vertices differ from the OBJ's (one file is from another build),
and warns if the two were written more than SKEW seconds apart (a pivot- or colour-only change
leaves the OBJ identical, so only the times can show it) or a GLB origin is outside its part.
An existing output .blend is first moved to .blend1, so a failed run never leaves an older
.blend looking fresh.
Prints one line per object so the result can be checked, then saves the .blend.
"""
import collections
import json
import math
import re
import struct
import sys
from pathlib import Path

import bmesh
import bpy
from mathutils import Matrix, Vector
from mathutils.kdtree import KDTree

SMOOTH_ANGLE = 35  # degrees, Sculta's default smooth(angle=35)
SAME = 1e-5  # m: how far OBJ and GLB vertices may differ and still be the same build
# s: an OBJ and GLB written further apart than this may be from different builds. A big model's
# GLB can take tens of seconds to write on a busy machine, so keep it generous.
SKEW = 60
BLENDER_SUFFIX = re.compile(r"\.\d{3,}$")  # the ".001" Blender adds when a name is taken
USAGE = ("usage: blender -b --factory-startup --python-exit-code 1 --python make_blend.py -- "
         "<model>.obj [--out <model>.blend]")


def parse_args():
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    out = None
    if "--out" in args:
        i = args.index("--out")
        if i + 1 >= len(args):
            raise SystemExit(USAGE)
        out = Path(args[i + 1])
        del args[i:i + 2]
    if len(args) != 1 or not args[0].endswith(".obj") or (out and out.suffix != ".blend"):
        raise SystemExit(USAGE)
    obj = Path(args[0]).absolute()  # not resolve(): a symlinked OBJ still pairs with its own GLB
    if not obj.exists():
        raise SystemExit(f"not found: {obj}")
    return obj, out.absolute() if out else obj.with_suffix(".blend")


def glb_unit(glb):
    """The unit Sculta built the model in, as recorded in the GLB's asset extras."""
    data = glb.read_bytes()
    try:
        gltf = json.loads(data[20:20 + struct.unpack("<I", data[12:16])[0]])
    except (struct.error, ValueError) as e:
        raise SystemExit(f"{glb.name} is not a valid GLB ({e}); re-export it") from None
    return gltf.get("asset", {}).get("extras", {}).get("sculta_unit")


def bounds(points):
    """(min corner, max corner) of a list of points."""
    return (Vector(tuple(min(p[i] for p in points) for i in range(3))),
            Vector(tuple(max(p[i] for p in points) for i in range(3))))


def farthest_miss(points, others):
    """The largest distance from any of `points` to the nearest of `others`."""
    tree = KDTree(len(others))
    for i, p in enumerate(others):
        tree.insert(p, i)
    tree.balance()
    return max(tree.find(p)[2] for p in points)


def read_glb(glb):
    """{part name: (origin, material, world vertices)} from the GLB export, in Blender metres.

    Blender's glTF importer converts the axes and follows group parents, so each origin is the
    part's world-space pivot. The GLB's own objects and meshes are removed afterwards, which
    frees their names for the OBJ's parts.
    """
    bpy.ops.import_scene.gltf(filepath=str(glb))
    bpy.context.view_layer.update()
    parts = {}
    for ob in bpy.data.objects:
        if ob.type != "MESH":
            continue
        # A group imported before its part can take the part's name (group "lid" holding part
        # "lid" leaves the part as "lid.001"). Sculta names can't contain ".", so drop it.
        name = BLENDER_SUFFIX.sub("", ob.name)
        if name in parts:
            raise SystemExit(f"{glb.name}: more than one part named {name!r}")
        if len(ob.data.materials) > 1:
            print(f"WARNING {name}: {len(ob.data.materials)} materials in {glb.name}, "
                  f"only the first ({ob.data.materials[0].name}) is kept")
        if ob.data.color_attributes or ob.data.uv_layers:
            print(f"WARNING {name}: vertex colours and UVs in {glb.name} aren't carried over; "
                  "give the GLB for this part")
        parts[name] = (ob.matrix_world.translation.copy(),
                       ob.data.materials[0] if ob.data.materials else None,
                       [ob.matrix_world @ v.co for v in ob.data.vertices])
    for ob in list(bpy.data.objects):  # parts and any group empties
        bpy.data.objects.remove(ob)
    for mesh in list(bpy.data.meshes):
        bpy.data.meshes.remove(mesh)
    return parts


def smooth_by_angle(mesh, degrees):
    bm = bmesh.new()
    bm.from_mesh(mesh)
    limit = math.radians(degrees)
    for face in bm.faces:
        face.smooth = True
    for edge in bm.edges:
        edge.smooth = edge.is_manifold and edge.calc_face_angle(math.pi) <= limit
    bm.to_mesh(mesh)
    bm.free()


def main():
    obj_path, out_path = parse_args()
    if out_path.exists():  # a failed run must not leave an older .blend looking fresh
        out_path.replace(out_path.with_suffix(".blend1"))  # Blender's own backup name
    bpy.ops.wm.read_factory_settings(use_empty=True)
    glb_path = obj_path.with_suffix(".glb")
    glb = None
    if glb_path.exists():
        unit = glb_unit(glb_path)
        if unit not in (None, "mm"):
            raise SystemExit(f'{glb_path.name} was built in {unit}: make_blend needs units("mm") '
                             "in the script")
        skew = abs(obj_path.stat().st_mtime - glb_path.stat().st_mtime)
        if skew > SKEW:
            print(f"WARNING {obj_path.name} and {glb_path.name} were written {skew:.0f} s apart: "
                  "if pivots or colours changed in between, re-export both with one sculta eval run")
        glb = read_glb(glb_path)
    else:
        print(f"WARNING {glb_path.name} not found: origins at each part's bottom centre, "
              "plain materials named after the parts, and the OBJ assumed to be in mm")

    # Sculta writes OBJ in its own Z-up axes, so import without axis conversion.
    bpy.ops.wm.obj_import(filepath=str(obj_path), global_scale=0.001,
                          forward_axis="Y", up_axis="Z", use_split_objects=True)
    objects = sorted((o for o in bpy.context.scene.objects if o.type == "MESH"), key=lambda o: o.name)
    if not objects:
        raise SystemExit(f"no mesh objects in {obj_path}")
    names = {ob.name for ob in objects}
    if glb is not None and set(glb) != names:
        raise SystemExit(f"{glb_path.name} and {obj_path.name} have different parts "
                         f"(only in GLB: {sorted(set(glb) - names)}, only in OBJ: {sorted(names - set(glb))}); "
                         "export both from one sculta eval run")

    source = {}
    for ob in objects:
        # Bake any import transform into the mesh, so local coordinates are world coordinates.
        ob.data.transform(ob.matrix_world)
        ob.matrix_world.identity()
        points = [v.co.copy() for v in ob.data.vertices]
        lo, hi = bounds(points)
        if glb is None:
            origin, material = Vector(((lo.x + hi.x) / 2, (lo.y + hi.y) / 2, lo.z)), None
            source[ob.name] = "bottom centre"
        else:
            origin, material, glb_points = glb[ob.name]
            # Coordinates are float32, so far from the origin allow a few rounding steps on top.
            tol = SAME + 4 * 2 ** -23 * max(abs(c) for p in points for c in p)
            miss = max(farthest_miss(points, glb_points), farthest_miss(glb_points, points))
            if miss > tol:
                raise SystemExit(f"{ob.name}: geometry differs between {glb_path.name} and "
                                 f"{obj_path.name} (by up to {miss * 1000:.3g} mm); "
                                 "export both from one sculta eval run")
            if any(not lo[i] - SAME <= origin[i] <= hi[i] + SAME for i in range(3)):
                print(f"WARNING {ob.name}: its origin in {glb_path.name} is outside the part "
                      "(an inst() instance, or no pivot in the script?)")
            source[ob.name] = "GLB"
        ob.data.transform(Matrix.Translation(-origin))
        ob.location = origin
        ob.data.name = ob.name
        smooth_by_angle(ob.data, SMOOTH_ANGLE)
        ob.data.materials.clear()
        ob.data.materials.append(material or bpy.data.materials.new(ob.name))

    units = bpy.context.scene.unit_settings
    units.system = "METRIC"
    units.scale_length = 1.0  # geometry is in metres; display it in mm
    units.length_unit = "MILLIMETERS"

    bpy.context.view_layer.update()
    mm = lambda v: "(" + ", ".join(f"{c * 1000:g}" for c in v) + ")"
    for ob in objects:
        sides = collections.Counter(len(p.vertices) for p in ob.data.polygons)
        print(f"  {ob.name}: location={mm(ob.location)} size={mm(ob.dimensions)} mm "
              f"faces={dict(sorted(sides.items()))} material={ob.data.materials[0].name} "
              f"origin={source[ob.name]}")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(out_path))
    print(f"saved {out_path}")


main()
