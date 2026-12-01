import bpy

from .errors import require
from .geometry import Snapshot


def inspect_groups(groups, unit_scale_mm):
    require(
        isinstance(groups, dict) and groups,
        "INVALID_GROUPS",
        "Provide semantic labels mapped to object/collection selections.",
    )
    output = {}
    for role, selection in groups.items():
        require(
            isinstance(selection, dict) and set(selection) <= {"objects", "collections"},
            "INVALID_SELECTOR",
            "Each group accepts objects and collections lists.",
        )
        names = set(selection.get("objects", []))
        for name in selection.get("collections", []):
            collection = bpy.data.collections.get(name)
            require(collection is not None, "COLLECTION_NOT_FOUND", f"Collection not found: {name}")
            names.update(o.name for o in collection.all_objects)
        entries = []
        for name in sorted(names):
            obj = bpy.data.objects.get(name)
            require(obj is not None, "OBJECT_NOT_FOUND", f"Object not found: {name}")
            info = {
                "object": obj.name,
                "type": obj.type,
                "parent": obj.parent.name if obj.parent else None,
                "display_type": obj.display_type,
                "hide_render": obj.hide_render,
                "boolean_dependencies": [],
            }
            for mod in obj.modifiers:
                if mod.type == "BOOLEAN":
                    info["boolean_dependencies"].append(
                        {
                            "modifier": mod.name,
                            "operation": mod.operation,
                            "operand_type": mod.operand_type,
                            "object": mod.object.name if mod.object else None,
                            "collection": mod.collection.name if mod.collection else None,
                            "viewport": mod.show_viewport,
                            "render": mod.show_render,
                        }
                    )
            if obj.type == "MESH":
                info["measurement"] = Snapshot(name, unit_scale_mm).summary()
            entries.append(info)
        output[role] = entries
    return {
        "groups": output,
        "unit_scale_mm": unit_scale_mm,
        "interpretation": "Labels are supplied by the caller; the server does not infer physical roles from names.",
    }
