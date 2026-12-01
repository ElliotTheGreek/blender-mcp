from ..catalog import Tool, array, boolean, string

DOMAIN = "scene"
TOOLS = [
    Tool(
        "scene_dependencies",
        "Discover transitive object and collection references from explicit root objects.",
        "cleanup:dependencies",
        {"objects": array(string(), minItems=1)},
        ("objects",),
    ),
    Tool(
        "scene_remove",
        "Remove explicit objects/collections after checking retained dependencies. Dry-run by default.",
        "cleanup:remove",
        {"objects": array(string()), "collections": array(string()), "dry_run": boolean(default=True)},
        (),
        True,
    ),
]
