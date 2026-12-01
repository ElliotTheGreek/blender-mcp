from ..catalog import Tool, array, integer, number, string, vector

DOMAIN = "mesh"
TOOLS = [
    Tool(
        "mesh_components",
        "Inspect disconnected source mesh islands and physical bounds, with revision and pagination.",
        "components:inspect",
        {
            "object": string(),
            "unit_scale_mm": number(exclusiveMinimum=0),
            "offset": integer(minimum=0),
            "limit": integer(minimum=1, maximum=1000),
            "bounds_mm": array(vector(), minItems=2, maxItems=2),
            "match": string(enum=["OVERLAP", "CONTAINED"]),
        },
        ("object", "unit_scale_mm"),
    ),
    Tool(
        "mesh_components_remove",
        "Remove explicitly selected source mesh islands after revision validation. Duplicate first to preserve references.",
        "components:remove",
        {
            "object": string(),
            "components": array(integer(minimum=0), minItems=1),
            "expected_revision": string(),
        },
        ("object", "components", "expected_revision"),
        True,
    ),
]
