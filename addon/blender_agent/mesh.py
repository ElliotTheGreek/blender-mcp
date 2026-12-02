import hashlib
from array import array

import bpy
from mathutils import Vector

from . import modifiers
from .errors import require
from .scene import object_by_name, vector


def revision(mesh):
    digest = hashlib.sha256()
    for collection, field, width, kind in (
        (mesh.vertices, "co", 3, "f"),
        (mesh.edges, "vertices", 2, "i"),
        (mesh.loops, "vertex_index", 1, "i"),
        (mesh.polygons, "loop_total", 1, "i"),
    ):
        values = array(kind, [0]) * (len(collection) * width)
        collection.foreach_get(field, values)
        digest.update(values.tobytes())
    return digest.hexdigest()[:24]


def read_vertices(object, offset=0, limit=100):
    obj = object_by_name(object, mesh=True)
    require(obj.mode == "OBJECT", "WRONG_MODE", "Vertex inspection currently requires Object Mode.")
    require(
        type(offset) is int and offset >= 0 and type(limit) is int and 1 <= limit <= 1000,
        "INVALID_PAGE",
        "Use offset >= 0 and limit between 1 and 1000.",
    )
    vertices = obj.data.vertices
    return {
        "object": obj.name,
        "space": "LOCAL",
        "revision": revision(obj.data),
        "total": len(vertices),
        "vertices": [{"index": v.index, "position": list(v.co)} for v in vertices[offset : offset + limit]],
        "next_offset": offset + limit if offset + limit < len(vertices) else None,
    }


def move_vertices(object, indices, expected_revision, offset=None, positions=None, space="LOCAL"):
    obj = object_by_name(object, mesh=True, editable=True)
    mesh = obj.data
    require(obj.mode == "OBJECT", "WRONG_MODE", "Vertex editing currently requires Object Mode.")
    require(
        mesh.library is None and mesh.users == 1,
        "SHARED_DATA",
        "Vertex edits require local single-user mesh data.",
    )
    require(not mesh.shape_keys, "SHAPE_KEYS_PRESENT", "Use a shape-key-aware tool for this mesh (planned).")
    require(
        expected_revision == revision(mesh), "STALE_MESH", "Mesh changed. Read vertices again before editing."
    )
    require(
        isinstance(indices, list)
        and 0 < len(indices) <= 10000
        and len(set(indices)) == len(indices)
        and all(type(i) is int and 0 <= i < len(mesh.vertices) for i in indices),
        "INVALID_INDICES",
        "Supply unique vertex indices in range (maximum 10000).",
    )
    require(
        (offset is None) != (positions is None),
        "INVALID_ARGUMENT",
        "Supply either an offset or absolute positions.",
    )
    require(space in {"LOCAL", "WORLD"}, "INVALID_SPACE", "Choose LOCAL or WORLD.")
    if offset is not None:
        vector(offset)
    else:
        require(
            isinstance(positions, list) and len(positions) == len(indices),
            "INVALID_ARGUMENT",
            "One position per index is required.",
        )
        for point in positions:
            vector(point)
    transform = obj.matrix_world
    if space == "WORLD":
        require(
            abs(transform.determinant()) > 1e-12,
            "SINGULAR_TRANSFORM",
            "World-space edits require a nonzero object scale.",
        )
        inverse = transform.inverted()
    new = []
    for j, i in enumerate(indices):
        old = mesh.vertices[i].co.copy()
        position = transform @ old if space == "WORLD" else old
        changed = position + Vector(offset) if offset is not None else Vector(positions[j])
        new.append(inverse @ changed if space == "WORLD" else changed)
    for i, point in zip(indices, new):
        mesh.vertices[i].co = point
    mesh.update()
    return {"object": obj.name, "changed_vertices": len(indices), "revision": revision(mesh)}


def simplify(object, ratio, name="Agent Simplify", symmetry=False):
    require(
        type(ratio) in (int, float) and 0 < ratio <= 1,
        "INVALID_RATIO",
        "ratio must be greater than 0 and at most 1.",
    )
    object_by_name(object, mesh=True, editable=True)
    return modifiers.add(object, "DECIMATE", name, {"ratio": ratio, "use_symmetry": symmetry})


MAX_CREATE_VERTICES = 20000


def _index_list(values, count, minimum, label):
    require(
        isinstance(values, list)
        and len(values) >= minimum
        and all(type(i) is int and 0 <= i < count for i in values)
        and len(set(values)) == len(values),
        "INVALID_TOPOLOGY",
        f"Each {label} needs at least {minimum} distinct vertex indices in range.",
    )
    return values


def create(
    name,
    vertices,
    edges=None,
    faces=None,
    collection=None,
    parent=None,
    location=None,
    smooth=False,
):
    """Create a mesh object from explicit local coordinates, edges and faces."""
    require(isinstance(name, str) and name, "INVALID_NAME", "Supply an object name.")
    require(bpy.data.objects.get(name) is None, "NAME_CONFLICT", f"Object already exists: {name}")
    require(
        isinstance(vertices, list) and 0 < len(vertices) <= MAX_CREATE_VERTICES,
        "INVALID_TOPOLOGY",
        f"Supply 1-{MAX_CREATE_VERTICES} vertices.",
    )
    points = [tuple(vector(v)) for v in vertices]
    edges = [tuple(_index_list(e, len(points), 2, "edge")) for e in (edges or [])]
    require(all(len(e) == 2 for e in edges), "INVALID_TOPOLOGY", "Edges have exactly two indices.")
    faces = [tuple(_index_list(f, len(points), 3, "face")) for f in (faces or [])]
    require(type(smooth) is bool, "INVALID_ARGUMENT", "smooth is a boolean.")
    target = bpy.data.collections.get(collection) if collection else bpy.context.scene.collection
    require(target is not None, "COLLECTION_NOT_FOUND", f"Collection not found: {collection}")
    parent_obj = object_by_name(parent) if parent else None
    if location is not None:
        vector(location)
    mesh = bpy.data.meshes.new(name)
    try:
        mesh.from_pydata(points, edges, faces)
        corrected = mesh.validate(verbose=False)
        if smooth and len(mesh.polygons):
            mesh.shade_smooth()
        obj = bpy.data.objects.new(name, mesh)
    except Exception:
        bpy.data.meshes.remove(mesh)
        raise
    target.objects.link(obj)
    if parent_obj is not None:
        obj.parent = parent_obj
    if location is not None:
        obj.location = location
    bpy.context.view_layer.update()
    return {
        "object": obj.name,
        "collection": target.name,
        "parent": parent_obj.name if parent_obj else None,
        "vertices": len(mesh.vertices),
        "edges": len(mesh.edges),
        "faces": len(mesh.polygons),
        "validation_corrected": bool(corrected),
    }
