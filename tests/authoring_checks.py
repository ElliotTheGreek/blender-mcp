"""Authoring tools (mesh data, empties, custom properties, materials, UVs, libraries, lit renders).

Run in an isolated Blender, never in the user's working scene:
blender --background --factory-startup --python-exit-code 1 --python tests/authoring_checks.py
"""

import json
import math
import shutil
import sys
import tempfile
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "addon"))
from blender_agent.errors import AgentError
from blender_agent.runtime import Runtime

runtime = Runtime()
checks = []
work = Path(tempfile.mkdtemp(prefix="blender-agent-authoring-"))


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
call("collection_create", name="Synthetic parts")

# ---- mesh_create: a ring band (open cylinder) and a disc fan ----
segments, radius, half = 24, 0.5, 0.1
band_v, band_f = [], []
for i in range(segments):
    a = math.tau * i / segments
    band_v += [
        [radius * math.cos(a), -half, radius * math.sin(a)],
        [radius * math.cos(a), half, radius * math.sin(a)],
    ]
for i in range(segments):
    j = (i + 1) % segments
    band_f.append([2 * i, 2 * j, 2 * j + 1, 2 * i + 1])
made = call("mesh_create", name="Synthetic band", vertices=band_v, faces=band_f, collection="Synthetic parts")
check("mesh_create makes faces", made["faces"] == segments and made["collection"] == "Synthetic parts")
disc_v = [[0, -half, 0]] + [
    [radius * math.cos(math.tau * i / segments), -half, radius * math.sin(math.tau * i / segments)]
    for i in range(segments)
]
disc_f = [[0, 1 + (i + 1) % segments, 1 + i] for i in range(segments)]
call("mesh_create", name="Synthetic disc", vertices=disc_v, faces=disc_f, smooth=True)
check("smooth shading applied", all(p.use_smooth for p in bpy.data.objects["Synthetic disc"].data.polygons))
profile = call(
    "mesh_create",
    name="Synthetic profile",
    vertices=[[0.1, 0, 0], [0.2, 0, 0.1], [0.1, 0, 0.2]],
    edges=[[0, 1], [1, 2]],
)
check("edge-only profile", profile["edges"] == 2 and profile["faces"] == 0)
rejected("NAME_CONFLICT", "mesh_create", name="Synthetic band", vertices=[[0, 0, 0]])
rejected(
    "INVALID_TOPOLOGY", "mesh_create", name="Bad face", vertices=[[0, 0, 0], [1, 0, 0]], faces=[[0, 1, 5]]
)
rejected(
    "INVALID_TOPOLOGY",
    "mesh_create",
    name="Repeated index",
    vertices=[[0, 0, 0], [1, 0, 0], [0, 1, 0]],
    faces=[[0, 1, 1]],
)

# ---- empties, parenting ----
call("object_create_empty", name="Synthetic root", collection="Synthetic parts", location=[2, 0, 0])
call("object_create_empty", name="Synthetic level", parent="Synthetic root", display="CUBE", size=0.2)
check("empty is parented", bpy.data.objects["Synthetic level"].parent.name == "Synthetic root")
before = bpy.data.objects["Synthetic band"].matrix_world.translation.copy()
call("object_parent", objects=["Synthetic band", "Synthetic disc"], parent="Synthetic level")
band = bpy.data.objects["Synthetic band"]
check("parenting keeps world placement", (band.matrix_world.translation - before).length < 1e-6)
check("parent inverse is identity", band.matrix_parent_inverse == band.matrix_parent_inverse.Identity(4))
rejected("PARENT_CYCLE", "object_parent", objects=["Synthetic root"], parent="Synthetic band")
call("object_parent", objects=["Synthetic disc"])
check("parent cleared", bpy.data.objects["Synthetic disc"].parent is None)
call("object_parent", objects=["Synthetic disc"], parent="Synthetic level")

# ---- custom properties ----
props = call(
    "custom_properties_set",
    kind="objects",
    name="Synthetic root",
    properties={"ref_w": 1.0, "band": [-0.25, 0.25], "label": "demo", "flag": True},
)
check(
    "custom properties set",
    props["custom_properties"]["band"] == [-0.25, 0.25]
    and bpy.data.objects["Synthetic root"]["ref_w"] == 1.0,
)
call("custom_properties_set", kind="objects", name="Synthetic root", properties={"label": None})
check("custom property deleted", "label" not in bpy.data.objects["Synthetic root"])
rejected(
    "INVALID_KEY", "custom_properties_set", kind="objects", name="Synthetic root", properties={"_hidden": 1}
)
rejected(
    "INVALID_VALUE",
    "custom_properties_set",
    kind="objects",
    name="Synthetic root",
    properties={"mixed": [1, "a"]},
)

