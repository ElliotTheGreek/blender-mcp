"""Run in an isolated Blender, never in the user's working scene."""

import json
import shutil
import sys
import tempfile
import uuid
from pathlib import Path

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "addon"))
from blender_agent.errors import AgentError
from blender_agent.runtime import Runtime

runtime = Runtime()
checks = []


def call(operation, **kwargs):
    return runtime.execute(operation, kwargs)


def check(label, condition):
    assert condition, label
    checks.append(label)


def rejected(code, operation, **kwargs):
    try:
        call(operation, **kwargs)
    except AgentError as exc:
        check(operation + ": " + code, exc.code == code)
    else:
        raise AssertionError(operation + " should reject " + code)


bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete(use_global=False)
call("object_create", primitive="cube", name="Specimen A")
call("object_create", primitive="cube", name="Specimen B")
call("object_transform", object="Specimen B", location=[4, 0, 0])
page = call("scene_hierarchy", limit=1)
check("hierarchy reports pagination", page["next_offset"] == 1 and not page["complete"])
call("collection_create", name="Synthetic group")
call("collection_assign", collection="Synthetic group", objects=["Specimen A"], exclusive=True)
check(
    "exclusive collection membership",
    [c.name for c in bpy.data.objects["Specimen A"].users_collection] == ["Synthetic group"],
)
call(
    "modifier_add",
    object="Specimen A",
    type="BEVEL",
    name="Edge treatment",
    settings={"width": 0.1, "segments": 2},
)
schema = call("modifier_inspect", object="Specimen A", modifier="Edge treatment")
check("live modifier schema", any(f["name"] == "width" for f in schema["fields"]))
rejected(
    "INVALID_PROPERTY",
    "modifier_update",
    object="Specimen A",
    modifier="Edge treatment",
    settings={"width": 0.2, "not_a_field": 3},
)
check(
    "invalid update leaves earlier fields untouched",
    abs(bpy.data.objects["Specimen A"].modifiers[0].width - 0.1) < 1e-6,
)
call("modifier_remove", object="Specimen A", modifier="Edge treatment")
verts = call("mesh_vertices_read", object="Specimen A")
call(
    "mesh_vertices_move",
    object="Specimen A",
    indices=[0],
    expected_revision=verts["revision"],
    offset=[0, 0, 0.1],
)
rejected(
    "STALE_MESH",
    "mesh_vertices_move",
    object="Specimen A",
    indices=[0],
    expected_revision=verts["revision"],
    offset=[0, 0, 0.1],
)
verts = call("mesh_vertices_read", object="Specimen A")
call(
    "mesh_vertices_move",
    object="Specimen A",
    indices=[0],
    expected_revision=verts["revision"],
    offset=[0, 0, -0.1],
)
fit = call("fit_check_pair", a="Specimen A", b="Specimen B", clearance_mm=1, unit_scale_mm=1)
check("separated solids pass clearance", fit["outcome"] == "clearance_satisfied")
check("exact cube clearance", abs(fit["surface_distance"]["upper_mm"] - 2) < 1e-5)
fit = call("fit_check_pair", a="Specimen A", b="Specimen B", clearance_mm=3, unit_scale_mm=1)
check("insufficient clearance", fit["outcome"] == "insufficient_clearance")
call("object_transform", object="Specimen B", location=[1, 0, 0])
fit = call("fit_check_pair", a="Specimen A", b="Specimen B", clearance_mm=0.1, unit_scale_mm=1)
check("crossing solids detected", fit["outcome"] == "surface_contact_or_intersection")
check("contact locations reported", bool(fit["contact_triangle_bounds_mm"]))
limited = call(
    "fit_check_pair", a="Specimen A", b="Specimen B", clearance_mm=0.1, unit_scale_mm=1, contact_limit=1
)
check(
    "contact report honors bound",
    len(limited["contact_triangle_bounds_mm"]) == 1 and limited["contact_bounds_truncated"],
)
complete = call(
    "fit_check_pair", a="Specimen A", b="Specimen B", clearance_mm=0.1, unit_scale_mm=1, contact_limit=10000
)
check(
    "complete contacts preserve pair count",
    len(complete["contact_triangle_bounds_mm"]) == complete["intersecting_triangle_pairs"]
    and not complete["contact_bounds_truncated"],
)
count_only = call(
    "fit_check_pair", a="Specimen A", b="Specimen B", clearance_mm=0.1, unit_scale_mm=1, contact_limit=0
)
check(
    "count-only preserves collision outcome",
    not count_only["contact_triangle_bounds_mm"]
    and count_only["outcome"] == fit["outcome"]
    and count_only["intersecting_triangle_pairs"] == fit["intersecting_triangle_pairs"],
)
call("object_transform", object="Specimen B", location=[0, 0, 0], scale=[0.25, 0.25, 0.25])
fit = call("fit_check_pair", a="Specimen A", b="Specimen B", clearance_mm=0.1, unit_scale_mm=1)
check("contained solid is material overlap", fit["outcome"] == "material_overlap")
call("object_create", primitive="cube", name="Cavity operand")
call("object_transform", object="Specimen A", scale=[3, 3, 3])
call("object_transform", object="Cavity operand", scale=[2, 2, 2])
call(
    "modifier_add",
    object="Specimen A",
    type="BOOLEAN",
    name="Cavity",
    settings={
        "operation": "DIFFERENCE",
        "object": {"id_type": "Object", "name": "Cavity operand"},
        "solver": "EXACT",
    },
)
fit = call("fit_check_pair", a="Specimen A", b="Specimen B", clearance_mm=0.5, unit_scale_mm=1)
check("Boolean cavity is free space, not bounds overlap", fit["outcome"] == "clearance_satisfied")
check("Boolean evaluated clearance", abs(fit["surface_distance"]["upper_mm"] - 1.75) < 1e-5)
summary = call(
    "assembly_inspect", groups={"user-defined role": {"collections": ["Synthetic group"]}}, unit_scale_mm=1
)
check("role names are input data", "user-defined role" in summary["groups"])
check(
    "Boolean dependency discovered",
    summary["groups"]["user-defined role"][0]["boolean_dependencies"][0]["object"] == "Cavity operand",
)
thickness = call("mesh_sample_thickness", object="Specimen A", unit_scale_mm=1, minimum_mm=1.1)
check(
    "wall thickness detects shell",
    thickness["thin_sample_count"] > 0 and not thickness["global_minimum_certified"],
)
call("object_create", primitive="plane", name="Open surface")
fit = call("fit_check_pair", a="Specimen A", b="Open surface", clearance_mm=0, unit_scale_mm=1)
check("open geometry not certified", fit["outcome"] != "clearance_satisfied")
before_scenes = len(bpy.data.scenes)
before_camera = bpy.context.scene.camera
before_engine = bpy.context.scene.render.engine
bpy.data.objects["Specimen A"].hide_render = True
preview = call("view_capture", views=["front", "perspective"], objects=["Specimen A"], resolution=256)
check(
    "two preview images exist",
    len(preview["images"]) == 2 and all(Path(i["path"]).is_file() for i in preview["images"]),
)
check("preview cleans temporary scene", len(bpy.data.scenes) == before_scenes)
loaded = bpy.data.images.load(preview["images"][0]["path"])
pixels = list(loaded.pixels)
check(
    "explicit hidden-render target is visible in preview",
    any(pixels[i] > 0.1 for i in range(0, len(pixels), 4)),
)
bpy.data.images.remove(loaded)
check("preview preserves target visibility", bpy.data.objects["Specimen A"].hide_render)
custom_view = call(
    "view_capture", views=[[1, -1, 0.5]], objects=["Specimen A"], resolution=128, projection="PERSP"
)
check(
    "custom perspective direction",
    custom_view["projection"] == "PERSP" and Path(custom_view["images"][0]["path"]).is_file(),
)
check(
    "preview preserves scene settings",
    bpy.context.scene.camera == before_camera and bpy.context.scene.render.engine == before_engine,
)
check("modifier types discovered", any(t["id"] == "BOOLEAN" for t in call("modifier_types")["types"]))
check(
    "operator search finds live operators",
    "mesh.subdivide" in call("operator_search", query="mesh.subdivide")["operators"],
)
check(
    "operator schema discovers properties",
    any(
        p["name"] == "number_cuts" for p in call("operator_describe", operator="mesh.subdivide")["properties"]
    ),
)
old_count = len(bpy.data.objects["Specimen B"].data.vertices)
call(
    "operator_run",
    operator="mesh.select_all",
    objects=["Specimen B"],
    mode="EDIT",
    properties={"action": "SELECT"},
)
call(
    "operator_run",
    operator="mesh.subdivide",
    objects=["Specimen B"],
    mode="EDIT",
    properties={"number_cuts": 1},
)
check("structured operator changes geometry", len(bpy.data.objects["Specimen B"].data.vertices) > old_count)
check("operator restores mode", bpy.context.mode == "OBJECT")
check("datablock stores discovered", any(s["kind"] == "scenes" for s in call("data_list")["stores"]))
unit_schema = call("data_inspect", kind="scenes", name=bpy.context.scene.name, path="unit_settings")
check("nested RNA schema", any(f["name"] == "scale_length" for f in unit_schema["fields"]))
call(
    "data_update", kind="scenes", name=bpy.context.scene.name, settings={"unit_settings.scale_length": 0.001}
)
check("nested RNA mutation", abs(bpy.context.scene.unit_settings.scale_length - 0.001) < 1e-7)
call("object_duplicate", object="Specimen B", name="Independent duplicate")
check(
    "duplicate owns independent mesh",
    bpy.data.objects["Specimen B"].data != bpy.data.objects["Independent duplicate"].data,
)
call("object_translate", object="Independent duplicate", delta_mm=[10, 0, 0], unit_scale_mm=1)
call("object_resize", object="Independent duplicate", dimensions_mm=[2, 3, 4], unit_scale_mm=1)
check(
    "physical dimension adjustment",
    all(abs(a - b) < 1e-6 for a, b in zip(bpy.data.objects["Independent duplicate"].dimensions, [2, 3, 4])),
)
call("collection_create", name="Parent group")
call("collection_reparent", collection="Synthetic group", parent="Parent group")
rejected("COLLECTION_CYCLE", "collection_reparent", collection="Parent group", parent="Synthetic group")
group = bpy.data.node_groups.new("Parameter test", "GeometryNodeTree")
socket = group.interface.new_socket(name="Dimension", in_out="INPUT", socket_type="NodeSocketFloat")
socket.default_value = 2
call(
    "modifier_add",
    object="Specimen B",
    type="NODES",
    name="Parametric test",
    settings={"node_group": {"id_type": "GeometryNodeTree", "name": group.name}},
)
inputs = call("modifier_node_inputs", object="Specimen B", modifier="Parametric test")
check("node inputs discovered", inputs["inputs"][0]["id"] == socket.identifier)
call(
    "modifier_node_inputs_update",
    object="Specimen B",
    modifier="Parametric test",
    values={socket.identifier: 3.5},
)
mod = bpy.data.objects["Specimen B"].modifiers["Parametric test"]
if getattr(mod, "properties", None) is not None:
    actual_input = getattr(mod.properties.inputs, socket.identifier).value
