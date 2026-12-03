"""Solid previews in a temporary scene. User camera/render settings remain untouched."""

import math
import tempfile
from pathlib import Path

import bpy
from mathutils import Vector

from .errors import require
from .scene import object_by_name, vector

VIEWS = {
    "front": (0, -1, 0),
    "back": (0, 1, 0),
    "left": (-1, 0, 0),
    "right": (1, 0, 0),
    "top": (0, 0, 1),
    "bottom": (0, 0, -1),
    "perspective": (1, -1, 0.75),
}


def capture(views=None, objects=None, resolution=512, projection="ORTHO", color_mode="MATERIAL"):
    views = views or ["front", "right", "top", "perspective"]
    require(
        isinstance(views, list) and 1 <= len(views) <= 6,
        "INVALID_VIEWS",
        "Choose 1-6 named views or direction vectors.",
    )
    directions = []
    for i, view in enumerate(views):
        if isinstance(view, str):
            require(view in VIEWS, "INVALID_VIEW", "Named views: " + ", ".join(VIEWS))
            direction, label = Vector(VIEWS[view]), view
        else:
            direction, label = Vector(vector(view)), f"custom-{i + 1}"
        require(direction.length > 0, "INVALID_VIEW", "Direction must be nonzero.")
        directions.append((label, direction.normalized()))
    require(projection in {"ORTHO", "PERSP"}, "INVALID_PROJECTION", "Choose ORTHO or PERSP.")
    require(color_mode in {"MATERIAL", "OBJECT"}, "INVALID_COLOR_MODE", "Choose MATERIAL or OBJECT colors.")
    require(
        type(resolution) is int and 128 <= resolution <= 1024, "INVALID_RESOLUTION", "Use 128-1024 pixels."
    )
    bpy.context.view_layer.update()
    targets = [object_by_name(name) for name in objects] if objects else list(bpy.context.visible_objects)
    skipped = [o.name for o in targets if o.type not in {"MESH", "CURVE", "SURFACE", "FONT", "META"}]
    targets = [o for o in targets if o.name not in skipped]
    require(targets, "NO_GEOMETRY", "No drawable objects to preview.")
    depsgraph = bpy.context.evaluated_depsgraph_get()
    points = [
        obj.matrix_world @ Vector(corner)
        for obj in (o.evaluated_get(depsgraph) for o in targets)
        for corner in obj.bound_box
    ]
    require(points, "NO_GEOMETRY", "Objects have no usable bounds.")
    low = Vector(tuple(min(p[i] for p in points) for i in range(3)))
    high = Vector(tuple(max(p[i] for p in points) for i in range(3)))
    center, extent = (low + high) / 2, max((high - low).length, 0.1)
    require(math.isfinite(extent), "INVALID_BOUNDS", "Geometry bounds must be finite.")
    preview = bpy.data.scenes.new("__AgentPreview")
    camera_data = bpy.data.cameras.new("__AgentCamera")
    camera = bpy.data.objects.new("__AgentCamera", camera_data)
    output = Path(tempfile.mkdtemp(prefix="blender-agent-views-"))
    images, copies, meshes = [], [], []
    try:
        for obj in targets:
            evaluated = obj.evaluated_get(depsgraph)
            snapshot = bpy.data.meshes.new_from_object(
                evaluated, preserve_all_data_layers=True, depsgraph=depsgraph
            )
            meshes.append(snapshot)
            copy = bpy.data.objects.new("__AgentGeometry", snapshot)
            copies.append(copy)
            copy.matrix_world = evaluated.matrix_world.copy()
            copy.color = obj.color
            preview.collection.objects.link(copy)
        preview.collection.objects.link(camera)
        preview.camera = camera
        preview.render.engine = "BLENDER_WORKBENCH"
        preview.display.shading.light = "STUDIO"
        preview.display.shading.color_type = color_mode
        preview.display.shading.show_shadows = True
        preview.display.shading.show_cavity = True
        preview.display.shading.background_type = "WORLD"
        preview.render.resolution_x = resolution
        preview.render.resolution_y = resolution
        preview.render.resolution_percentage = 100
        preview.render.image_settings.file_format = "PNG"
        preview.render.film_transparent = False
        camera_data.type = projection
        camera_data.clip_start = max(extent / 10000, 0.001)
        camera_data.clip_end = extent * 10
        for view, direction in directions:
            camera.location = center + direction * extent * 2
            camera.rotation_euler = (-direction).to_track_quat("-Z", "Y").to_euler()
            local = camera.rotation_euler.to_matrix().transposed()
            projected = [local @ (p - center) for p in points]
            camera_data.ortho_scale = max(max(abs(p.x), abs(p.y)) for p in projected) * 2.25 or 1
            path = output / (view + ".png")
            preview.render.filepath = str(path)
            result = bpy.ops.render.render(write_still=True, scene=preview.name)
            require("FINISHED" in result and path.exists(), "RENDER_FAILED", "Preview render did not finish.")
            images.append({"view": view, "path": str(path)})
    finally:
        bpy.data.scenes.remove(preview)
        for copy in copies:
            bpy.data.objects.remove(copy, do_unlink=True)
        for snapshot in meshes:
            bpy.data.meshes.remove(snapshot)
        bpy.data.objects.remove(camera, do_unlink=True)
        bpy.data.cameras.remove(camera_data)
    return {
        "images": images,
        "objects": [o.name for o in targets],
        "shading": "solid",
        "projection": projection,
        "skipped_objects": skipped,
        "note": "Shape previews; materials and final lighting are not rendered.",
    }


