import math
from contextlib import contextmanager

import bpy
from mathutils import Matrix

from .errors import require


def object_by_name(name, mesh=False, editable=False):
    obj = bpy.data.objects.get(name)
    require(obj is not None, "OBJECT_NOT_FOUND", f"Object not found: {name}")
    if mesh:
        require(obj.type == "MESH", "NOT_A_MESH", f"{name} is not a mesh.")
    if editable:
        require(
            obj.library is None or obj.override_library is not None,
            "LINKED_DATA",
            "Object is linked and not editable.",
        )
    return obj


def vector(value):
    require(
        isinstance(value, (list, tuple))
        and len(value) == 3
        and all(type(x) in (int, float) and math.isfinite(x) for x in value),
        "INVALID_VECTOR",
        "Expected three finite numbers.",
    )
    return value


def object_summary(obj):
    return {
        "name": obj.name,
        "type": obj.type,
        "parent": obj.parent.name if obj.parent else None,
        "collections": [c.name for c in obj.users_collection],
        "location": list(obj.location),
        "rotation": list(obj.rotation_euler),
        "scale": list(obj.scale),
        "dimensions": list(obj.dimensions),
        "linked": obj.library is not None,
        "modifiers": [{"name": m.name, "type": m.type} for m in obj.modifiers],
    }


def hierarchy(offset=0, limit=100):
    require(
        type(offset) is int and offset >= 0 and type(limit) is int and 1 <= limit <= 500,
        "INVALID_PAGE",
        "offset >= 0 and limit between 1 and 500 are required.",
    )
    # Flat records represent all collection links, not only one apparent parent.
    records = []
    for scene in sorted(bpy.data.scenes, key=lambda s: s.name):
        records.append(
            {
                "kind": "scene",
                "name": scene.name,
                "root_objects": [o.name for o in scene.collection.objects],
                "collections": [c.name for c in scene.collection.children],
            }
        )
    for collection in sorted(bpy.data.collections, key=lambda c: c.name):
        records.append(
            {
                "kind": "collection",
                "name": collection.name,
                "children": [c.name for c in collection.children],
                "objects": [o.name for o in collection.objects],
            }
        )
    for obj in sorted(bpy.data.objects, key=lambda o: o.name):
        records.append(
            {
                "kind": "object",
                "name": obj.name,
                "type": obj.type,
                "parent": obj.parent.name if obj.parent else None,
                "collections": [c.name for c in obj.users_collection],
            }
        )
    end = offset + limit
    import hashlib
    import json

    snapshot = hashlib.sha256(json.dumps(records, sort_keys=True).encode()).hexdigest()[:16]
    return {
        "records": records[offset:end],
        "total": len(records),
        "offset": offset,
        "next_offset": end if end < len(records) else None,
        "complete": end >= len(records),
        "snapshot": snapshot,
        "scope": "all scenes, collections and objects in the file",
    }


def inspect_object(object):
    obj = object_by_name(object)
    bpy.context.view_layer.update()
    result = object_summary(obj)
    if obj.type == "MESH":
        result["mesh"] = {
            "vertices": len(obj.data.vertices),
            "edges": len(obj.data.edges),
            "faces": len(obj.data.polygons),
            "users": obj.data.users,
        }
    return result


@contextmanager
def active_object(obj):
    require(
        bpy.context.mode == "OBJECT", "WRONG_MODE", "Switch Blender to Object Mode before this operation."
    )
    require(
        obj.name in bpy.context.view_layer.objects,
        "NOT_IN_VIEW_LAYER",
        "Object is outside the current view layer.",
    )
    previous = bpy.context.view_layer.objects.active
    selected = list(bpy.context.selected_objects)
    try:
        for item in selected:
            item.select_set(False)
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        with bpy.context.temp_override(
            object=obj, active_object=obj, selected_objects=[obj], selected_editable_objects=[obj]
        ):
            yield
    finally:
        obj.select_set(False)
        for item in selected:
            item.select_set(True)
        bpy.context.view_layer.objects.active = previous


