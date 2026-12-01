"""Run only in a separate Blender with synthetic geometry."""

import json
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "addon"))
from blender_agent import animation
from blender_agent.errors import AgentError
from blender_agent.runtime import Runtime

runtime = Runtime()
checks = []


def call(operation, **args):
    return runtime.execute(operation, args)


def check(label, condition):
    assert condition, label
    checks.append(label)


def rejected(code, operation, **args):
    try:
        call(operation, **args)
    except AgentError as exc:
        check(code, exc.code == code)
    else:
        raise AssertionError("Expected " + code)


bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete(use_global=False)
source_scene = bpy.context.scene
call("object_create", primitive="cube", name="Synthetic body")
call("object_create", primitive="cube", name="Synthetic punch")
call("object_transform", object="Synthetic punch", location=[1, 0, 0], scale=[0.5, 0.5, 2])
call(
    "modifier_add",
    object="Synthetic body",
    name="Difference",
    type="BOOLEAN",
    settings={
        "object": {"id_type": "Object", "name": "Synthetic punch"},
        "operation": "DIFFERENCE",
        "solver": "EXACT",
    },
)
deps = call("scene_dependencies", objects=["Synthetic body"])
check(
    "dependency closure includes Boolean operand",
    set(deps["objects"]) == {"Synthetic body", "Synthetic punch"},
)
rejected("DEPENDENCY_IN_USE", "scene_remove", objects=["Synthetic punch"], dry_run=False)
check("blocked deletion preserves object", bpy.data.objects.get("Synthetic punch") is not None)
call("collection_create", name="Discard group")
call("object_create", primitive="cube", name="Discard item")
call("collection_assign", objects=["Discard item"], collection="Discard group", exclusive=True)
rejected("COLLECTION_NOT_EMPTY", "scene_remove", collections=["Discard group"], dry_run=False)
call("scene_remove", objects=["Discard item"], collections=["Discard group"])
check("dry-run does not delete", bpy.data.objects.get("Discard item") is not None)
call("scene_remove", objects=["Discard item"], collections=["Discard group"], dry_run=False)
check(
    "explicit removal deletes objects and collection",
    bpy.data.objects.get("Discard item") is None and bpy.data.collections.get("Discard group") is None,
)

snapshot = call(
    "animation_scene_snapshot",
    scene="Synthetic motion",
    collection="Motion copies",
    objects=[{"source": "Synthetic body", "name": "Moving body"}],
)
copy = bpy.data.objects["Moving body"]
check(
    "snapshot bakes modifiers independently",
    len(copy.modifiers) == 0
    and len(copy.data.vertices) > 8
    and copy.data != bpy.data.objects["Synthetic body"].data,
)
check("snapshot does not activate a different scene", bpy.context.scene == source_scene)
call(
    "animation_keyframes_set",
    kind="objects",
    name=copy.name,
    tracks=[
        {
            "data_path": "location",
            "interpolation": "LINEAR",
            "keys": [{"frame": 1, "value": [3, 2, 1]}, {"frame": 11, "value": [13, 2, 1]}],
        }
    ],
)
call("animation_timeline", scene="Synthetic motion", frame=1)
copy.rotation_euler.z = 0.4
copy.scale = (2, 1, 0.7)
old_refresh_action = copy.animation_data.action
copy.color = (0.7, 0.3, 0.1, 1)
refresh_color = tuple(copy.color)
call("object_translate", object="Synthetic punch", delta_mm=[0, 0.3, 0], unit_scale_mm=1)
refresh_args = {
    "scene": "Synthetic motion",
    "collection": "Motion copies",
    "reference_frame": 1,
    "objects": [{"source": "Synthetic body", "name": copy.name}],
}
call("animation_snapshot_refresh", **refresh_args)
bpy.context.view_layer.update()
evaluated = bpy.data.objects["Synthetic body"].evaluated_get(bpy.context.evaluated_depsgraph_get())
expected_points = [evaluated.matrix_world @ v.co for v in evaluated.data.vertices]
actual_points = [copy.matrix_world @ v.co for v in copy.data.vertices]
check(
    "refresh matches evaluated source in transformed reference pose",
    len(expected_points) == len(actual_points)
    and max((a - b).length for a, b in zip(expected_points, actual_points)) < 1e-5,
)
check(
    "refresh preserves action and presentation color",
    copy.animation_data.action == old_refresh_action and tuple(copy.color) == refresh_color,
)
call("animation_timeline", scene="Synthetic motion", frame=11)
check(
    "refreshed geometry follows preserved motion",
    max(
        ((copy.matrix_world @ v.co) - p - Vector((10, 0, 0))).length
        for v, p in zip(copy.data.vertices, expected_points)
    )
    < 1e-5,
)
rejected("REFERENCE_FRAME_MISMATCH", "animation_snapshot_refresh", **refresh_args)
call("animation_timeline", scene="Synthetic motion", frame=1)
mesh_before = copy.data
count_before = len(bpy.data.meshes)
bad_args = {
    **refresh_args,
    "objects": refresh_args["objects"] + [{"source": "Synthetic punch", "name": "Synthetic body"}],
}
rejected("INVALID_SNAPSHOT", "animation_snapshot_refresh", **bad_args)
check(
    "refresh validates all mappings before edits",
    copy.data == mesh_before and len(bpy.data.meshes) == count_before,
)
prepare_mesh = animation.snapshot_mesh
prepare_calls = [0]


