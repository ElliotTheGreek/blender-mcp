from ..catalog import Tool, array, integer, mapping, string

TOOLS = [
    Tool(
        "operator_search",
        "Search the operators installed in this Blender, including enabled add-ons. Results are paginated.",
        "operators:search",
        {"query": string(), "offset": integer(minimum=0), "limit": integer(minimum=1, maximum=100)},
    ),
    Tool(
        "operator_describe",
        "Inspect an operator's live fields, enum choices and current context availability before invoking it.",
        "operators:describe",
        {"operator": string()},
        ("operator",),
    ),
    Tool(
        "operator_run",
        "Invoke a discovered Blender operator with structured properties and optional selection/mode/editor context. Prefer dedicated domain tools when available.",
        "operators:run",
        {
            "operator": string(),
            "properties": mapping(),
            "objects": array(string(), minItems=1),
            "mode": string(),
            "area_type": string(),
        },
        ("operator",),
        True,
    ),
]