ENGINES = {
    "EEVEE": ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"),
    "CYCLES": ("CYCLES",),
    "WORKBENCH": ("BLENDER_WORKBENCH",),
}


def _directions(views):
    out = []
    for i, view in enumerate(views):
        if isinstance(view, str):
            require(view in VIEWS, "INVALID_VIEW", "Named views: " + ", ".join(VIEWS))
            direction, label = Vector(VIEWS[view]), view
        else:
            direction, label = Vector(vector(view)), f"custom-{i + 1}"
        require(direction.length > 0, "INVALID_VIEW", "Direction must be nonzero.")
        out.append((label, direction.normalized()))
    return out


def _targets(names, include_children):
    found = []
    for name in dict.fromkeys(names):
        obj = object_by_name(name)
        found.append(obj)
        if include_children:
            found.extend(obj.children_recursive)
    unique = list(dict.fromkeys(found))
    return [o for o in unique if o.type in {"MESH", "CURVE", "SURFACE", "FONT", "META"}]


def _bounds(points):
    low = Vector(tuple(min(p[i] for p in points) for i in range(3)))
    high = Vector(tuple(max(p[i] for p in points) for i in range(3)))
    return low, high


def _set_engine(scene, engine):
    require(engine in ENGINES, "INVALID_ENGINE", "Engines: " + ", ".join(ENGINES))
    last = None
    for identifier in ENGINES[engine]:
        try:
            scene.render.engine = identifier
            return identifier
        except TypeError as exc:
            last = exc
    require(False, "ENGINE_UNAVAILABLE", f"{engine} is not available in this Blender: {last}")


