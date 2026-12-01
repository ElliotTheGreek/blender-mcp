"""Editable extruded profiles in explicit physical units; no product-specific recipes."""

import json
import math
import struct
from collections import Counter
from pathlib import Path

import bmesh
import bpy
from mathutils import Euler, Vector

from .errors import require
from .geometry import Snapshot
from .scene import object_by_name, object_summary, vector

RECIPE = "blender_agent_solid"


def positive(value, label):
    require(
        type(value) in (int, float) and math.isfinite(value) and value > 0,
        "INVALID_DIMENSION",
        f"{label} must be positive and finite.",
    )
    return value


def profile_points(profile):
    require(isinstance(profile, dict), "INVALID_PROFILE", "Supply a profile object.")
    kind = profile.get("type")
    if kind == "rectangle":
        w = positive(profile.get("width_mm"), "width_mm")
        h = positive(profile.get("height_mm"), "height_mm")
        r = profile.get("radius_mm", 0)
        require(
            type(r) in (int, float) and math.isfinite(r) and 0 <= r <= min(w, h) / 2,
            "INVALID_RADIUS",
            "Radius must fit inside the profile.",
        )
        if r == 0:
            points = [(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)]
        else:
            segments = profile.get("segments", 8)
            require(
                type(segments) is int and 1 <= segments <= 128,
                "INVALID_SEGMENTS",
                "Use 1-128 corner segments.",
            )
            points = []
            for cx, cy, angle in [
                (w / 2 - r, h / 2 - r, 0),
                (-w / 2 + r, h / 2 - r, 90),
                (-w / 2 + r, -h / 2 + r, 180),
                (w / 2 - r, -h / 2 + r, 270),
            ]:
                for i in range(segments + 1):
                    a = math.radians(angle + i * 90 / segments)
                    point = (cx + r * math.cos(a), cy + r * math.sin(a))
                    if not points or math.dist(points[-1], point) > 1e-9:
                        points.append(point)
    elif kind == "circle":
        r = positive(profile.get("radius_mm"), "radius_mm")
        segments = profile.get("segments", 48)
        require(
            type(segments) is int and 3 <= segments <= 512, "INVALID_SEGMENTS", "Use 3-512 circle segments."
        )
        points = [
            (r * math.cos(i * 2 * math.pi / segments), r * math.sin(i * 2 * math.pi / segments))
            for i in range(segments)
        ]
    elif kind == "polygon":
        points = profile.get("points_mm")
        require(
            isinstance(points, list) and 3 <= len(points) <= 512,
            "INVALID_PROFILE",
            "Use 3-512 polygon points.",
        )
        require(
            all(
                isinstance(p, (list, tuple))
                and len(p) == 2
                and all(type(x) in (int, float) and math.isfinite(x) for x in p)
                for p in points
            ),
            "INVALID_PROFILE",
            "Points must be finite XY pairs.",
        )
        points = [tuple(p) for p in points]
    else:
        require(False, "INVALID_PROFILE", "Profile type must be rectangle, circle, or polygon.")
    if math.dist(points[0], points[-1]) < 1e-9:
        points.pop()
    require(
        all(math.dist(a, b) > 1e-8 for a, b in zip(points, points[1:] + points[:1])),
        "INVALID_PROFILE",
        "Profile has a zero-length edge.",
    )
    from mathutils.geometry import intersect_line_line_2d

    n = len(points)
    for i in range(n):
        for j in range(i + 1, n):
            if j == i + 1 or (i == 0 and j == n - 1):
                continue
            hit = intersect_line_line_2d(
                Vector(points[i]), Vector(points[(i + 1) % n]), Vector(points[j]), Vector(points[(j + 1) % n])
            )
            require(hit is None, "INVALID_PROFILE", "Profile edges intersect.")
    area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(points, points[1:] + points[:1])) / 2
    require(abs(area) > 1e-8, "INVALID_PROFILE", "Profile has zero area.")
    return points if area > 0 else list(reversed(points))


