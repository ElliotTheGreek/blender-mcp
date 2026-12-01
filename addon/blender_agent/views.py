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
