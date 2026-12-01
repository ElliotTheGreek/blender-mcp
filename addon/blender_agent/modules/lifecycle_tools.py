from ..catalog import Tool

DOMAIN = "project"
TOOLS = [
    Tool(
        "project_reload_tools",
        "Reload installed domain code while retaining this connection and job history. Save a checkpoint first.",
        "lifecycle:reload_tools",
        {},
        (),
        True,
    )
]
