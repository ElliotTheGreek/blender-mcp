import bpy
from mathutils import Vector

from .errors import require
from .scene import object_by_name, vector


def translate(object, delta_mm, unit_scale_mm):
    obj = object_by_name(object, editable=True)
    require(unit_scale_mm > 0, "INVALID_UNITS", "Supply millimeters per Blender unit.")
    delta = Vector(vector(delta_mm)) / unit_scale_mm
    matrix = obj.matrix_world.copy()
    matrix.translation += delta
    obj.matrix_world = matrix
    bpy.context.view_layer.update()
    return {"object": obj.name, "world_location_mm": list(obj.matrix_world.translation * unit_scale_mm)}


def resize(object, dimensions_mm, unit_scale_mm):
    obj = object_by_name(object, editable=True)
    require(unit_scale_mm > 0, "INVALID_UNITS", "Supply millimeters per Blender unit.")
    dimensions = vector(dimensions_mm)
    require(
        all(x > 0 for x in dimensions) and all(d > 0 for d in obj.dimensions),
        "INVALID_DIMENSIONS",
        "Dimensions must be positive; flat geometry requires mesh editing instead.",
    )
    obj.dimensions = Vector(dimensions) / unit_scale_mm
    bpy.context.view_layer.update()
    return {
        "object": obj.name,
        "local_axes_dimensions_mm": list(obj.dimensions * unit_scale_mm),
        "note": "Resizes around the object's origin. Re-measure evaluated world bounds and clearances afterward.",
    }


def duplicate(object, name, independent_mesh=True):
    original = object_by_name(object)
    require(name and bpy.data.objects.get(name) is None, "NAME_CONFLICT", "Choose a new object name.")
    copy = original.copy()
    copy.name = name
    if copy.data is not None and independent_mesh:
        copy.data = copy.data.copy()
    for collection in original.users_collection or [bpy.context.scene.collection]:
        collection.objects.link(copy)
    return {"object": copy.name, "source": original.name, "independent_data": independent_mesh}


def rename(object, name):
    obj = object_by_name(object, editable=True)
    require(
        name and bpy.data.objects.get(name) in (None, obj), "NAME_CONFLICT", "Choose an unused object name."
    )
    obj.name = name
    return {"object": obj.name}


def reparent_collection(collection, parent, previous_parent=None):
    child = bpy.data.collections.get(collection)
    target = bpy.data.collections.get(parent)
    require(child is not None and target is not None, "COLLECTION_NOT_FOUND", "Both collections must exist.")
    descendants, stack = set(), [child]
    while stack:
        current = stack.pop()
        if current not in descendants:
            descendants.add(current)
            stack.extend(current.children)
    require(target not in descendants, "COLLECTION_CYCLE", "Cannot parent a collection beneath itself.")
    old = bpy.data.collections.get(previous_parent) if previous_parent else None
    if previous_parent:
        require(
            old is not None and child.name in old.children,
            "INVALID_PARENT",
            "Previous parent must contain this collection.",
        )
    if child.name not in target.children:
        target.children.link(child)
    if old and old != target:
        old.children.unlink(child)
    return {
        "collection": child.name,
        "parent": target.name,
        "unlinked_parent": old.name if old and old != target else None,
    }
