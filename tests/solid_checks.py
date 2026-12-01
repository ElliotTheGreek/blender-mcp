"""Isolated Blender checks for parametric construction and feature inspection."""

import json
import math
import os
import struct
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


def call(operation, **args):
    return runtime.execute(operation, args)


def check(name, condition):
    assert condition, name
    checks.append(name)


call(
    "solid_create",
    name="Test plate",
    profile={"type": "rectangle", "width_mm": 24, "height_mm": 18, "radius_mm": 2},
    depth_mm=3,
    unit_scale_mm=2,
    position_mm=[4, 6, 8],
)
call(
    "solid_create",
    name="Test bore",
    profile={"type": "circle", "radius_mm": 1.7, "segments": 64},
    depth_mm=8,
    unit_scale_mm=2,
    position_mm=[4, 6, 8],
)
call(
    "modifier_add",
    object="Test plate",
    type="BOOLEAN",
    name="Hole",
    settings={
        "object": {"id_type": "Object", "name": "Test bore"},
        "operation": "DIFFERENCE",
        "solver": "EXACT",
    },
)
measure = call("measure_objects", objects=["Test plate"], unit_scale_mm=2)["objects"][0]
check("boolean plate is solid", measure["closed_oriented_surface"] and measure["components"] == 1)
section = call(
    "mesh_section",
    object="Test plate",
    origin_mm=[4, 6, 8],
    normal=[0, 0, 1],
    unit_scale_mm=2,
    tolerance_mm=0.0001,
)
check("two closed section loops", section["total_loops"] == 2 and not section["ambiguous_components"])
hole = min(section["loops"], key=lambda x: x["area_mm2"])["circle_fit"]
check(
    "circle radius and center recovered",
    abs(hole["radius_mm"] - 1.7) < 1e-4 and math.dist(hole["center_mm"], [4, 6, 8]) < 1e-4,
)
check("circle residual", hole["max_radial_error_mm"] < 1e-4)
call("solid_update", object="Test plate", depth_mm=4)
check("update retains modifier", len(bpy.data.objects["Test plate"].modifiers) == 1)
check("update retains transform", list(bpy.data.objects["Test plate"].location) == [2, 3, 4])
measure = call("measure_objects", objects=["Test plate"], unit_scale_mm=2)["objects"][0]
check("updated extrusion physical depth", abs(measure["dimensions_mm"][2] - 4) < 1e-5)
plane_result = call(
    "mesh_planes", object="Test plate", unit_scale_mm=2, distance_tolerance_mm=0.0001, normal_tolerance=0.0001
)
dominant = plane_result["planes"][:2]
check(
    "dominant physical faces discovered",
    all(abs(p["normal"][2]) > 0.999 for p in dominant)
    and sorted(round(p["center_mm"][2], 3) for p in dominant) == [6, 10],
)
schema = call("data_inspect", kind="objects", name="Test plate")
check("nested object arrays serialize", bool(json.dumps(schema)))
matrix = next(f["value"] for f in schema["fields"] if f["name"] == "matrix_world")
check(
    "matrix is numeric nested list",
    len(matrix) == 4 and all(isinstance(v, (float, int)) for row in matrix for v in row),
)
call(
    "solid_create",
    name="Concave profile",
    profile={"type": "polygon", "points_mm": [[0, 0], [8, 0], [8, 2], [2, 2], [2, 6], [0, 6]]},
    depth_mm=3,
    unit_scale_mm=1,
    position_mm=[0, 0, 0],
    rotation=[math.pi / 2, 0, 0],
)
concave = call("measure_objects", objects=["Concave profile"], unit_scale_mm=1)["objects"][0]
check("concave extrusion is closed", concave["closed_oriented_surface"])
check("concave extrusion volume", abs(concave["signed_volume_mm3"] - 72) < 1e-4)
clean = call("mesh_diagnostics", object="Concave profile", unit_scale_mm=1)
check(
    "diagnostics accepts valid evaluated surface",
    not clean["problem_edges"] and not clean["degenerate_triangles"],
)
bad_mesh = bpy.data.meshes.new("Degenerate diagnostic specimen")
bad_mesh.from_pydata([(0, 0, 0), (1, 0, 0), (2, 0, 0)], [], [(0, 1, 2)])
bad_obj = bpy.data.objects.new("Diagnostic specimen", bad_mesh)
bpy.context.collection.objects.link(bad_obj)
bad_obj.location = (3, 4, 5)
bpy.context.view_layer.update()
bad = call("mesh_diagnostics", object=bad_obj.name, unit_scale_mm=2, limit=1)
check("diagnostics physical defect location", bad["degenerate_triangles"][0]["points_mm"][0] == [6, 8, 10])
check("diagnostics reports bounded defects", bad["truncated"] and len(bad["problem_edges"]) == 1)
call(
    "solid_create",
    name="Offset classification box",
    profile={"type": "rectangle", "width_mm": 17, "height_mm": 7},
    depth_mm=3,
    unit_scale_mm=1,
    position_mm=[143.1, -22.8, 17.5],
)
from blender_agent.geometry import Snapshot
from mathutils import Vector