def render(
    views=None,
    objects=None,
    include_children=False,
    arrange=None,
    gap=0.25,
    align="CENTER",
    resolution=768,
    aspect=1.0,
    projection="PERSP",
    fov_deg=30.0,
    fill=0.85,
    engine="EEVEE",
    samples=32,
    lighting="STUDIO",
    world_color=None,
    world_strength=1.0,
    view_transform="Standard",
    output_dir=None,
    prefix="render",
    eye=None,
):
    """Lit material renders of copies of chosen objects in a temporary scene. With eye, a perspective camera stands at that
    world point and looks along -view (a view vector still points from the subject toward the camera), so it can see an
    interior from inside; fill is then ignored."""
    views = views or ["front", "perspective"]
    require(isinstance(views, list) and 1 <= len(views) <= 6, "INVALID_VIEWS", "Choose 1-6 views.")
    directions = _directions(views)
    require(projection in {"ORTHO", "PERSP"}, "INVALID_PROJECTION", "Choose ORTHO or PERSP.")
    require(type(resolution) is int and 128 <= resolution <= 2048, "INVALID_RESOLUTION", "Use 128-2048 px.")
    require(type(aspect) in (int, float) and 0.25 <= aspect <= 4, "INVALID_ASPECT", "aspect is 0.25-4.")
    require(type(fov_deg) in (int, float) and 1 <= fov_deg <= 120, "INVALID_FOV", "fov_deg is 1-120.")
    require(type(fill) in (int, float) and 0.005 <= fill <= 1, "INVALID_FILL", "fill is 0.005-1.")
    require(type(samples) is int and 1 <= samples <= 4096, "INVALID_SAMPLES", "samples is 1-4096.")
    require(
        lighting in {"STUDIO", "WORLD"}, "INVALID_LIGHTING", "Choose STUDIO (three suns + world) or WORLD."
    )
    require(align in {"CENTER", "BOTTOM"}, "INVALID_ALIGN", "Choose CENTER or BOTTOM.")
    require(type(gap) in (int, float) and gap >= 0, "INVALID_GAP", "gap is a distance >= 0.")
    color = world_color if world_color is not None else [0.18, 0.18, 0.2]
    vector(color)
    require(type(world_strength) in (int, float) and world_strength >= 0, "INVALID_WORLD", "Bad strength.")
    require(
        isinstance(prefix, str) and prefix.replace("-", "").replace("_", "").isalnum(),
        "INVALID_PREFIX",
        "prefix uses letters, digits, - and _.",
    )
    if output_dir is not None:
        require(Path(output_dir).is_absolute(), "INVALID_PATH", "output_dir must be absolute.")
    if eye is not None:
        eye = Vector(vector(eye))
        require(projection == "PERSP", "INVALID_PROJECTION", "eye needs a PERSP camera.")
        require(arrange is None, "INVALID_ARGUMENT", "eye frames nothing: use objects, not arrange.")
    if arrange is not None:
        require(
            isinstance(arrange, list) and arrange and all(isinstance(g, list) and g for g in arrange),
            "INVALID_ARRANGE",
            "arrange is a list of groups, each a list of object names.",
        )
        groups = [_targets(g, include_children) for g in arrange]
    else:
        require(objects, "INVALID_ARGUMENT", "Supply objects or arrange groups.")
        groups = [_targets(objects, include_children)]
    require(all(groups), "NO_GEOMETRY", "Every group needs at least one drawable object.")
    if aspect >= 1:
        rx, ry = round(resolution * aspect), resolution
    else:
        rx, ry = resolution, round(resolution / aspect)
    require(max(rx, ry) <= 4096, "INVALID_RESOLUTION", "The longer side is at most 4096 px.")
    bpy.context.view_layer.update()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    scene = bpy.data.scenes.new("__AgentRender")
    camera_data = bpy.data.cameras.new("__AgentRenderCamera")
    camera = bpy.data.objects.new("__AgentRenderCamera", camera_data)
    world = bpy.data.worlds.new("__AgentRenderWorld")
    output = Path(tempfile.mkdtemp(prefix="blender-agent-render-"))
    copies, meshes, lights, light_data, images = [], [], [], [], []
    try:
        _set_engine(scene, engine)
        cursor = 0.0
        all_points = []
        for group in groups:
            group_copies = []
            for obj in group:
                evaluated = obj.evaluated_get(depsgraph)
                snapshot = bpy.data.meshes.new_from_object(
                    evaluated, preserve_all_data_layers=True, depsgraph=depsgraph
                )
                meshes.append(snapshot)
                copy = bpy.data.objects.new("__AgentRenderGeometry", snapshot)
                copies.append(copy)
                group_copies.append(copy)
                copy.matrix_world = evaluated.matrix_world.copy()
                for i, slot in enumerate(obj.material_slots):
                    if slot.link == "OBJECT" and i < len(copy.material_slots):
                        copy.material_slots[i].link = "OBJECT"
                        copy.material_slots[i].material = slot.material
                scene.collection.objects.link(copy)
            points = [c.matrix_world @ Vector(corner) for c in group_copies for corner in c.bound_box]
            require(points, "NO_GEOMETRY", "Objects have no usable bounds.")
            low, high = _bounds(points)
            if arrange is not None:
                width = high.x - low.x
                shift = Vector((cursor + width / 2, 0, 0)) - (low + high) / 2
                if align == "BOTTOM":
                    shift.z = -low.z
                for c in group_copies:
                    c.matrix_world.translation += shift
                points = [p + shift for p in points]
                cursor += width + gap
            all_points.extend(points)
        low, high = _bounds(all_points)
        center = (low + high) / 2
        extent = max((high - low).length, 1e-3)
        require(math.isfinite(extent), "INVALID_BOUNDS", "Geometry bounds must be finite.")
        scene.world = world
        if hasattr(world, "use_nodes"):
            world.use_nodes = True
        background = next((n for n in world.node_tree.nodes if n.type == "BACKGROUND"), None)
        if background is not None:
            background.inputs["Color"].default_value = (*color, 1)
            background.inputs["Strength"].default_value = world_strength
        scene.collection.objects.link(camera)
        scene.camera = camera
        scene.render.resolution_x, scene.render.resolution_y = rx, ry
        scene.render.resolution_percentage = 100
        scene.render.image_settings.file_format = "PNG"
        scene.render.film_transparent = False
        try:
            scene.view_settings.view_transform = view_transform
        except TypeError as exc:
            require(False, "INVALID_VIEW_TRANSFORM", str(exc))
        if hasattr(scene, "eevee") and hasattr(scene.eevee, "taa_render_samples"):
            scene.eevee.taa_render_samples = samples
        if hasattr(scene, "cycles"):
            scene.cycles.samples = samples
        camera_data.type = projection
        camera_data.sensor_fit = "VERTICAL"
        camera_data.angle_y = math.radians(fov_deg)
        frame_aspect = rx / ry
        for view, direction in directions:
            rotation = (-direction).to_track_quat("-Z", "Y")
            basis = rotation.to_matrix()
            local = basis.transposed()
            projected = [local @ (p - center) for p in all_points]
            half_w = max(abs(p.x) for p in projected)
            half_h = max(abs(p.y) for p in projected)
            depth = max(abs(p.z) for p in projected)
            half = max(half_h, half_w / frame_aspect, 1e-4) / fill
            if projection == "ORTHO":
                camera_data.ortho_scale = half * 2
                distance = depth + extent
            else:
                distance = half / math.tan(camera_data.angle_y / 2) + depth
            camera.location = center + direction * distance
            camera.rotation_euler = rotation.to_euler()
            camera_data.clip_start = max(distance * 1e-4, 1e-4)
            camera_data.clip_end = distance + depth * 4 + extent
            if eye is not None:   # stand at the eye, looking along -direction
                camera.location = eye
                camera_data.clip_start = 0.01
                camera_data.clip_end = (eye - center).length + extent * 4
            for light in lights:
                bpy.data.objects.remove(light, do_unlink=True)
            lights.clear()
            if lighting == "STUDIO":
                right, up, back = basis.col[0], basis.col[1], basis.col[2]
                for label, toward, energy in (
                    ("key", back * 0.8 + up * 0.75 - right * 0.6, 3.2),
                    ("fill", back * 0.9 + right * 0.8 - up * 0.15, 1.0),
                    ("rim", -back * 0.8 + up * 0.6 + right * 0.4, 2.4),
                ):
                    data = bpy.data.lights.new("__AgentRender" + label, "SUN")
                    data.energy = energy
                    data.angle = math.radians(8)
                    light_data.append(data)
                    light = bpy.data.objects.new("__AgentRender" + label, data)
                    light.rotation_euler = (-toward.normalized()).to_track_quat("-Z", "Y").to_euler()
                    scene.collection.objects.link(light)
                    lights.append(light)
            path = output / (prefix + "_" + view + ".png")
            scene.render.filepath = str(path)
            result = bpy.ops.render.render(write_still=True, scene=scene.name)
            require("FINISHED" in result and path.exists(), "RENDER_FAILED", "Render did not finish.")
            entry = {"view": view, "path": str(path)}
            if output_dir is not None:
                destination = Path(output_dir)
                destination.mkdir(parents=True, exist_ok=True)
                kept = destination / path.name
                kept.write_bytes(path.read_bytes())
                entry["saved"] = str(kept)
            images.append(entry)
    finally:
        for light in lights:
            bpy.data.objects.remove(light, do_unlink=True)
        for data in light_data:
            bpy.data.lights.remove(data)
        bpy.data.scenes.remove(scene)
        for copy in copies:
            bpy.data.objects.remove(copy, do_unlink=True)
        for snapshot in meshes:
            bpy.data.meshes.remove(snapshot)
        bpy.data.objects.remove(camera, do_unlink=True)
        bpy.data.cameras.remove(camera_data)
        bpy.data.worlds.remove(world)
    return {
        "images": images,
        "groups": [[o.name for o in g] for g in groups],
        "engine": engine,
        "projection": projection,
        "fill": fill,
        "eye": list(eye) if eye is not None else None,
        "resolution": [rx, ry],
        "note": "Lit material render of evaluated copies; the user's scenes and cameras are untouched.",
    }
