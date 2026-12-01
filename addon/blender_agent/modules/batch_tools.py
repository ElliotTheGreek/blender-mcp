from ..catalog import Tool, array, boolean, mapping, string

TOOLS = [
    Tool(
        "operation_batch",
        "Run a bounded sequence of learned structured operations with one undo boundary. Stops on first failure and reports partial work.",
        "batch:run",
        {
            "operations": array(
                mapping(
                    properties={"operation": string(), "arguments": mapping()},
                    required=["operation", "arguments"],
                    additionalProperties=False,
                ),
                minItems=1,
                maxItems=200,
            ),
            "dry_run": boolean(default=False),
        },
        ("operations",),
        True,
    )
]