# ---- images and node graphs ----
grey = bpy.data.images.new("synthetic_grey", 8, 8)
grey.pixels = [0.5, 0.5, 0.5, 1.0] * 64
grey_path = work / "grey.png"
grey.filepath_raw = str(grey_path)
grey.file_format = "PNG"
grey.save()
bpy.data.images.remove(grey)
loaded = call("image_load", path=str(grey_path), name="lib grey", colorspace="Non-Color")
check("image loads with colour space", loaded["colorspace"] == "Non-Color" and loaded["size"] == [8, 8])
again = call("image_load", path=str(grey_path), colorspace="Non-Color")
check("same file and colour space is reused", again["reused"] and again["name"] == "lib grey")
other = call("image_load", path=str(grey_path), colorspace="sRGB")
check("another colour space loads a second image", not other["reused"])
rejected("INVALID_COLORSPACE", "image_load", path=str(grey_path), colorspace="Not a space")
rejected("FILE_NOT_FOUND", "image_load", path=str(work / "missing.png"))

group = call(
    "node_tree_build",
    target="NODE_GROUP",
    name="lib synthetic",
    tree_type="ShaderNodeTree",
    interface=[
        {"name": "Tint", "in_out": "INPUT", "socket_type": "NodeSocketColor", "default": [0.8, 0.2, 0.1]},
        {"name": "Scale", "in_out": "INPUT", "socket_type": "NodeSocketFloat", "default": 2.0, "min": 0.0},
        {"name": "BSDF", "in_out": "OUTPUT", "socket_type": "NodeSocketShader"},
    ],
    nodes=[
        {"name": "In", "type": "NodeGroupInput", "location": [-600, 0]},
        {"name": "Out", "type": "NodeGroupOutput", "location": [400, 0]},
        {"name": "UV", "type": "ShaderNodeTexCoord", "location": [-600, -200]},
        {"name": "Tiling", "type": "ShaderNodeVectorMath", "settings": {"operation": "SCALE"}},
        {
            "name": "Grey",
            "type": "ShaderNodeTexImage",
            "settings": {"image": {"id_type": "Image", "name": "lib grey"}, "interpolation": "Cubic"},
        },
        {
            "name": "Tinted",
            "type": "ShaderNodeMix",
            "settings": {"data_type": "RGBA", "blend_type": "MULTIPLY"},
            "inputs": {"Factor": 1.0},
        },
        {"name": "Surface", "type": "ShaderNodeBsdfPrincipled", "inputs": {"Roughness": 0.6}},
    ],
    links=[
        {"from_node": "UV", "from_socket": "UV", "to_node": "Tiling", "to_socket": 0},
        {"from_node": "In", "from_socket": "Scale", "to_node": "Tiling", "to_socket": "Scale"},
        {"from_node": "Tiling", "from_socket": "Vector", "to_node": "Grey", "to_socket": "Vector"},
        {"from_node": "In", "from_socket": "Tint", "to_node": "Tinted", "to_socket": "A_Color"},
        {"from_node": "Grey", "from_socket": "Color", "to_node": "Tinted", "to_socket": "B_Color"},
        {
            "from_node": "Tinted",
            "from_socket": "Result_Color",
            "to_node": "Surface",
            "to_socket": "Base Color",
        },
        {"from_node": "Surface", "from_socket": "BSDF", "to_node": "Out", "to_socket": "BSDF"},
    ],
)
check(
    "node group built with valid links",
    group["created"] and group["links_made"] == 7 and not group["invalid_links"],
)
tree = bpy.data.node_groups["lib synthetic"]
check("group interface", sorted(i.name for i in tree.interface.items_tree) == ["BSDF", "Scale", "Tint"])
check(
    "image assigned by reference",
    tree.nodes["Grey"].image.name == "lib grey" and tree.nodes["Grey"].interpolation == "Cubic",
)
mat = call(
    "node_tree_build",
    target="MATERIAL",
    name="rubber",
    clear=True,
    nodes=[
        {
            "name": "Look",
            "type": "ShaderNodeGroup",
            "settings": {"node_tree": {"id_type": "ShaderNodeTree", "name": "lib synthetic"}},
            "inputs": {"Tint": [0.1, 0.1, 0.12], "Scale": 4.0},
        },
        {"name": "Output", "type": "ShaderNodeOutputMaterial", "location": [300, 0]},
    ],
    links=[{"from_node": "Look", "from_socket": "BSDF", "to_node": "Output", "to_socket": "Surface"}],
)
check("material instances the group", mat["node_count"] == 2 and mat["link_count"] == 1)
edit = call(
    "node_tree_build", target="MATERIAL", name="rubber", nodes=[{"name": "Look", "inputs": {"Scale": 3.0}}]
)
check(
    "in-place value edit",
    not edit["created"]
    and abs(bpy.data.materials["rubber"].node_tree.nodes["Look"].inputs["Scale"].default_value - 3.0) < 1e-6,
)
digits = call(
    "node_tree_build",
    target="NODE_GROUP",
    name="lib synthetic",
    nodes=[
        {
            "name": "Half",
            "type": "ShaderNodeMath",
            "settings": {"operation": "DIVIDE"},
            "inputs": {"0": 1.0, "1": 2.0},
        }
    ],
)
check(
    "string digits address socket indices",
    digits["nodes_changed"] == ["Half"]
    and bpy.data.node_groups["lib synthetic"].nodes["Half"].inputs[1].default_value == 2.0,
)
seen = call("node_tree_inspect", target="MATERIAL", name="rubber")
check(
    "inspect reports group and links",
    seen["nodes"][0]["node_tree"] == "lib synthetic" and len(seen["links"]) == 1,
)
rejected(
    "UNKNOWN_NODE_TYPE",
    "node_tree_build",
    target="MATERIAL",
    name="Never made",
    nodes=[{"name": "x", "type": "ShaderNodeNope"}],
)
check("failed create leaves nothing", bpy.data.materials.get("Never made") is None)
rejected(
    "SOCKET_NOT_FOUND",
    "node_tree_build",
    target="MATERIAL",
    name="rubber",
    links=[{"from_node": "Look", "from_socket": "Nope", "to_node": "Output", "to_socket": "Surface"}],
)
rejected(
    "NODE_TYPE_MISMATCH",
    "node_tree_build",
    target="MATERIAL",
    name="rubber",
    nodes=[{"name": "Look", "type": "ShaderNodeEmission"}],
)
call(
    "node_tree_build",
    target="MATERIAL",
    name="steel",
    nodes=[
        {
            "name": "Principled BSDF",
            "type": "ShaderNodeBsdfPrincipled",
            "inputs": {"Metallic": 1.0, "Base Color": [0.7, 0.72, 0.75]},
        }
    ],
)

