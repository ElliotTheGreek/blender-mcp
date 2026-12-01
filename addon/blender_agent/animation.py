"""Structured animation and presentation copies, independent of any project layout."""

import math
from pathlib import Path

import bpy
from mathutils import Vector

from . import data_access, properties
from .errors import AgentError, require
from .scene import vector


def curves(owner):
    animation = owner.animation_data
    if not animation or not animation.action:
        return []
    action = animation.action
    if getattr(action, "is_action_layered", False):
        slot = animation.action_slot
        return [
            curve
            for layer in action.layers
            for strip in layer.strips
            if strip.type == "KEYFRAME"
            for bag in strip.channelbags
            if slot and bag.slot_handle == slot.handle
            for curve in bag.fcurves
        ]
    return list(action.fcurves)


def snapshot(scene, collection, objects):
    require(scene and bpy.data.scenes.get(scene) is None, "NAME_CONFLICT", "Scene name must be new.")
    require(
        collection and bpy.data.collections.get(collection) is None,
        "NAME_CONFLICT",
        "Collection name must be new.",
    )
    require(
        objects and len({v["name"] for v in objects}) == len(objects),
        "INVALID_OBJECTS",
        "Supply unique copy names.",
    )
    sources = []
    for entry in objects:
        obj = bpy.context.scene.objects.get(entry["source"])
        require(
            obj is not None and obj.type in {"MESH", "CURVE", "SURFACE", "FONT", "META"},
            "INVALID_SOURCE",
            "Choose drawable objects in the active scene.",
        )
        require(
            entry["name"] and bpy.data.objects.get(entry["name"]) is None,
            "NAME_CONFLICT",
            "Copy object name must be new.",
        )
        sources.append((obj, entry["name"]))
    bpy.context.view_layer.update()
    graph = bpy.context.evaluated_depsgraph_get()
    created, meshes, copies, group = None, [], [], None
    try:
        created = bpy.data.scenes.new(scene)
        created.unit_settings.system = bpy.context.scene.unit_settings.system
        created.unit_settings.scale_length = bpy.context.scene.unit_settings.scale_length
        group = bpy.data.collections.new(collection)
        created.collection.children.link(group)
        for original, name in sources:
            evaluated = original.evaluated_get(graph)
            mesh = bpy.data.meshes.new_from_object(evaluated, preserve_all_data_layers=True, depsgraph=graph)
            meshes.append(mesh)
            copy = bpy.data.objects.new(name, mesh)
            copies.append(copy)
            # Bake the linear world transform, including parent shear, into the mesh.
            # Keep its world origin as translation so physical displacement is simple.
            linear = evaluated.matrix_world.copy()
            linear.translation = (0, 0, 0)
            mesh.transform(linear)
            copy.location = evaluated.matrix_world.translation
            copy.color = original.color
            copy["agent_source_object"] = original.name
            group.objects.link(copy)
        created.view_layers[0].update()
        return {
            "scene": created.name,
            "collection": group.name,
            "objects": [
                {
                    "source": source.name,
                    "name": copy.name,
                    "location": list(copy.location),
                    "rotation_euler": list(copy.rotation_euler),
                    "scale": list(copy.scale),
                }
                for (source, _), copy in zip(sources, copies)
            ],
            "note": "Independent evaluated meshes at the source frame. Source modifiers, parenting and animation are not copied; materials are shared.",
        }
    except Exception:
        if created:
            bpy.data.scenes.remove(created)
        for copy in copies:
            bpy.data.objects.remove(copy, do_unlink=True)
        if group:
            bpy.data.collections.remove(group)
        for mesh in meshes:
            if mesh.users == 0:
                bpy.data.meshes.remove(mesh)
        raise


def snapshot_mesh(evaluated, graph):
    return bpy.data.meshes.new_from_object(evaluated, preserve_all_data_layers=True, depsgraph=graph)


