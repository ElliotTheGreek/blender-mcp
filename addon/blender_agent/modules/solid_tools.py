from ..catalog import Tool, array, mapping, number, string, vector

PROFILE = mapping(
    "Extruded XY profile: rectangle(width_mm,height_mm,radius_mm,segments), circle(radius_mm,segments), or polygon(points_mm)."
)
UNITS = number("Millimeters per Blender coordinate unit.", exclusiveMinimum=0)
TOOLS = [
    Tool(
        "solid_create",
        "Create an editable profile extrusion; all sizes and locations supplied in millimeters.",
        "solids:create",
        {
            "name": string(),
            "profile": PROFILE,
            "depth_mm": number(exclusiveMinimum=0),
            "unit_scale_mm": UNITS,
            "position_mm": vector(),
            "rotation": vector("Euler XYZ radians"),
            "collection": string(),
            "color": array(number(minimum=0, maximum=1), minItems=4, maxItems=4),
        },
        ("name", "profile", "depth_mm", "unit_scale_mm", "position_mm"),
        True,
    ),
    Tool(
        "solid_inspect",
        "Read an extrusion's stored parameters and actual object transform.",
        "solids:inspect_solid",
        {"object": string()},
        ("object",),
    ),
    Tool(
        "solid_update",
        "Rebuild an extrusion from new parameters while retaining transforms and modifier stack.",
        "solids:update",
        {"object": string(), "profile": PROFILE, "depth_mm": number(exclusiveMinimum=0)},
        ("object",),
        True,
    ),
    Tool(
        "mesh_export_stl",
        "Export evaluated closed meshes as STL in millimeters. Refuses overwrites and invalid solids.",
        "solids:export_stl",
        {
            "unit_scale_mm": UNITS,
            "weld_tolerance_mm": number(
                "Optional export-only vertex weld and degenerate-edge cleanup, in millimeters; zero disables cleanup.",
                minimum=0,
                default=0,
            ),
            "exports": array(
                mapping(
                    properties={
                        "object": string(),
                        "path": string(),
                        "rotation": vector(),
                        "translation_mm": vector(),
                    },
                    required=["object", "path"],
                    additionalProperties=False,
                ),
                minItems=1,
            ),
        },
        ("unit_scale_mm", "exports"),
        True,
    ),
]