# ---- material slots ----
slots = call("object_materials_set", object="Synthetic band", materials=["rubber", "steel"], assign_all=0)
check("slots replaced and assigned", slots["slots"] == ["rubber", "steel"])
call("object_materials_set", object="Synthetic disc", materials=["steel"], assign_all=0)
rejected("MATERIAL_NOT_FOUND", "object_materials_set", object="Synthetic band", materials=["absent"])

# ---- UVs ----
cyl = call(
    "uv_project",
    object="Synthetic band",
    mode="CYLINDER",
    scale=0.25,
    axis=[0, 1, 0],
    radius=radius,
    wrap_tiles=True,
    texture_px=512,
)
uv = bpy.data.objects["Synthetic band"].data.uv_layers["UVMap"].data
us = [uv[i].uv[0] for i in range(len(uv))]
tiles = round(math.tau * radius / 0.25)
check(
    "cylinder wraps to whole tiles",
    abs((max(us) - min(us)) - tiles) < 0.2 and cyl["faces_mapped"] == segments,
)
check(
    "cylinder V is metric height",
    abs(cyl["uv_bounds"][1][1] - cyl["uv_bounds"][0][1] - 2 * half / 0.25) < 1e-4,
)
spans = []
for poly in bpy.data.objects["Synthetic band"].data.polygons:
    face_u = [uv[li].uv[0] for li in poly.loop_indices]
    spans.append(max(face_u) - min(face_u))