def refresh_snapshot(scene, collection, reference_frame, objects):
    """Refresh explicitly mapped presentation meshes at a declared reference pose."""
    target = data_access.find("scenes", scene)
    group = data_access.find("collections", collection)
    require(target != bpy.context.scene, "INVALID_SCENE", "Use a separate presentation scene.")
    require(
        target.frame_current == reference_frame and target.frame_subframe == 0,
        "REFERENCE_FRAME_MISMATCH",
        "Evaluate the presentation at the declared reference frame first.",
    )
    require(
        [s for s in bpy.data.scenes if group in list(s.collection.children_recursive)] == [target],
        "INVALID_COLLECTION",
        "Collection must belong only to the presentation scene.",
    )
    require(
        objects and len({v["name"] for v in objects}) == len(objects),
        "INVALID_OBJECTS",
        "Supply unique destination names.",
    )
    target.view_layers[0].update()
    bpy.context.view_layer.update()
    sources = []
    for entry in objects:
        source = bpy.context.scene.objects.get(entry["source"])
        require(
            source is not None and source.type in {"MESH", "CURVE", "SURFACE", "FONT", "META"},
            "INVALID_SOURCE",
            "Choose drawable objects in the active source scene.",
        )
        require(bool(entry["name"]), "INVALID_OBJECTS", "Destination names cannot be empty.")
        copy = bpy.data.objects.get(entry["name"])
        if copy:
            require(
                copy.type == "MESH"
                and copy.get("agent_source_object") == source.name
                and set(copy.users_scene) == {target}
                and copy in list(group.objects)
                and copy.library is None
                and not copy.modifiers
                and not copy.constraints
                and copy.parent is None
                and copy.data.shape_keys is None,
                "INVALID_SNAPSHOT",
                "Existing targets must be local, unparented snapshot meshes with matching provenance and no modifiers, constraints or shape keys.",
            )
            require(
                abs(copy.matrix_world.determinant()) > 1e-12,
                "SINGULAR_TRANSFORM",
                "Snapshot reference transform must be invertible.",
            )
        sources.append((source, entry["name"], copy))
    graph = bpy.context.evaluated_depsgraph_get()
    prepared, created, changed = [], [], []
    try:
        # Prepare every evaluated mesh before changing any existing snapshot.
        for source, name, copy in sources:
            evaluated = source.evaluated_get(graph)
            mesh = snapshot_mesh(evaluated, graph)
            matrix = evaluated.matrix_world.copy()
            prepared.append((source, name, copy, mesh, matrix.translation.copy()))
            if copy:
                mesh.transform(copy.matrix_world.inverted() @ matrix)
            else:
                matrix.translation = (0, 0, 0)
                mesh.transform(matrix)
        output = []
        for source, name, copy, mesh, origin in prepared:
            is_new = copy is None
            if is_new:
                copy = bpy.data.objects.new(name, mesh)
                created.append(copy)
                copy.location = origin
                copy.color = source.color
                copy["agent_source_object"] = source.name
                group.objects.link(copy)
            else:
                changed.append((copy, copy.data))
                copy.data = mesh
            output.append({"source": source.name, "name": name, "created": is_new})
        target.view_layers[0].update()
    except Exception:
        for copy, previous in reversed(changed):
            copy.data = previous
        for copy in created:
            bpy.data.objects.remove(copy, do_unlink=True)
        for _, _, _, mesh, _ in prepared:
            if mesh.users == 0:
                bpy.data.meshes.remove(mesh)
        raise
    for previous in {previous for _, previous in changed}:
        if previous.users == 0:
            bpy.data.meshes.remove(previous)
    return {
        "scene": scene,
        "reference_frame": reference_frame,
        "objects": output,
        "note": "Evaluated source geometry rebased to snapshot reference transforms. Existing transforms, actions and colors preserved; materials shared. No insertion-path validation.",
    }