def fail_second_mesh(evaluated, graph):
    prepare_calls[0] += 1
    if prepare_calls[0] == 2:
        raise RuntimeError("Injected preparation failure")
    return prepare_mesh(evaluated, graph)


with patch.object(animation, "snapshot_mesh", fail_second_mesh):
    try:
        call(
            "animation_snapshot_refresh",
            **{
                **refresh_args,
                "objects": refresh_args["objects"] + [{"source": "Synthetic punch", "name": "Added copy"}],
            },
        )
    except RuntimeError as exc:
        check("preparation failure is reported", str(exc) == "Injected preparation failure")
    else:
        raise AssertionError("Expected injected preparation failure")
check(
    "preparation failure leaves original mesh and no leaked data",
    copy.data == mesh_before
    and len(bpy.data.meshes) == count_before
    and bpy.data.objects.get("Added copy") is None,
)
call(
    "animation_snapshot_refresh",
    **{**refresh_args, "objects": [{"source": "Synthetic punch", "name": "Added copy"}]},
)
check(
    "refresh can append a new independent snapshot",
    bpy.data.objects["Added copy"].get("agent_source_object") == "Synthetic punch",
)
copy.rotation_euler = (0, 0, 0)
copy.scale = (1, 1, 1)
rejected(
    "NAME_CONFLICT",
    "animation_scene_snapshot",
    scene="Synthetic motion",
    collection="Another",
    objects=[{"source": "Synthetic body", "name": "Another"}],
)
check("name conflict leaves no collection", bpy.data.collections.get("Another") is None)

# Nonuniform parent scale plus child rotation produces world shear.
parent = bpy.data.objects.new("Scaled parent", None)
source_scene.collection.objects.link(parent)
parent.scale = (2, 1, 3)
obj = bpy.data.objects["Synthetic punch"]
obj.parent = parent
obj.rotation_euler.z = 0.7
bpy.context.view_layer.update()
before_points = [obj.matrix_world @ v.co for v in obj.data.vertices]
call(
    "animation_scene_snapshot",
    scene="Shear snapshot",
    collection="Shear copies",
    objects=[{"source": obj.name, "name": "Shear copy"}],
)
shear_copy = bpy.data.objects["Shear copy"]
bpy.context.view_layer.update()
after_points = [shear_copy.matrix_world @ v.co for v in shear_copy.data.vertices]
check(
    "snapshot preserves sheared world geometry",
    max((a - b).length for a, b in zip(before_points, after_points)) < 1e-5,
)

track = {
    "data_path": "location",
    "interpolation": "LINEAR",
    "keys": [{"frame": 1, "value": [0, 0, 0]}, {"frame": 11, "value": [10, 2, 0]}],
}
call("animation_keyframes_set", kind="objects", name=copy.name, tracks=[track])
motion = bpy.data.scenes["Synthetic motion"]
call(
    "animation_timeline",
    scene=motion.name,
    frame_start=1,
    frame_end=21,
    fps=24,
    frame=6,
    markers=[{"name": "Seat", "frame": 11}],
)
check("animated midpoint evaluates", (copy.location - Vector((5, 1, 0))).length < 1e-5)
old_action = copy.animation_data.action
old_slot = getattr(copy.animation_data, "action_slot", None)
shared = copy.copy()
shared.data = copy.data.copy()
motion.collection.objects.link(shared)
shared.name = "Shared motion"
check("setup shares action", shared.animation_data.action == old_action)
call(
    "animation_keyframes_set",
    kind="objects",
    name=copy.name,
    tracks=[
        {
            "data_path": "scale",
            "interpolation": "BEZIER",
            "keys": [{"frame": 1, "value": [1, 1, 1]}, {"frame": 11, "value": [2, 2, 2]}],
        }
    ],
)
check(
    "new track isolates action",
    copy.animation_data.action != old_action and shared.animation_data.action == old_action,
)
call("animation_timeline", scene=motion.name, frame=6)
check("unrelated location track preserved", abs(copy.location.x - 5) < 1e-5)
track["keys"] = [{"frame": 1, "value": [3, 0, 0]}, {"frame": 21, "value": [7, 0, 0]}]
call("animation_keyframes_set", kind="objects", name=copy.name, tracks=[track])
keys = call("animation_inspect", kind="objects", name=copy.name)
check(
    "replacing property removes old keys",
    all([k["frame"] for k in c["keys"]] == [1, 21] for c in keys["curves"] if c["data_path"] == "location"),
)
check("retains scale curves", len(keys["curves"]) == 6)
call("animation_timeline", scene=motion.name, frame=11)
check("private action evaluates replacement", abs(copy.location.x - 5) < 1e-5)
check("shared original action untouched", abs(shared.location.x - 10) < 1e-5)
previous_action = copy.animation_data.action
previous_location = tuple(copy.location)
action_count = len(bpy.data.actions)
original_curves = animation.curves
counter = [0]


