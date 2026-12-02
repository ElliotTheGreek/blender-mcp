from ..catalog import Tool, array, boolean, integer, number, string, vector

TOOLS = [
    Tool(
        "mesh_vertices_read",
        "Read original mesh vertex positions and a revision token for subsequent edits.",
        "mesh:read_vertices",
        {"object": string(), "offset": integer(minimum=0), "limit": integer(minimum=1, maximum=1000)},
        ("object",),
    ),
    Tool(
        "mesh_vertices_move",
        "Move specified vertices using an offset or explicit positions. Refuses a stale mesh revision.",
        "mesh:move_vertices",
        {
            "object": string(),
            "indices": array(integer(minimum=0), minItems=1, maxItems=10000),
            "expected_revision": string(),
            "offset": vector(),
            "positions": array(vector()),
            "space": string(enum=["LOCAL", "WORLD"], default="LOCAL"),
        },
        ("object", "indices", "expected_revision"),
        True,
    ),
    Tool(
        "mesh_simplify",
        "Add an editable Decimate modifier. Does not destructively apply it.",
        "mesh:simplify",
        {
            "object": string(),
            "ratio": number(exclusiveMinimum=0, maximum=1),
            "name": string(),
            "symmetry": boolean(),
        },
        ("object", "ratio"),
        True,
    ),
    Tool(
        "mesh_create",
        "Create a mesh object from explicit local vertices, edges and faces (profiles, cross-sections, parts).",
        "mesh:create",
        {
            "name": string(),
            "vertices": array(vector(), minItems=1, maxItems=20000),
            "edges": array(array(integer(minimum=0), minItems=2, maxItems=2)),
            "faces": array(array(integer(minimum=0), minItems=3)),
            "collection": string(),
            "parent": string(),
            "location": vector(),
            "smooth": boolean(default=False),
        },
        ("name", "vertices"),
        True,
    ),
]
