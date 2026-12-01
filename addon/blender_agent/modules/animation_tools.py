from ..catalog import Tool, array, boolean, integer, mapping, number, string, vector

TOOLS = [
    Tool(
        "animation_scene_snapshot",
        "Create independent evaluated mesh copies in a new presentation scene.",
        "animation:snapshot",
        {
            "scene": string(),
            "collection": string(),
            "objects": array(
                mapping(
                    properties={"source": string(), "name": string()},
                    required=["source", "name"],
                    additionalProperties=False,
                ),
                minItems=1,
            ),
        },
        ("scene", "collection", "objects"),
        True,
    ),
    Tool(
        "animation_snapshot_refresh",
        "Refresh mapped presentation meshes or add new copies while preserving existing animation.",
        "animation:refresh_snapshot",
        {
            "scene": string(),
            "collection": string(),
            "reference_frame": integer(minimum=0),
            "objects": array(
                mapping(
                    properties={"source": string(), "name": string()},
                    required=["source", "name"],
                    additionalProperties=False,
                ),
                minItems=1,
            ),
        },
        ("scene", "collection", "reference_frame", "objects"),
        True,
    ),
    Tool(
        "animation_keyframes_set",
        "Replace explicit property tracks on a private action copy; preserve unrelated tracks.",
        "animation:keyframes",
        {
            "kind": string(),
            "name": string(),
            "tracks": array(
                mapping(
                    properties={
                        "data_path": string(
                            "Numeric/boolean RNA field or dotted nested field; native Blender units."
                        ),
                        "interpolation": string(),
                        "keys": array(
                            mapping(
                                properties={"frame": number(), "value": {}},
                                required=["frame", "value"],
                                additionalProperties=False,
                            ),
                            minItems=1,
                        ),
                    },
                    required=["data_path", "interpolation", "keys"],
                    additionalProperties=False,
                ),
                minItems=1,
            ),
        },
        ("kind", "name", "tracks"),
        True,
    ),
    Tool(
        "animation_inspect",
        "Read current action property curves with bounded keyframe output.",
        "animation:inspect_animation",
        {"kind": string(), "name": string(), "limit": integer(minimum=1, maximum=5000)},
        ("kind", "name"),
    ),
    Tool(
        "animation_timeline",
        "Configure a named scene timeline, upsert markers, evaluate a frame, or activate it.",
        "animation:timeline",
        {
            "scene": string(),
            "frame_start": integer(),
            "frame_end": integer(),
            "fps": integer(),
            "frame": integer(),
            "activate": boolean(),
            "markers": array(
                mapping(
                    properties={"name": string(), "frame": integer()},
                    required=["name", "frame"],
                    additionalProperties=False,
                )
            ),
        },
        ("scene",),
        True,
    ),
    Tool(
        "animation_camera_create",
        "Create and aim an orthographic camera using explicit physical dimensions.",
        "animation:camera",
        {
            "scene": string(),
            "name": string(),
            "position_mm": vector(),
            "target_mm": vector(),
            "unit_scale_mm": number(exclusiveMinimum=0),
            "ortho_scale_mm": number(exclusiveMinimum=0),
            "clip_start_mm": number(exclusiveMinimum=0),
            "clip_end_mm": number(exclusiveMinimum=0),
        },
        (
            "scene",
            "name",
            "position_mm",
            "target_mm",
            "unit_scale_mm",
            "ortho_scale_mm",
            "clip_start_mm",
            "clip_end_mm",
        ),
        True,
    ),
    Tool(
        "animation_render_frames",
        "Render 1-24 explicit frames to new PNG files; restore the scene frame and output settings.",
        "animation:render_frames",
        {
            "scene": string(),
            "frames": array(integer(minimum=0), minItems=1, maxItems=24),
            "directory": string(),
            "prefix": string(),
        },
        ("scene", "frames", "directory", "prefix"),
        True,
    ),
]