classification = Snapshot("Offset classification box", 1)
check("offset solid interior classification", classification.contains(Vector((143.1, -22.8, 17.5))) is True)
check("offset solid exterior classification", classification.contains(Vector((140, -24, 15.6))) is False)
check("surface classification stays uncertain", classification.contains(Vector((143.1, -22.8, 16))) is None)
island_mesh = bpy.data.meshes.new("Island specimen")
island_mesh.from_pydata(
    [(0, 0, 0), (1, 0, 0), (0, 1, 0), (3, 0, 0), (4, 0, 0), (3, 1, 0), (7, 0, 0)],
    [],
    [(0, 1, 2), (3, 4, 5)],
)
island_obj = bpy.data.objects.new("Disconnected specimen", island_mesh)
bpy.context.collection.objects.link(island_obj)
island_obj.location = (3, 4, 5)
bpy.context.view_layer.update()
island_info = call("mesh_components", object=island_obj.name, unit_scale_mm=2, limit=1)
check(
    "source islands paginate including loose vertices",
    island_info["component_count"] == 3 and island_info["next_offset"] == 1,
)
island_filter = call(
    "mesh_components",
    object=island_obj.name,
    unit_scale_mm=2,
    bounds_mm=[[5.9, 7.9, 9.9], [8.1, 10.1, 10.1]],
    match="CONTAINED",
)
check(
    "physical component filter",
    island_filter["total_matches"] == 1 and island_filter["components"][0]["component"] == 0,
)
removed = call(
    "mesh_components_remove",
    object=island_obj.name,
    components=[0],
    expected_revision=island_info["revision"],
)
check(
    "island removal preserves remaining geometry",
    removed["remaining_components"] == 2
    and len(island_obj.data.vertices) == 4
    and len(island_obj.data.polygons) == 1,
)
try:
    call(
        "mesh_components_remove",
        object=island_obj.name,
        components=[0],
        expected_revision=island_info["revision"],
    )
    raise AssertionError("Expected stale revision rejection")
except AgentError as exc:
    check("island removal rejects stale revision", exc.code == "STALE_MESH")
try:
    call(
        "mesh_components_remove",
        object=island_obj.name,
        components=[0, 1],
        expected_revision=removed["revision"],
    )
    raise AssertionError("Expected empty result rejection")
except AgentError as exc:
    check(
        "island removal validates before mutation",
        exc.code == "EMPTY_RESULT" and len(island_obj.data.vertices) == 4,
    )
try:
    call(
        "solid_create",
        name="Invalid",
        profile={"type": "polygon", "points_mm": [[0, 0], [4, 4], [0, 4], [4, 0]]},
        depth_mm=2,
        unit_scale_mm=1,
        position_mm=[0, 0, 0],
    )
    raise AssertionError("Expected rejection")
except AgentError:
    check("invalid polygon has no object", bpy.data.objects.get("Invalid") is None)