def mesh_for(name, profile, depth_mm, unit_scale_mm):
    positive(depth_mm, "depth_mm")
    positive(unit_scale_mm, "unit_scale_mm")
    points = profile_points(profile)
    n = len(points)
    vertices = [
        (x / unit_scale_mm, y / unit_scale_mm, z / unit_scale_mm)
        for z in [-depth_mm / 2, depth_mm / 2]
        for x, y in points
    ]
    faces = [tuple(reversed(range(n))), tuple(range(n, 2 * n))]
    faces += [(i, (i + 1) % n, (i + 1) % n + n, i + n) for i in range(n)]
    mesh = bpy.data.meshes.new(name)
    try:
        mesh.from_pydata(vertices, [], faces)
        mesh.update()
    except Exception:
        bpy.data.meshes.remove(mesh)
        raise
    return mesh


def create(name, profile, depth_mm, unit_scale_mm, position_mm, rotation=None, collection=None, color=None):
    require(
        isinstance(name, str) and name and bpy.data.objects.get(name) is None,
        "NAME_CONFLICT",
        "Choose an unused object name.",
    )
    position = vector(position_mm)
    rotation = vector(rotation or [0, 0, 0])
    target = bpy.data.collections.get(collection) if collection else bpy.context.scene.collection
    require(target is not None, "COLLECTION_NOT_FOUND", "Target collection does not exist.")
    if color is not None:
        require(
            isinstance(color, list)
            and len(color) == 4
            and all(type(x) in (int, float) and math.isfinite(x) and 0 <= x <= 1 for x in color),
            "INVALID_COLOR",
            "Use four RGBA values from 0 to 1.",
        )
    mesh = mesh_for(name, profile, depth_mm, unit_scale_mm)
    obj = None
    try:
        obj = bpy.data.objects.new(name, mesh)
        target.objects.link(obj)
        obj.location = [x / unit_scale_mm for x in position]
        obj.rotation_euler = rotation
        if color is not None:
            obj.color = color
        obj[RECIPE] = json.dumps({"profile": profile, "depth_mm": depth_mm, "unit_scale_mm": unit_scale_mm})
        bpy.context.view_layer.update()
        return object_summary(obj)
    except Exception:
        if obj is not None:
            bpy.data.objects.remove(obj, do_unlink=True)
        if mesh.users == 0:
            bpy.data.meshes.remove(mesh)
        raise


def inspect_solid(object):
    obj = object_by_name(object, mesh=True)
    require(RECIPE in obj, "NOT_PARAMETRIC_SOLID", "Object was not created by solid_create.")
    return {"object": object_summary(obj), "parameters": json.loads(obj[RECIPE])}


def update(object, profile=None, depth_mm=None):
    obj = object_by_name(object, mesh=True, editable=True)
    require(RECIPE in obj, "NOT_PARAMETRIC_SOLID", "Object was not created by solid_create.")
    require(
        obj.data.users == 1 and obj.data.shape_keys is None,
        "SHARED_OR_SHAPED_MESH",
        "Require single-user mesh without shape keys.",
    )
    recipe = json.loads(obj[RECIPE])
    if profile is not None:
        recipe["profile"] = profile
    if depth_mm is not None:
        recipe["depth_mm"] = depth_mm
    replacement = mesh_for(obj.name, **recipe)
    old = obj.data
    obj.data = replacement
    obj[RECIPE] = json.dumps(recipe)
    bpy.data.meshes.remove(old)
    bpy.context.view_layer.update()
    return inspect_solid(object)