def keyframes(kind, name, tracks):
    owner = data_access.find(kind, name)
    require(
        hasattr(owner, "animation_data_create") and owner.library is None,
        "NOT_ANIMATABLE",
        "Choose a local animatable datablock.",
    )
    require(
        tracks and len({t["data_path"] for t in tracks}) == len(tracks),
        "INVALID_TRACKS",
        "Supply unique property paths.",
    )
    prepared = []
    choices = {v.identifier for v in bpy.types.Keyframe.bl_rna.properties["interpolation"].enum_items}
    for track in tracks:
        path = track["data_path"]
        parent, field, prop = properties.resolve(owner, path)
        require(
            prop.is_animatable
            and not prop.is_readonly
            and not parent.is_property_readonly(field)
            and prop.type in {"FLOAT", "INT", "BOOLEAN"},
            "NOT_ANIMATABLE",
            "Choose writable numeric or boolean RNA fields.",
        )
        require(track["interpolation"] in choices, "INVALID_INTERPOLATION", "Unknown interpolation mode.")
        keys = track["keys"]
        frames = [k["frame"] for k in keys]
        require(
            keys
            and all(type(f) in (int, float) and math.isfinite(f) and abs(f) <= 1048574 for f in frames)
            and len(set(frames)) == len(frames),
            "INVALID_FRAMES",
            "Use unique finite frames in Blender range.",
        )
        values = [properties.coerce(prop, key["value"]) for key in keys]
        previous = properties.serial(getattr(parent, field))
        prepared.append((track, parent, field, previous, values))
    existing = owner.animation_data
    require(
        not existing or not existing.nla_tracks,
        "NLA_PRESENT",
        "Edit NLA explicitly before replacing property tracks.",
    )
    require(
        not existing or not any(c.data_path in {t["data_path"] for t in tracks} for c in existing.drivers),
        "DRIVER_PRESENT",
        "A requested property has a driver.",
    )
    had_animation = existing is not None
    animation = owner.animation_data_create()
    old_action = animation.action
    old_slot = getattr(animation, "action_slot", None)
    working = old_action.copy() if old_action else bpy.data.actions.new(name + " animation")
    try:
        animation.action = working
        if old_slot and hasattr(working, "slots"):
            animation.action_slot = next(s for s in working.slots if s.identifier == old_slot.identifier)
        # Replace only the explicitly supplied property curves on a private action copy.
        paths = {t["data_path"] for t in tracks}
        for curve in list(curves(owner)):
            if curve.data_path in paths:
                if getattr(working, "is_action_layered", False):
                    for layer in working.layers:
                        for strip in layer.strips:
                            for bag in getattr(strip, "channelbags", []):
                                if curve in list(bag.fcurves):
                                    bag.fcurves.remove(curve)
                                    break
                else:
                    working.fcurves.remove(curve)
        for track, parent, field, _, values in prepared:
            for key, value in zip(track["keys"], values):
                setattr(parent, field, value)
                require(
                    owner.keyframe_insert(data_path=track["data_path"], frame=key["frame"]),
                    "KEYFRAME_FAILED",
                    "Blender rejected the keyframe.",
                )
        modes = {t["data_path"]: t["interpolation"] for t in tracks}
        for curve in curves(owner):
            if curve.data_path in modes:
                for key in curve.keyframe_points:
                    key.interpolation = modes[curve.data_path]
                    if key.interpolation == "BEZIER":
                        key.handle_left_type = key.handle_right_type = "AUTO_CLAMPED"
                curve.update()
    except Exception as exc:
        animation.action = old_action
        if old_slot:
            animation.action_slot = old_slot
        if not had_animation:
            owner.animation_data_clear()
        if working.users == 0:
            bpy.data.actions.remove(working)
        raise AgentError("ANIMATION_UPDATE_FAILED", str(exc), action_restored=True) from exc
    finally:
        for _, parent, field, previous, _ in prepared:
            setattr(parent, field, previous)
    return {
        "kind": kind,
        "name": name,
        "action": working.name,
        "replaced_paths": sorted(paths),
        "curves": len(curves(owner)),
        "note": "RNA units; object locations are local Blender units. Refresh the scene frame to evaluate.",
    }


def inspect_animation(kind, name, limit=500):
    owner = data_access.find(kind, name)
    require(hasattr(owner, "animation_data"), "NOT_ANIMATABLE", "Choose an animatable datablock.")
    all_curves = curves(owner)
    output = []
    remaining = limit
    for curve in all_curves:
        keys = list(curve.keyframe_points)
        output.append(
            {
                "data_path": curve.data_path,
                "array_index": curve.array_index,
                "key_count": len(keys),
                "keys": [
                    {"frame": k.co.x, "value": k.co.y, "interpolation": k.interpolation}
                    for k in keys[:remaining]
                ],
            }
        )
        remaining = max(0, remaining - len(keys))
    return {
        "kind": kind,
        "name": name,
        "curves": output,
        "truncated": sum(len(c.keyframe_points) for c in all_curves) > limit,
    }