batch = call(
    "operation_batch",
    operations=[
        {"operation": "object_transform", "arguments": {"object": "Test bore", "location": [1, 2, 3]}},
        {"operation": "object_transform", "arguments": {"object": "Missing specimen", "location": [0, 0, 0]}},
        {"operation": "object_transform", "arguments": {"object": "Test bore", "location": [7, 8, 9]}},
    ],
)
check(
    "batch reports partial work",
    not batch["complete"] and batch["failed_index"] == 1 and len(batch["completed"]) == 1,
)
check("batch stops after failure", list(bpy.data.objects["Test bore"].location) == [1, 2, 3])
folder = Path(tempfile.mkdtemp(prefix="blender-agent-solids-"))
path = folder / "physical.stl"
call("mesh_export_stl", exports=[{"object": "Concave profile", "path": str(path)}], unit_scale_mm=1)
raw = path.read_bytes()
count = struct.unpack_from("<I", raw, 80)[0]
check("binary STL triangle count", len(raw) == 84 + 50 * count and count > 0)
points = [struct.unpack_from("<3f", raw, 84 + i * 50 + 12 + j * 12) for i in range(count) for j in range(3)]
check("STL physical units", max(v[0] for v in points) - min(v[0] for v in points) == 8)
precision_mesh = bpy.data.meshes.new("Precision specimen mesh")
precision_mesh.from_pydata(
    [
        (0, 0, 0),
        (1, 0, 0),
        (1, 1, 0),
        (0, 1, 0),
        (0, 0, 1),
        (1, 0, 1),
        (1, 1, 1),
        (0, 1, 1),
        (0.000001, 0, 0),
    ],
    [],
    [(0, 3, 2, 1, 8), (0, 8, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7), (4, 5, 6, 7)],
)
precision_obj = bpy.data.objects.new("Precision specimen", precision_mesh)
bpy.context.scene.collection.objects.link(precision_obj)
bpy.context.view_layer.update()
precision_path = folder / "precision.stl"
preflight_path = folder / "preflight.stl"
precision_export = {
    "object": precision_obj.name,
    "path": str(precision_path),
    "translation_mm": [100, 100, 0],
}
try:
    call(
        "mesh_export_stl",
        exports=[{"object": "Concave profile", "path": str(preflight_path)}, precision_export],
        unit_scale_mm=1,
    )
    raise AssertionError("Expected serialized topology rejection")
except AgentError as exc:
    check(
        "float32 collapse rejected before any file write",
        exc.code == "STL_PRECISION_TOPOLOGY" and not precision_path.exists() and not preflight_path.exists(),
    )
clean_export = call("mesh_export_stl", exports=[precision_export], unit_scale_mm=1, weld_tolerance_mm=0.0001)
check(
    "explicit export cleanup yields valid serialized solid",
    clean_export["exports"][0]["serialized_topology_valid"] and clean_export["exports"][0]["triangles"] == 12,
)
check(
    "export cleanup preserves source vertices",
    len(precision_mesh.vertices) == 9 and abs(precision_mesh.vertices[8].co.x - 0.000001) < 1e-12,
)
try:
    call("mesh_export_stl", exports=[precision_export], unit_scale_mm=1, weld_tolerance_mm=-1)
    raise AssertionError("Expected tolerance rejection")
except AgentError as exc:
    check("negative export tolerance rejected", exc.code == "INVALID_TOLERANCE")
try:
    call("mesh_export_stl", exports=[{"object": "Concave profile", "path": str(path)}], unit_scale_mm=1)
    raise AssertionError("Expected overwrite rejection")
except AgentError as exc:
    check("export refuses overwrite", exc.code == "FILE_EXISTS")
output = ROOT / "artifacts"
import blender_agent

os.environ["BLENDER_AGENT_CONFIG"] = str(folder / "isolated-connection.json")
blender_agent.start(port=0)
try:
    job = blender_agent._jobs.submit("status", {}, "persist-across-reload")
    blender_agent._jobs.drain()
    reloaded = blender_agent.reload_tools()
    check(
        "runtime reload preserves ledger",
        reloaded["reloaded"] and blender_agent._jobs.get(job)["state"] == "succeeded",
    )
    job2 = blender_agent._jobs.submit("solid_inspect", {"object": "Test plate"})
    blender_agent._jobs.drain()
    check("reloaded runtime executes new domain", blender_agent._jobs.get(job2)["result"]["ok"])
finally:
    blender_agent.stop()
output.mkdir(exist_ok=True)
(output / ("solid-checks-" + bpy.app.version_string.replace(" ", "-") + ".json")).write_text(
    json.dumps({"passed": checks}, indent=2)
)
print("SOLID_CHECKS " + json.dumps({"passed": len(checks), "blender": bpy.app.version_string}))