def stl_records(points, faces, rotation, shift, weld_tolerance_mm=0):
    """Validate the actual float32 triangles, optionally cleaning an export-only copy."""
    transformed = [rotation @ p + shift for p in points]
    source_count = len(faces)
    if weld_tolerance_mm:
        bm = bmesh.new()
        try:
            vertices = [bm.verts.new(p) for p in transformed]
            for face in faces:
                bm.faces.new([vertices[i] for i in face])
            bmesh.ops.remove_doubles(bm, verts=list(bm.verts), dist=weld_tolerance_mm)
            bmesh.ops.dissolve_degenerate(bm, edges=list(bm.edges), dist=weld_tolerance_mm)
            bmesh.ops.triangulate(bm, faces=list(bm.faces))
            triangles = [tuple(tuple(v.co) for v in face.verts) for face in bm.faces]
        finally:
            bm.free()
    else:
        triangles = [tuple(tuple(transformed[i]) for i in face) for face in faces]
    records, edges, directions = [], Counter(), Counter()
    volume = 0.0
    degenerate = 0
    for tri in triangles:
        a, b, c = [struct.unpack("<3f", struct.pack("<3f", *p)) for p in tri]
        u, v = [b[k] - a[k] for k in range(3)], [c[k] - a[k] for k in range(3)]
        cross = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
        length = math.sqrt(sum(x * x for x in cross))
        if length == 0:
            degenerate += 1
            continue
        volume += sum(a[k] * cross[k] for k in range(3)) / 6
        normal = tuple(x / length for x in cross)
        records.append(struct.pack("<12fH", *normal, *a, *b, *c, 0))
        for first, second in ((a, b), (b, c), (c, a)):
            edge = tuple(sorted((first, second)))
            edges[edge] += 1
            directions[edge] += 1 if first < second else -1
    bad_edges = sum(count != 2 or directions[edge] != 0 for edge, count in edges.items())
    require(
        records and not bad_edges and volume > 0 and (not degenerate or weld_tolerance_mm > 0),
        "STL_PRECISION_TOPOLOGY",
        "Transformed float32 STL is not a closed oriented solid. Inspect geometry or choose an explicit export-only weld tolerance.",
        degenerate_triangles=degenerate,
        invalid_edges=bad_edges,
    )
    return records, {
        "source_triangles": source_count,
        "triangles": len(records),
        "weld_tolerance_mm": weld_tolerance_mm,
        "discarded_zero_area_triangles": degenerate,
        "signed_volume_mm3": volume,
        "serialized_topology_valid": True,
    }


def export_stl(exports, unit_scale_mm, weld_tolerance_mm=0):
    """Write each evaluated object as an independent binary STL, in millimeters."""
    positive(unit_scale_mm, "unit_scale_mm")
    require(
        type(weld_tolerance_mm) in (int, float)
        and math.isfinite(weld_tolerance_mm)
        and weld_tolerance_mm >= 0,
        "INVALID_TOLERANCE",
        "Export weld tolerance must be finite and nonnegative millimeters; zero disables cleanup.",
    )
    require(
        isinstance(exports, list) and exports,
        "INVALID_EXPORT",
        "Supply exports with object and absolute path.",
    )
    targets = []
    for entry in exports:
        path = Path(entry["path"])
        require(
            path.is_absolute() and path.suffix.lower() == ".stl" and path.parent.is_dir(),
            "INVALID_PATH",
            "Provide an absolute .stl path in an existing directory.",
        )
        require(
            not path.exists() and path not in [x[0] for x in targets],
            "FILE_EXISTS",
            "Export refuses overwrites or duplicate paths.",
        )
        snapshot = Snapshot(entry["object"], unit_scale_mm)
        require(
            snapshot.closed and snapshot.signed_volume > 0,
            "NON_SOLID_EXPORT",
            "Export requires a closed, consistently oriented positive-volume mesh.",
            object=entry["object"],
        )
        rotation = Euler(vector(entry.get("rotation", [0, 0, 0])), "XYZ").to_matrix()
        shift = Vector(vector(entry.get("translation_mm", [0, 0, 0])))
        records, validation = stl_records(snapshot.points, snapshot.faces, rotation, shift, weld_tolerance_mm)
        targets.append((path, snapshot.name, records, validation))
    output = []
    for path, name, records, validation in targets:
        # Exclusive creation keeps the no-overwrite promise even if another process races us.
        try:
            with path.open("xb") as stream:
                stream.write(b"Blender Agent evaluated mesh in millimeters".ljust(80, b"\0"))
                stream.write(struct.pack("<I", len(records)))
                stream.writelines(records)
            output.append({"object": name, "path": str(path), **validation})
        except Exception as exc:
            from .errors import AgentError

            raise AgentError("EXPORT_PARTIAL", str(exc), completed=output, failed_path=str(path)) from exc
    return {
        "exports": output,
        "units": "millimeters",
        "note": "Mesh validity does not prove manufacturability or fit.",
    }