def timeline(scene, frame_start=None, frame_end=None, fps=None, frame=None, markers=None, activate=False):
    target = data_access.find("scenes", scene)
    start = target.frame_start if frame_start is None else frame_start
    end = target.frame_end if frame_end is None else frame_end
    require(
        type(start) is int and type(end) is int and 0 <= start <= end <= 1048574,
        "INVALID_FRAMES",
        "Invalid timeline range.",
    )
    require(
        frame is None or type(frame) is int and -1048574 <= frame <= 1048574,
        "INVALID_FRAMES",
        "Invalid current frame.",
    )
    require(
        fps is None or type(fps) is int and 1 <= fps <= 120, "INVALID_FPS", "Use integer fps from 1 to 120."
    )
    markers = markers or []
    require(
        len({v["name"] for v in markers}) == len(markers)
        and all(v["name"] and type(v["frame"]) is int and -1048574 <= v["frame"] <= 1048574 for v in markers),
        "INVALID_MARKERS",
        "Use unique names and valid integer frames.",
    )
    require(
        not activate or bpy.context.window is not None,
        "NO_WINDOW",
        "Activating a scene requires an interactive window.",
    )
    target.frame_start, target.frame_end = start, end
    if fps is not None:
        target.render.fps, target.render.fps_base = fps, 1
    for entry in markers:
        marker = target.timeline_markers.get(entry["name"]) or target.timeline_markers.new(entry["name"])
        marker.frame = entry["frame"]
    if activate:
        bpy.context.window.scene = target
    if frame is not None:
        target.frame_set(frame)
    return {
        "scene": scene,
        "start": start,
        "end": end,
        "fps": target.render.fps / target.render.fps_base,
        "frame": target.frame_current,
        "markers": [{"name": m.name, "frame": m.frame} for m in target.timeline_markers],
    }


def camera(scene, name, position_mm, target_mm, unit_scale_mm, ortho_scale_mm, clip_start_mm, clip_end_mm):
    target = data_access.find("scenes", scene)
    require(
        name and bpy.data.objects.get(name) is None and bpy.data.cameras.get(name) is None,
        "NAME_CONFLICT",
        "Camera name must be new.",
    )
    require(
        all(math.isfinite(v) and v > 0 for v in [unit_scale_mm, ortho_scale_mm, clip_start_mm, clip_end_mm])
        and clip_end_mm > clip_start_mm,
        "INVALID_CAMERA",
        "Supply positive scale and ordered clip distances.",
    )
    position, look = Vector(vector(position_mm)) / unit_scale_mm, Vector(vector(target_mm)) / unit_scale_mm
    require((look - position).length > 0, "INVALID_CAMERA", "Position and target must differ.")
    data = bpy.data.cameras.new(name)
    obj = bpy.data.objects.new(name, data)
    target.collection.objects.link(obj)
    obj.location = position
    obj.rotation_euler = (look - position).to_track_quat("-Z", "Y").to_euler()
    data.type = "ORTHO"
    data.ortho_scale = ortho_scale_mm / unit_scale_mm
    data.clip_start, data.clip_end = clip_start_mm / unit_scale_mm, clip_end_mm / unit_scale_mm
    target.camera = obj
    return {
        "object": obj.name,
        "camera_data": data.name,
        "location": list(obj.location),
        "rotation_euler": list(obj.rotation_euler),
    }


def render_frames(scene, frames, directory, prefix):
    target = data_access.find("scenes", scene)
    require(target.camera is not None, "NO_CAMERA", "Assign a scene camera before rendering.")
    require(
        frames
        and len(frames) <= 24
        and len(set(frames)) == len(frames)
        and all(type(f) is int and 0 <= f <= 1048574 for f in frames),
        "INVALID_FRAMES",
        "Supply 1-24 unique nonnegative frames.",
    )
    folder = Path(directory).expanduser()
    require(
        folder.is_absolute() and folder.is_dir(), "INVALID_PATH", "Use an existing absolute output directory."
    )
    require(
        prefix and all(c.isalnum() or c in "-_" for c in prefix),
        "INVALID_PREFIX",
        "Use letters, digits, underscores or dashes.",
    )
    paths = [folder / f"{prefix}{frame:06d}.png" for frame in frames]
    require(not any(p.exists() for p in paths), "FILE_EXISTS", "Frame renders refuse overwrites.")
    previous = (
        target.frame_current,
        target.frame_subframe,
        target.render.filepath,
        target.render.image_settings.file_format,
        target.render.use_file_extension,
    )
    completed = []
    try:
        target.render.image_settings.file_format = "PNG"
        target.render.use_file_extension = True
        for frame, path in zip(frames, paths):
            target.frame_set(frame)
            target.render.filepath = str(path)
            result = bpy.ops.render.render(write_still=True, scene=target.name)
            require("FINISHED" in result and path.is_file(), "RENDER_FAILED", "Frame did not render.")
            completed.append({"frame": frame, "path": str(path)})
    except Exception as exc:
        raise AgentError(
            "FRAME_RENDER_FAILED", str(exc), completed=completed, remaining=frames[len(completed) :]
        ) from exc
    finally:
        target.render.filepath, target.render.image_settings.file_format, target.render.use_file_extension = (
            previous[2:]
        )
        target.frame_set(previous[0], subframe=previous[1])
    return {
        "scene": scene,
        "frames": completed,
        "note": "Existing scene renderer/settings; no source transforms changed.",
    }
