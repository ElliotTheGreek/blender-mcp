from ..catalog import Tool, integer, mapping, string

TOOLS = [
    Tool(
        "data_items",
        "List members of an explicitly selected RNA collection, such as nodes, sockets, constraints or material slots.",
        "data_access:items",
        {
            "kind": string(),
            "name": string(),
            "path": string(),
            "offset": integer(minimum=0),
            "limit": integer(minimum=1, maximum=500),
        },
        ("kind", "name", "path"),
    ),
    Tool(
        "data_list",
        "Discover Blender datablock stores or list their named contents. Includes materials, node groups, scenes and more.",
        "data_access:list_data",
        {"kind": string(), "offset": integer(minimum=0), "limit": integer(minimum=1, maximum=500)},
    ),
    Tool(
        "data_inspect",
        "Inspect live RNA fields on any named datablock or nested settings struct. Read references through their own store.",
        "data_access:inspect_data",
        {"kind": string(), "name": string(), "path": string()},
        ("kind", "name"),
    ),
    Tool(
        "data_update",
        "Update discovered writable RNA fields on a named datablock, with validation and field rollback.",
        "data_access:update_data",
        {"kind": string(), "name": string(), "settings": mapping(), "path": string()},
        ("kind", "name", "settings"),
        True,
    ),
    Tool(
        "custom_properties_set",
        "Set (value) or delete (null) user custom properties on a datablock; exported as glTF extras.",
        "data_access:set_custom_properties",
        {"kind": string(), "name": string(), "properties": mapping()},
        ("kind", "name", "properties"),
        True,
    ),
]