else:
    actual_input = mod[socket.identifier]
check("node input edited", abs(actual_input - 3.5) < 1e-6)
material = bpy.data.materials.new("Nested data test")
material.use_nodes = True
members = call("data_items", kind="materials", name=material.name, path="node_tree.nodes")
check("nested collection discovered", members["total"] >= 2)
node = next(n for n in material.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
socket_index = next(i for i, s in enumerate(node.inputs) if s.name == "Roughness")
node_path = "node_tree.nodes[" + json.dumps(node.name) + "].inputs[" + str(socket_index) + "]"
call("data_update", kind="materials", name=material.name, path=node_path, settings={"default_value": 0.25})
check("nested socket edited", abs(node.inputs[socket_index].default_value - 0.25) < 1e-6)
arm_data = bpy.data.armatures.new("Synthetic rig")
rig = bpy.data.objects.new("Synthetic rig", arm_data)
bpy.context.scene.collection.objects.link(rig)
bpy.context.view_layer.objects.active = rig
bpy.ops.object.mode_set(mode="EDIT")
for bone_name, head, tail in (("Root", (0, 0, 0), (0, 0, 1)), ("Tip", (0, 0, 1), (0, 2, 1))):
    edit_bone = arm_data.edit_bones.new(bone_name)
    edit_bone.head, edit_bone.tail = head, tail
arm_data.edit_bones["Tip"].parent = arm_data.edit_bones["Root"]
bpy.ops.object.mode_set(mode="OBJECT")
rig.location = (10, 0, 0)
rig.scale = (3, 3, 3)
bones = call("armature_bones", object="Synthetic rig", names=["Tip", "Absent"])
tip = bones["bones"][0]
check("bones are reported in world space", abs(tip["head"][0] - 10) < 1e-5 and abs(tip["head"][2] - 3) < 1e-5)
check("bone length includes object scale", abs(tip["length"] - 6) < 1e-5 and tip["parent"] == "Root")
check("missing bone names are reported", bones["missing"] == ["Absent"] and bones["total"] == 1)
rig.pose.bones["Root"].rotation_mode = "XYZ"
rig.pose.bones["Root"].rotation_euler = (0, 0, 1.5707963267948966)
posed = call("armature_bones", object="Synthetic rig", names=["Root", "Tip"], pose=True)["bones"]
moved = sum((a - b) ** 2 for a, b in zip(posed[1]["tail"], tip["tail"])) ** 0.5
joined = sum((a - b) ** 2 for a, b in zip(posed[1]["head"], posed[0]["tail"])) ** 0.5
check(
    "pose=true follows the current pose", moved > 1 and joined < 1e-4 and abs(posed[1]["length"] - 6) < 1e-4
)
paged = call("armature_bones", object="Synthetic rig", limit=1)
check("bones paginate", paged["next_offset"] == 1 and len(paged["bones"]) == 1)
rejected("NOT_AN_ARMATURE", "armature_bones", object="Specimen A")
bpy.context.scene.unit_settings.scale_length = 1.0  # importers scale by the scene unit scale
library = Path(tempfile.mkdtemp(prefix="agent-bulk-import-"))
(library / "alpha").mkdir()
(library / "beta").mkdir()
swatch = bpy.data.images.new("Synthetic swatch", 16, 16)
swatch.pixels = [((i // 4) % 7) / 7 for i in range(16 * 16 * 4)]
swatch.filepath_raw = str(library / "swatch.png")
swatch.file_format = "PNG"
swatch.save()
swatch_material = bpy.data.materials.new("Synthetic swatch material")
swatch_material.use_nodes = True
texture_node = swatch_material.node_tree.nodes.new("ShaderNodeTexImage")
texture_node.image = swatch
swatch_material.node_tree.links.new(
    texture_node.outputs["Color"],
    next(n for n in swatch_material.node_tree.nodes if n.type == "BSDF_PRINCIPLED").inputs["Base Color"],
)


def export_synthetic(relative_path, build):
    bpy.ops.object.select_all(action="DESELECT")
    made = build()
    for obj in made:
        if obj.type == "MESH":
            obj.data.materials.append(swatch_material)
        obj.select_set(True)
    bpy.ops.export_scene.gltf(filepath=str(library / relative_path), export_format="GLB", use_selection=True)
    for obj in made:
        bpy.data.objects.remove(obj, do_unlink=True)


def synthetic_box(name, size, location=(0, 0, 0)):
    bpy.ops.mesh.primitive_cube_add(size=size, location=location)
    bpy.context.object.name = name
    return bpy.context.object


def synthetic_pair():
    holder = bpy.data.objects.new("Synthetic holder", None)
    bpy.context.scene.collection.objects.link(holder)
    holder.location = (3, 3, 3)
    child = synthetic_box("Synthetic child", 1, (4, 3, 3))
    child.parent = holder
    child.matrix_parent_inverse = holder.matrix_world.inverted()
    return [holder, child]


export_synthetic("alpha/a_box.glb", lambda: [synthetic_box("Synthetic shape", 2)])
export_synthetic("alpha/b_pair.glb", synthetic_pair)
export_synthetic("beta/c_box.glb", lambda: [synthetic_box("Synthetic flat", 4)])
export_synthetic("root_box.glb", lambda: [synthetic_box("Synthetic shape", 1)])
(library / "beta" / "broken.glb").write_bytes(b"synthetic corrupt glb")
(library / "beta" / "notes.txt").write_text("not a model")
bpy.data.materials.remove(swatch_material)
bpy.data.images.remove(swatch)
images_before = set(bpy.data.images)


def world_box(names):
    points = []
    for obj_name in names:
        obj = bpy.data.objects[obj_name]
        for item in [obj] + list(obj.children_recursive):
            if item.type == "MESH":
                points += [item.matrix_world @ Vector(c) for c in item.bound_box]
    return [min(p[i] for p in points) for i in range(3)], [max(p[i] for p in points) for i in range(3)]


def box_centre_is(names, x, y, z_bottom):
    low, high = world_box(names)
    centre = ((low[0] + high[0]) / 2, (low[1] + high[1]) / 2)
    return abs(centre[0] - x) < 1e-4 and abs(centre[1] - y) < 1e-4 and abs(low[2] - z_bottom) < 1e-4


objects_before = len(bpy.data.objects)
rejected("INVALID_ARGUMENT", "asset_import_many")
rejected("UNSUPPORTED_FORMAT", "asset_import_many", paths=[str(library / "beta" / "notes.txt")])
rejected("INVALID_LAYOUT", "asset_import_many", directory=str(library), layout={"axis": "Z"})
rejected(
    "LISTING_CHANGED", "asset_import_many", directory=str(library), recursive=True, listing_token="stale"
)
rejected(
    "INVALID_ARGUMENT",
    "asset_import_many",
    paths=[str(library / "root_box.glb")],
    subcollection_by_folder=True,
)
check("rejected bulk imports change nothing", len(bpy.data.objects) == objects_before)
grid = {"origin": [100, 0, 5], "spacing": 10, "columns": 2, "axis": "X", "ground": True}
first = call(
    "asset_import_many",
    directory=str(library),
    pattern="*.glb",
    recursive=True,
    limit=4,
    collection="Bulk import test",
    subcollection_by_folder=True,
    layout=grid,
)
check(
    "bulk import lists recursively in a stable order",
    first["total"] == 5 and first["next_offset"] == 4 and first["unsupported_skipped"] == 0,
)
check(
    "corrupt file is reported and later files still import",
    first["failed"] == 1
    and first["failures"][0]["path"] == "beta/broken.glb"
    and first["failures"][0]["message"]
    and [f["path"] for f in first["files"]] == ["alpha/a_box.glb", "alpha/b_pair.glb", "beta/c_box.glb"],
)
second = call(
    "asset_import_many",
    directory=str(library),
    pattern="*.glb",
    recursive=True,
    offset=first["next_offset"],
    limit=4,
    collection="Bulk import test",
    subcollection_by_folder=True,
    layout=grid,
    listing_token=first["listing_token"],
)
check("chunking reaches the end", second["next_offset"] is None and second["imported"] == 1)
records = {f["path"]: f for f in first["files"] + second["files"]}
target = bpy.data.collections["Bulk import test"]
by_folder = {c.name: c for c in target.children}
check("one subcollection per source folder", sorted(by_folder) == ["alpha", "beta"])
check(
    "files land in their folder collection",
    all(n in by_folder["alpha"].objects for n in records["alpha/a_box.glb"]["roots"])
    and all(n in by_folder["beta"].objects for n in records["beta/c_box.glb"]["roots"])
    and all(n in target.objects for n in records["root_box.glb"]["roots"]),
)
check(
    "importer renames are returned as actual names",
    records["alpha/a_box.glb"]["roots"] != records["root_box.glb"]["roots"]
    and all(n in bpy.data.objects for r in records.values() for n in r["roots"]),
)
check(
    "parented file reports only its root and counts all objects",
    len(records["alpha/b_pair.glb"]["roots"]) == 1 and records["alpha/b_pair.glb"]["objects"] == 2,
)
check("triangle count is reported", records["alpha/a_box.glb"]["triangles"] == 12)
check(
    "grid cells use global listing indices",
    records["alpha/a_box.glb"]["cell"] == [0, 0]
    and records["beta/c_box.glb"]["cell"] == [1, 1]
    and records["root_box.glb"]["cell"] == [0, 2],
)
check(
    "each file is centred in its cell and grounded",
    box_centre_is(records["alpha/a_box.glb"]["roots"], 100, 0, 5)
    and box_centre_is(records["alpha/b_pair.glb"]["roots"], 110, 0, 5)
    and box_centre_is(records["beta/c_box.glb"]["roots"], 110, 10, 5)
    and box_centre_is(records["root_box.glb"]["roots"], 100, 20, 5),
)
imported_images = [i for i in bpy.data.images if i not in images_before]
check(
    "byte-identical embedded images merge to one",
    len(imported_images) == 1 and first["images_merged"] + second["images_merged"] == 3,
)
check(
    "materials point at the surviving image",
    all(
        n.image == imported_images[0]
        for m in bpy.data.materials
        if m.node_tree
        for n in m.node_tree.nodes
        if n.type == "TEX_IMAGE" and n.image is not None and n.image not in images_before
    ),
)
same = imported_images[0].copy()
other_space = imported_images[0].copy()
other_space.colorspace_settings.name = "Non-Color"
preview_dedupe = call("image_dedupe", dry_run=True)
check(
    "dedupe dry run reports without removing",
    [m["removed"] for m in preview_dedupe["merged"]] == [same.name] and same.name in bpy.data.images,
)
kept_space = other_space.name
call("image_dedupe")
check(
    "dedupe keeps images with a different colorspace",
    len([i for i in bpy.data.images if i not in images_before]) == 2 and kept_space in bpy.data.images,
)
auto = call(
    "asset_import_many",
    paths=[str(library / "alpha" / "a_box.glb"), str(library / "beta" / "c_box.glb")],
    collection="Bulk auto spacing",
    layout={"origin": [0, -50, 0], "ground": False},
)
auto_layout = auto["layout"]
check(
    "auto spacing comes from the largest footprint",
    auto_layout["spacing_source"].startswith("auto") and abs(auto_layout["spacing"] - 4.4) < 1e-4,
)
low, high = world_box(auto["files"][1]["roots"])
check(
    "second auto cell is one spacing along the axis; ground=false keeps height",
    abs((low[0] + high[0]) / 2 - 4.4) < 1e-4
    and abs((low[1] + high[1]) / 2 + 50) < 1e-4
    and abs(low[2] + 2) < 1e-4,
)
single = call("asset_import", path=str(library / "root_box.glb"))
check("single asset_import still reports its objects", len(single["objects"]) == 1)
shutil.rmtree(library, ignore_errors=True)
import blender_agent

blender_agent.register()
check("addon UI registers", hasattr(bpy.types, "AGENT_PT_panel"))
blender_agent.unregister()
output = ROOT / "artifacts"
output.mkdir(exist_ok=True)
checkpoint = output / ("checkpoint-" + uuid.uuid4().hex + ".blend")
active_file = bpy.data.filepath
call("project_save_copy", path=str(checkpoint))
check("checkpoint preserves active file", checkpoint.is_file() and bpy.data.filepath == active_file)
rejected("FILE_EXISTS", "project_save_copy", path=str(checkpoint))
(output / ("blender-checks-" + bpy.app.version_string.replace(" ", "-") + ".json")).write_text(
    json.dumps({"blender": bpy.app.version_string, "passed": checks, "preview": preview}, indent=2)
)
print("BLENDER_AGENT_CHECKS " + json.dumps({"passed": len(checks), "blender": bpy.app.version_string}))
