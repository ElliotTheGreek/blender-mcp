from ..catalog import Tool, array, integer, mapping, number, string

UNITS = number(
    "Millimeters per Blender coordinate unit. Confirm from the scene/user; never assume.", exclusiveMinimum=0
)
TOOLS = [
    Tool(
        "mesh_diagnostics",
        "Locate degenerate triangles and topology defects in the evaluated mesh, in world millimeters.",
        "geometry:diagnostics",
        {"object": string(), "unit_scale_mm": UNITS, "limit": integer(minimum=1, maximum=2000)},
        ("object", "unit_scale_mm"),
    ),
    Tool(
        "assembly_inspect",
        "Inspect caller-defined semantic groups, evaluated dimensions and Boolean dependencies.",
        "assembly:inspect_groups",
        {
            "groups": mapping(
                additionalProperties={
                    "type": "object",
                    "properties": {"objects": array(string()), "collections": array(string())},
                    "additionalProperties": False,
                }
            ),
            "unit_scale_mm": UNITS,
        },
        ("groups", "unit_scale_mm"),
    ),
    Tool(
        "measure_objects",
        "Measure evaluated world-space mesh bounds, dimensions and topology in millimeters.",
        "geometry:measure",
        {"objects": array(string(), minItems=1), "unit_scale_mm": UNITS},
        ("objects", "unit_scale_mm"),
    ),
    Tool(
        "fit_check_pair",
        "Check two evaluated mesh solids for contact, containment and minimum surface clearance. Reports inconclusive results explicitly.",
        "geometry:check_pair",
        {
            "a": string(),
            "b": string(),
            "clearance_mm": number(minimum=0),
            "unit_scale_mm": UNITS,
            "budget": integer(minimum=100, maximum=2000000),
            "contact_limit": integer(minimum=0, maximum=10000, default=50),
        },
        ("a", "b", "clearance_mm", "unit_scale_mm"),
    ),
    Tool(
        "mesh_sample_thickness",
        "Sample inward wall thickness. This reports evidence, not a certified global minimum.",
        "geometry:sample_thickness",
        {
            "object": string(),
            "unit_scale_mm": UNITS,
            "minimum_mm": number(exclusiveMinimum=0),
            "samples": integer(minimum=1, maximum=5000),
        },
        ("object", "unit_scale_mm", "minimum_mm"),
    ),
]