check("no face spans the seam backwards", max(spans) < tiles / segments * 1.01)
polar = call(
    "uv_project",
    object="Synthetic disc",
    mode="POLAR",
    scale=0.1,
    axis=[0, 1, 0],
    wrap_tiles=True,
    normal_direction=[0, -1, 0],
    normal_abs=True,
    max_angle_deg=10,
)
check("polar maps the facing disc", polar["faces_mapped"] == segments)
call("object_create", primitive="cube", name="Synthetic block")
box = call("uv_project", object="Synthetic block", mode="BOX", scale=1.0, texture_px=256)
check(
    "box projection is metric",
    abs(box["metres_per_uv_measured"] - 1.0) < 1e-6 and abs(box["px_per_m"] - 256) < 1e-3,
)
strip = call(
    "uv_project",
    object="Synthetic block",
    mode="PLANE",
    scale=2.0,
    scale_v=0.5,
    axis=[0, 0, 1],
    normal_direction=[0, 0, 1],
    max_angle_deg=1,
)
check(
    "separate V scale",
    strip["uv_bounds"][1][0] - strip["uv_bounds"][0][0] == 1.0
    and strip["uv_bounds"][1][1] - strip["uv_bounds"][0][1] == 4.0,
)
box = call("uv_project", object="Synthetic block", mode="BOX", scale=1.0, texture_px=256)
density = call("uv_density", object="Synthetic block", texture_px=256)
slot = next(iter(density["slots"].values()))
check("density per slot", abs(slot["px_per_m_mean"] - 256) < 0.01 and slot["zero_area_uv_faces"] == 0)
rejected("NO_FACES", "uv_project", object="Synthetic band", mode="BOX", scale=1, materials=["steel"])
rejected(
    "MATERIAL_NOT_FOUND", "uv_project", object="Synthetic band", mode="BOX", scale=1, materials=["absent"]
)
rejected("INVALID_AXIS", "uv_project", object="Synthetic band", mode="CYLINDER", scale=1)

# ---- library write ----
library = work / "materials.blend"
wrote = call(
    "library_write",
    path=str(library),
    datablocks=[{"kind": "materials", "name": "rubber"}, {"kind": "materials", "name": "steel"}],
)
check("library written", wrote["bytes"] > 0)
rejected(
    "FILE_EXISTS", "library_write", path=str(library), datablocks=[{"kind": "materials", "name": "rubber"}]
)
with bpy.data.libraries.load(str(library)) as (data_from, _data_to):
    contents = {
        "materials": list(data_from.materials),
        "node_groups": list(data_from.node_groups),
        "images": list(data_from.images),
        "objects": list(data_from.objects),
    }
check(
    "library holds the materials and their group and image only",
    sorted(contents["materials"]) == ["rubber", "steel"]
    and contents["node_groups"] == ["lib synthetic"]
    and contents["images"] == ["lib grey"]
    and contents["objects"] == [],
)
call("library_write", path=str(library), datablocks=[{"kind": "materials", "name": "steel"}], overwrite=True)
with bpy.data.libraries.load(str(library)) as (data_from, _data_to):
    check("overwrite replaces the file", list(data_from.materials) == ["steel"])

# ---- lit render ----
engine = "EEVEE"
try:
    shot = call(
        "view_render",
        objects=["Synthetic root"],
        include_children=True,
        views=["front", [1, -1, 0.5]],
        resolution=128,
        samples=4,
        fill=0.5,
        output_dir=str(work / "renders"),
        prefix="synthetic",
    )
except AgentError as exc:
    if exc.code not in {"RENDER_FAILED", "ENGINE_UNAVAILABLE"}:
        raise
    engine = "WORKBENCH"
    shot = call(
        "view_render",
        objects=["Synthetic root"],
        include_children=True,
        views=["front", [1, -1, 0.5]],
        resolution=128,
        engine="WORKBENCH",
        output_dir=str(work / "renders"),
        prefix="synthetic",
    )
check(
    "render returns saved images",
    len(shot["images"]) == 2 and all(Path(i["saved"]).is_file() for i in shot["images"]),
)
check(
    "render cleans its scene",
    "__AgentRender" not in bpy.data.scenes
    and not [o for o in bpy.data.objects if o.name.startswith("__Agent")],
)
row = call(
    "view_render",
    arrange=[["Synthetic band"], ["Synthetic block"]],
    gap=0.5,
    align="BOTTOM",
    views=["front"],
    resolution=128,
    aspect=2.0,
    samples=4,
    engine=engine,
)
check("arranged row render", row["resolution"] == [256, 128] and len(row["groups"]) == 2)
check("arranged originals stay put", abs(bpy.data.objects["Synthetic block"].location.x) < 1e-9)
rejected("INVALID_FILL", "view_render", objects=["Synthetic block"], fill=2)

shutil.rmtree(work, ignore_errors=True)
output = ROOT / "artifacts"
output.mkdir(exist_ok=True)
(output / ("authoring-checks-" + bpy.app.version_string.replace(" ", "-") + ".json")).write_text(
    json.dumps({"blender": bpy.app.version_string, "render_engine": engine, "passed": checks}, indent=2)
)
print("BLENDER_AGENT_AUTHORING_CHECKS " + json.dumps({"passed": len(checks), "render_engine": engine}))
