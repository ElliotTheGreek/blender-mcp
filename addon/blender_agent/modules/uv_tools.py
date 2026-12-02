from ..catalog import Tool, array, boolean, integer, number, string, vector

DOMAIN = "uv"

TOOLS = [
    Tool(
        "uv_project",
        "Write metric UVs (1 UV = scale metres) to faces chosen by material or normal: BOX, PLANE, "
        "CYLINDER (around an axis) or POLAR (discs: around x radius).",
        "uvs:project",
        {
            "object": string(),
            "mode": string(enum=["BOX", "PLANE", "CYLINDER", "POLAR"]),
            "scale": number("Metres per UV unit (U, and V unless scale_v).", exclusiveMinimum=0),
            "scale_v": number("Metres per V unit, for non-square textures.", exclusiveMinimum=0),
            "uv_map": string(),
            "origin": vector("Object-local."),
            "axis": vector("Object-local axis (PLANE normal, CYLINDER/POLAR axis)."),
            "u_axis": vector("Object-local direction of U (PLANE) or of angle 0 (CYLINDER/POLAR)."),
            "radius": number(
                "Arc-length radius for CYLINDER/POLAR; default each face's mean.", exclusiveMinimum=0
            ),
            "wrap_tiles": boolean(default=False),
            "materials": array(string(), minItems=1),
            "normal_direction": vector(),
            "max_angle_deg": number(minimum=0, maximum=180),
            "normal_abs": boolean(default=False),
            "invert_filter": boolean(default=False),
            "offset": array(number(), minItems=2, maxItems=2),
            "swap_uv": boolean(default=False),
            "flip_u": boolean(default=False),
            "flip_v": boolean(default=False),
            "texture_px": integer(minimum=1),
        },
        ("object", "mode", "scale"),
        True,
    ),
    Tool(
        "uv_density",
        "Measure texel density (px per world metre) and UV bounds per material slot.",
        "uvs:density",
        {"object": string(), "texture_px": integer(minimum=1), "uv_map": string()},
        ("object", "texture_px"),
    ),
]
