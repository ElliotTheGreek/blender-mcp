from ..catalog import Tool, boolean, number, string, vector

DOMAIN = "scene"
TOOLS = [
    Tool(
        "object_translate",
        "Translate an object in world space by an explicit millimeter vector.",
        "editing:translate",
        {"object": string(), "delta_mm": vector(), "unit_scale_mm": number(exclusiveMinimum=0)},
        ("object", "delta_mm", "unit_scale_mm"),
        True,
    ),
    Tool(
        "object_resize",
        "Set dimensions along the object's local axes in millimeters. Scaling is around its origin.",
        "editing:resize",
        {"object": string(), "dimensions_mm": vector(), "unit_scale_mm": number(exclusiveMinimum=0)},
        ("object", "dimensions_mm", "unit_scale_mm"),
        True,
    ),
    Tool(
        "object_duplicate",
        "Duplicate an object, optionally with independent geometry data.",
        "editing:duplicate",
        {"object": string(), "name": string(), "independent_mesh": boolean(default=True)},
        ("object", "name"),
        True,
    ),
    Tool(
        "object_rename",
        "Rename an object to an unused name.",
        "editing:rename",
        {"object": string(), "name": string()},
        ("object", "name"),
        True,
    ),
    Tool(
        "collection_reparent",
        "Link a collection beneath another; optionally unlink one prior parent. Rejects cycles.",
        "editing:reparent_collection",
        {"collection": string(), "parent": string(), "previous_parent": string()},
        ("collection", "parent"),
        True,
    ),
]
