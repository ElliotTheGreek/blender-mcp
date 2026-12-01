from ..catalog import Tool, array, integer, string, vector

TOOLS = [
    Tool("status", "Inspect Blender version, capabilities and current project state.", "@status", {}),
    Tool(
        "view_capture",
        "Return solid images from requested named angles, framing chosen objects or visible geometry.",
        "views:capture",
        {
            "views": array({"anyOf": [string(), vector()]}, minItems=1, maxItems=6),
            "objects": array(string()),
            "resolution": integer(minimum=128, maximum=1024),
            "projection": string(enum=["ORTHO", "PERSP"], default="ORTHO"),
            "color_mode": string(enum=["MATERIAL", "OBJECT"], default="MATERIAL"),
        },
    ),
    Tool(
        "asset_import",
        "Import a local glb, gltf, obj or fbx asset.",
        "@asset_import",
        {"path": string()},
        ("path",),
        True,
    ),
    Tool(
        "project_save_copy",
        "Save a checkpoint to a new .blend filename without changing the active project path.",
        "@save_copy",
        {"path": string()},
        ("path",),
        True,
    ),
]