def create_object(primitive, name):
    require(
        name and bpy.data.objects.get(name) is None, "NAME_CONFLICT", "Choose a nonempty, unused object name."
    )
    require(bpy.context.mode == "OBJECT", "WRONG_MODE", "Object creation requires Object Mode.")
    operators = {
        n.removeprefix("primitive_").removesuffix("_add"): getattr(bpy.ops.mesh, n)
        for n in dir(bpy.ops.mesh)
        if n.startswith("primitive_") and n.endswith("_add")
    }
    require(primitive in operators, "INVALID_PRIMITIVE", "Available mesh primitives: " + ", ".join(operators))
    selected, active = list(bpy.context.selected_objects), bpy.context.view_layer.objects.active
    operators[primitive]()
    obj = bpy.context.object
    obj.name = name
    obj.select_set(False)
    for item in selected:
        item.select_set(True)
    bpy.context.view_layer.objects.active = active
    return object_summary(obj)


def transform(object, location=None, rotation=None, scale=None):
    obj = object_by_name(object, editable=True)
    updates = {
        k: vector(v)
        for k, v in (("location", location), ("rotation_euler", rotation), ("scale", scale))
        if v is not None
    }
    require(updates, "INVALID_ARGUMENT", "Supply location, rotation or scale.")
    if rotation is not None:
        require(
            obj.rotation_mode not in {"QUATERNION", "AXIS_ANGLE"},
            "ROTATION_MODE",
            "This starter accepts Euler rotation in radians; object currently uses another rotation mode.",
        )
    for key, value in updates.items():
        setattr(obj, key, value)
    bpy.context.view_layer.update()
    return object_summary(obj)


def collection_create(name, parent=None):
    require(
        name and bpy.data.collections.get(name) is None, "NAME_CONFLICT", "Choose an unused collection name."
    )
    target = bpy.data.collections.get(parent) if parent else bpy.context.scene.collection
    require(target is not None, "COLLECTION_NOT_FOUND", "Parent collection was not found.")
    collection = bpy.data.collections.new(name)
    try:
        target.children.link(collection)
    except Exception:
        bpy.data.collections.remove(collection)
        raise
    return {"collection": collection.name, "parent": target.name}


def collection_assign(objects, collection, exclusive=False):
    target = bpy.data.collections.get(collection)
    require(target is not None, "COLLECTION_NOT_FOUND", f"Collection not found: {collection}")
    require(objects, "INVALID_ARGUMENT", "Supply object names.")
    resolved = [object_by_name(name, editable=True) for name in dict.fromkeys(objects)]
    before = [(obj, list(obj.users_collection)) for obj in resolved]
    try:
        for obj in resolved:
            if obj.name not in target.objects:
                target.objects.link(obj)
            if exclusive:
                for old in list(obj.users_collection):
                    if old != target:
                        old.objects.unlink(obj)
    except Exception:
        for obj, originals in before:
            for old in originals:
                if obj.name not in old.objects:
                    old.objects.link(obj)
            for current in list(obj.users_collection):
                if current not in originals:
                    current.objects.unlink(obj)
        raise
    return {"collection": target.name, "objects": [o.name for o in resolved], "exclusive": exclusive}


def collection_rename(collection, name):
    target = bpy.data.collections.get(collection)
    require(target is not None, "COLLECTION_NOT_FOUND", "Collection was not found.")
    require(
        name and (bpy.data.collections.get(name) in (None, target)),
        "NAME_CONFLICT",
        "Name is already in use.",
    )
    target.name = name
    return {"collection": target.name}


