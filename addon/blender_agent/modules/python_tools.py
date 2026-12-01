import os

from ..catalog import Tool, string

TOOLS = (
    [
        Tool(
            "python_execute",
            "Explicit Python fallback. Record why learned structured tools cannot perform the request.",
            "@python_execute",
            {"code": string(), "reason": string()},
            ("code", "reason"),
            True,
        )
    ]
    if os.environ.get("BLENDER_AGENT_ALLOW_PYTHON") == "1"
    else []
)
