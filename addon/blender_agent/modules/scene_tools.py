from ..catalog import Tool, array, boolean, integer, string, vector

TOOLS = [
    Tool(
        "scene_hierarchy",
        "Inspect all scenes, collections and objects. Follow next_offset; verify snapshot stays constant.",
        "scene:hierarchy",
        {"offset": integer(minimum=0, default=0), "limit": integer(minimum=1, maximum=500, default=100)},
    ),
    Tool(
        "object_inspect",
        "Inspect object transforms, modifier stack and mesh statistics.",
        "scene:inspect_object",
        {"object": string()},
        ("object",),
    ),
    Tool(
        "object_create",
        "Create a starter mesh primitive. Use operator tools for other primitives.",
        "scene:create_object",
        {"primitive": string(), "name": string()},
        ("primitive", "name"),
        True,
    ),
    Tool(
        "object_transform",
        "Set local position, Euler rotation (radians), or scale. Omitted fields remain unchanged.",
        "scene:transform",
        {"object": string(), "location": vector(), "rotation": vector(), "scale": vector()},
        ("object",),
        True,
    ),
    Tool(
        "collection_create",
        "Create a collection under an existing collection, or under the current scene root.",
        "scene:collection_create",
        {"name": string(), "parent": string()},
        ("name",),
        True,
    ),
    Tool(
        "collection_assign",
        "Link objects to a collection. exclusive=true removes their other collection memberships.",
        "scene:collection_assign",
        {"objects": array(string(), minItems=1), "collection": string(), "exclusive": boolean(default=False)},
        ("objects", "collection"),
        True,
    ),
    Tool(
        "collection_rename",
        "Rename an existing collection.",
        "scene:collection_rename",
        {"collection": string(), "name": string()},
        ("collection", "name"),
        True,
    ),
]