def fail_after_insertion(owner):
    counter[0] += 1
    if counter[0] == 2:
        raise RuntimeError("Injected after inserting keys")
    return original_curves(owner)


with patch.object(animation, "curves", fail_after_insertion):
    rejected(
        "ANIMATION_UPDATE_FAILED", "animation_keyframes_set", kind="objects", name=copy.name, tracks=[track]
    )
check(
    "insertion failure restores action and fields",
    copy.animation_data.action == previous_action and tuple(copy.location) == previous_location,
)
check("insertion failure removes private action", len(bpy.data.actions) == action_count)
rejected(
    "INVALID_VALUE",
    "animation_keyframes_set",
    kind="objects",
    name=copy.name,
    tracks=[
        {
            "data_path": "location",
            "interpolation": "LINEAR",
            "keys": [{"frame": 1, "value": [0, 0, 0]}, {"frame": 2, "value": [1, 2]}],
        }
    ],
)
check("invalid key preflight leaves action unchanged", copy.animation_data.action == previous_action)
rejected(
    "NOT_ANIMATABLE",
    "animation_keyframes_set",
    kind="objects",
    name=copy.name,
    tracks=[{"data_path": "name", "interpolation": "LINEAR", "keys": [{"frame": 1, "value": "bad"}]}],
)
call(
    "animation_keyframes_set",
    kind="objects",
    name=copy.name,
    tracks=[
        {
            "data_path": "hide_render",
            "interpolation": "CONSTANT",
            "keys": [{"frame": 1, "value": False}, {"frame": 21, "value": True}],
        }
    ],
)
call("animation_timeline", scene=motion.name, frame=21)
check("boolean track evaluates", copy.hide_render)
call("animation_timeline", scene=motion.name, frame=1)
check("boolean track reverses", not copy.hide_render)
check(
    "bounded inspection reports truncation",
    call("animation_inspect", kind="objects", name=copy.name, limit=1)["truncated"],
)
rejected("INVALID_FRAMES", "animation_timeline", scene=motion.name, frame_start=20, frame_end=10)
check("invalid timeline preserves range", motion.frame_start == 1 and motion.frame_end == 21)
copy.animation_data.nla_tracks.new()
rejected("NLA_PRESENT", "animation_keyframes_set", kind="objects", name=copy.name, tracks=[track])
copy.animation_data.nla_tracks.remove(copy.animation_data.nla_tracks[0])
call(
    "animation_camera_create",
    scene=motion.name,
    name="Synthetic camera",
    position_mm=[12, -16, 12],
    target_mm=[3, 0, 0],
    unit_scale_mm=1,
    ortho_scale_mm=20,
    clip_start_mm=0.1,
    clip_end_mm=100,
)
rejected("DEPENDENCY_IN_USE", "scene_remove", objects=["Synthetic camera"], dry_run=False)
call("data_update", kind="scenes", name=motion.name, path="render", settings={"engine": "BLENDER_WORKBENCH"})
check("registered render engine accepted through RNA update", motion.render.engine == "BLENDER_WORKBENCH")
previous_resolution = motion.render.resolution_x
rejected(
    "PROPERTY_UPDATE_FAILED",
    "data_update",
    kind="scenes",
    name=motion.name,
    path="render",
    settings={"resolution_x": 321, "engine": "NOT_A_REGISTERED_ENGINE"},
)
check(
    "invalid enum restores preceding changes",
    motion.render.engine == "BLENDER_WORKBENCH" and motion.render.resolution_x == previous_resolution,
)
motion.render.resolution_x = motion.render.resolution_y = 128
motion.render.resolution_percentage = 100
directory = Path(tempfile.mkdtemp(prefix="agent-animation-test-"))
previous_path = motion.render.filepath
result = call(
    "animation_render_frames", scene=motion.name, frames=[1, 11], directory=str(directory), prefix="frame-"
)
check("frames are written", all(Path(v["path"]).is_file() for v in result["frames"]))
check(
    "different poses produce different frames",
    Path(result["frames"][0]["path"]).read_bytes() != Path(result["frames"][1]["path"]).read_bytes(),
)
check(
    "render restores frame and output", motion.frame_current == 1 and motion.render.filepath == previous_path
)
rejected(
    "FILE_EXISTS",
    "animation_render_frames",
    scene=motion.name,
    frames=[1],
    directory=str(directory),
    prefix="frame-",
)
check("render preserves active source scene", bpy.context.scene == source_scene)
(ROOT / "artifacts").mkdir(exist_ok=True)
(ROOT / "artifacts" / ("animation-checks-" + bpy.app.version_string.split()[0] + ".json")).write_text(
    json.dumps(checks, indent=2)
)
print("ANIMATION CHECKS PASSED:", len(checks))
