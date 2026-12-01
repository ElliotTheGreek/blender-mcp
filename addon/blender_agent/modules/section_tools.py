from ..catalog import Tool, integer, number, string, vector

DOMAIN = "assembly"
TOOLS = [
    Tool(
        "mesh_planes",
        "Find dominant planar surfaces by area to choose cross-section planes from actual geometry.",
        "sections:planes",
        {
            "object": string(),
            "unit_scale_mm": number(exclusiveMinimum=0),
            "distance_tolerance_mm": number(exclusiveMinimum=0),
            "normal_tolerance": number(exclusiveMinimum=0, exclusiveMaximum=1),
            "limit": integer(minimum=1, maximum=1000),
        },
        ("object", "unit_scale_mm", "distance_tolerance_mm", "normal_tolerance"),
    ),
    Tool(
        "mesh_section",
        "Intersect evaluated geometry with a plane; measure closed loops and circle-fit candidates for holes.",
        "sections:section",
        {
            "object": string(),
            "origin_mm": vector(),
            "normal": vector(),
            "unit_scale_mm": number(exclusiveMinimum=0),
            "tolerance_mm": number(exclusiveMinimum=0),
            "limit": integer(minimum=1, maximum=2000),
        },
        ("object", "origin_mm", "normal", "unit_scale_mm", "tolerance_mm"),
    ),
]