def armature_bones(object, names=None, pose=False, offset=0, limit=200):
    """World-space bone heads/tails of one armature, rest pose unless pose=True."""
    obj = object_by_name(object)
    require(obj.type == "ARMATURE", "NOT_AN_ARMATURE", f"{object} is not an armature.")
    require(isinstance(offset, int) and offset >= 0, "INVALID_OFFSET", "offset must be >= 0.")
    require(isinstance(limit, int) and 1 <= limit <= 500, "INVALID_LIMIT", "limit must be 1..500.")
    bpy.context.view_layer.update()
    bones = list(obj.data.bones)
    missing = []
    if names is not None:
        require(
            isinstance(names, list) and all(isinstance(n, str) for n in names),
            "INVALID_NAMES",
            "names must be a list of bone names.",
        )
        found = {b.name: b for b in bones}
        missing = [n for n in names if n not in found]
        bones = [found[n] for n in names if n in found]
    world = obj.matrix_world
    records = []
    for bone in bones[offset : offset + limit]:
        if pose:
            source = obj.pose.bones[bone.name]
            head, tail = world @ source.head, world @ source.tail
        else:
            head, tail = world @ bone.head_local, world @ bone.tail_local
        records.append(
            {
                "name": bone.name,
                "parent": bone.parent.name if bone.parent else None,
                "head": list(head),
                "tail": list(tail),
                "length": (tail - head).length,
                "deform": bone.use_deform,
            }
        )
    end = offset + len(records)
    return {
        "armature": obj.name,
        "space": "world",
        "pose": bool(pose),
        "bones": records,
        "missing": missing,
        "total": len(bones),
        "offset": offset,
        "next_offset": end if end < len(bones) else None,
    }


EMPTY_DISPLAYS = {"PLAIN_AXES", "ARROWS", "SINGLE_ARROW", "CIRCLE", "CUBE", "SPHERE", "CONE"}


def create_empty(
    name, collection=None, parent=None, location=None, rotation=None, display="PLAIN_AXES", size=1.0
):
    """An empty (a grouping or pivot node) without touching selection or the active collection."""
    require(
        isinstance(name, str) and name and bpy.data.objects.get(name) is None,
        "NAME_CONFLICT",
        "Choose a nonempty, unused object name.",
    )
    target = bpy.data.collections.get(collection) if collection else bpy.context.scene.collection
    require(target is not None, "COLLECTION_NOT_FOUND", f"Collection not found: {collection}")
    parent_obj = object_by_name(parent) if parent else None
    require(
        display in EMPTY_DISPLAYS, "INVALID_DISPLAY", "Display types: " + ", ".join(sorted(EMPTY_DISPLAYS))
    )
    require(type(size) in (int, float) and 0 < size < 1e6, "INVALID_SIZE", "size must be positive.")
    for value in (location, rotation):
        if value is not None:
            vector(value)
    obj = bpy.data.objects.new(name, None)
    obj.empty_display_type = display
    obj.empty_display_size = size
    target.objects.link(obj)
    if parent_obj is not None:
        obj.parent = parent_obj
    if location is not None:
        obj.location = location
    if rotation is not None:
        obj.rotation_euler = rotation
    bpy.context.view_layer.update()
    return object_summary(obj)


def parent_objects(objects, parent=None, keep_transform=True):
    """Set (or clear, with parent omitted) the parent of explicit objects."""
    require(isinstance(objects, list) and objects, "INVALID_ARGUMENT", "Supply object names.")
    children = [object_by_name(n, editable=True) for n in dict.fromkeys(objects)]
    new_parent = object_by_name(parent) if parent else None
    if new_parent is not None:
        for child in children:
            require(child != new_parent, "PARENT_CYCLE", "An object cannot parent itself.")
            up = new_parent
            while up is not None:
                require(up != child, "PARENT_CYCLE", f"{child.name} is an ancestor of {new_parent.name}.")
                up = up.parent
    bpy.context.view_layer.update()
    for child in children:
        world = child.matrix_world.copy()
        child.parent = new_parent
        child.matrix_parent_inverse = Matrix()
        if keep_transform:
            bpy.context.view_layer.update()
            child.matrix_world = world
    bpy.context.view_layer.update()
    return {"parent": new_parent.name if new_parent else None, "objects": [c.name for c in children]}
