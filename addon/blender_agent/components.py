"""Revision-checked inspection and removal of disconnected source mesh islands."""

import math

import bmesh
import bpy

from .errors import require
from .geometry import bounds
from .mesh import revision
from .scene import object_by_name


def islands(mesh):
    parent = list(range(len(mesh.vertices)))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for edge in mesh.edges:
        a, b = edge.vertices
        parent[root(a)] = root(b)
    groups = {}
    for i in range(len(parent)):
        groups.setdefault(root(i), []).append(i)
    return sorted(groups.values(), key=lambda group: group[0])


def inspect(object, unit_scale_mm, offset=0, limit=100, bounds_mm=None, match="OVERLAP"):
    obj = object_by_name(object, mesh=True)
    require(obj.mode == "OBJECT", "WRONG_MODE", "Inspect source components in Object Mode.")
    require(
        type(unit_scale_mm) in (float, int) and math.isfinite(unit_scale_mm) and unit_scale_mm > 0,
        "INVALID_UNITS",
        "Supply positive finite millimeters per Blender unit.",
    )
    require(
        type(offset) is int and offset >= 0 and type(limit) is int and 1 <= limit <= 1000,
        "INVALID_PAGE",
        "Use offset >= 0 and limit 1-1000.",
    )
    require(match in {"OVERLAP", "CONTAINED"}, "INVALID_MATCH", "Use OVERLAP or CONTAINED.")
    if bounds_mm is not None:
        require(
            isinstance(bounds_mm, list)
            and len(bounds_mm) == 2
            and all(
                isinstance(row, list)
                and len(row) == 3
                and all(type(v) in (float, int) and math.isfinite(v) for v in row)
                for row in bounds_mm
            )
            and all(bounds_mm[0][i] <= bounds_mm[1][i] for i in range(3)),
            "INVALID_BOUNDS",
            "Supply two finite ordered XYZ corners in millimeters.",
        )
    groups = islands(obj.data)
    membership = {vertex: index for index, group in enumerate(groups) for vertex in group}
    faces = [0] * len(groups)
    for face in obj.data.polygons:
        faces[membership[face.vertices[0]]] += 1
    records = []
    for index, group in enumerate(groups):
        box = bounds([obj.matrix_world @ obj.data.vertices[i].co * unit_scale_mm for i in group])
        if bounds_mm is not None:
            if match == "CONTAINED":
                keep = all(bounds_mm[0][i] <= box[0][i] and box[1][i] <= bounds_mm[1][i] for i in range(3))
            else:
                keep = all(bounds_mm[0][i] <= box[1][i] and box[0][i] <= bounds_mm[1][i] for i in range(3))
            if not keep:
                continue
        records.append({"component": index, "vertices": len(group), "faces": faces[index], "bounds_mm": box})
    return {
        "object": obj.name,
        "revision": revision(obj.data),
        "component_count": len(groups),
        "total_matches": len(records),
        "components": records[offset : offset + limit],
        "next_offset": offset + limit if offset + limit < len(records) else None,
        "geometry": "source mesh connectivity; modifiers excluded; no coordinate welding",
    }


def remove(object, components, expected_revision):
    obj = object_by_name(object, mesh=True, editable=True)
    mesh = obj.data
    require(obj.mode == "OBJECT", "WRONG_MODE", "Remove source components in Object Mode.")
    require(mesh.library is None and mesh.users == 1, "SHARED_DATA", "Use a local single-user mesh.")
    require(not mesh.shape_keys, "SHAPE_KEYS_PRESENT", "Shape-key meshes need a dedicated workflow.")
    require(revision(mesh) == expected_revision, "STALE_MESH", "Reinspect source components before editing.")
    groups = islands(mesh)
    require(
        isinstance(components, list)
        and components
        and len(set(components)) == len(components)
        and all(type(i) is int and 0 <= i < len(groups) for i in components),
        "INVALID_COMPONENTS",
        "Supply unique component indices from this mesh revision.",
    )
    selected = {i for component in components for i in groups[component]}
    require(
        len(selected) < len(mesh.vertices), "EMPTY_RESULT", "Use object deletion to remove the entire object."
    )
    replacement = mesh.copy()
    edit = bmesh.new()
    try:
        edit.from_mesh(replacement)
        edit.verts.ensure_lookup_table()
        bmesh.ops.delete(edit, geom=[edit.verts[i] for i in sorted(selected)], context="VERTS")
        edit.to_mesh(replacement)
        replacement.update()
        obj.data = replacement
    except Exception:
        if replacement.users == 0:
            bpy.data.meshes.remove(replacement)
        raise
    finally:
        edit.free()
    return {
        "object": obj.name,
        "removed_components": components,
        "removed_vertices": len(selected),
        "revision": revision(replacement),
        "remaining_components": len(groups) - len(components),
        "note": "Source mesh edited. Modifiers retained. Blender may regenerate derived normals.",
    }
