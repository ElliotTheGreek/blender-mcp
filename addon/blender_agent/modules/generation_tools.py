from ..catalog import Tool, boolean, mapping, string

TOOLS = [
    Tool(
        "generation_providers",
        "Discover configured generation providers, task types, parameters and billing behavior.",
        "service:generation:describe",
        {"provider": string()},
    ),
    Tool(
        "generation_start",
        "Submit a paid image/model generation with a stable request id. Reusing the id does not submit it again.",
        "service:generation:start",
        {"provider": string(), "task_type": string(), "parameters": mapping(), "request_id": string()},
        ("provider", "task_type", "parameters", "request_id"),
        True,
    ),
    Tool(
        "generation_status",
        "Inspect a generation job's status and available output assets.",
        "service:generation:status",
        {"job_id": string()},
        ("job_id",),
    ),
    Tool(
        "generation_fetch",
        "Download a successful generated image/model, optionally importing the GLB into Blender.",
        "service:generation:fetch",
        {"job_id": string(), "import_model": boolean(default=False)},
        ("job_id",),
        True,
    ),
]
