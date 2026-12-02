from ..catalog import Tool, array, boolean, integer, mapping, number, string, vector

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
        "asset_import_many",
        "Import a bounded chunk of glb/gltf/obj/fbx files (paths or directory+pattern), into a collection, "
        "optionally per-folder subcollections and a grid layout, merging byte-identical images. "
        "Loop with next_offset.",
        "importing:import_many",
        {
            "paths": array(string(), "Absolute file paths.", minItems=1),
            "directory": string("Absolute folder to list instead of paths."),
            "pattern": string("Glob relative to directory, e.g. *.glb. Default: all supported files."),
            "recursive": boolean(default=False),
            "offset": integer(minimum=0, default=0),
            "limit": integer(minimum=1, maximum=200, default=50),
            "collection": string("Target collection; created if missing."),
            "parent": string("Parent for a newly created collection. Default: scene collection."),
            "subcollection_by_folder": boolean(default=False),
            "layout": mapping(
                "Grid placement; each file is moved as a unit by its root objects' locations.",
                properties={
                    "origin": vector(),
                    "spacing": number("Cell pitch, Blender units.", exclusiveMinimum=0),
                    "columns": integer(minimum=1),
                    "axis": string(enum=["X", "Y"], default="X"),
                    "ground": boolean(default=True),
                },
                additionalProperties=False,
            ),
            "dedupe_images": boolean(default=True),
            "listing_token": string("Token from a previous chunk; rejects if the listing changed."),
        },
        (),
        True,
    ),
    Tool(
        "image_dedupe",
        "Merge byte-identical images (packed/file bytes, same colorspace and alpha mode) across the file.",
        "importing:image_dedupe",
        {"dry_run": boolean(default=False), "limit": integer(minimum=0, maximum=1000, default=200)},
        (),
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
