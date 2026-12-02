from ..catalog import Tool, array, boolean, integer, mapping, string

DOMAIN = "material"

TOOLS = [
    Tool(
        "image_load",
        "Load (or reuse) an image file as a datablock with an explicit colour space.",
        "materials:image_load",
        {
            "path": string("Absolute image path."),
            "name": string(),
            "colorspace": string("e.g. sRGB or Non-Color; discovered from the running Blender."),
            "alpha_mode": string(),
            "reuse": boolean(default=True),
            "relative": boolean(default=True),
        },
        ("path",),
        True,
    ),
    Tool(
        "node_tree_build",
        "Create or edit a material, world or node-group graph: named nodes (bl_idname types), RNA settings, "
        "socket values, links and a group interface.",
        "materials:node_tree_build",
        {
            "target": string(enum=["MATERIAL", "WORLD", "NODE_GROUP"]),
            "name": string(),
            "tree_type": string("NODE_GROUP only: ShaderNodeTree, GeometryNodeTree, ..."),
            "nodes": array(mapping(), maxItems=300),
            "links": array(mapping()),
            "unlink": array(mapping()),
            "interface": array(mapping()),
            "create": boolean(default=True),
            "clear": boolean(default=False),
        },
        ("target", "name"),
        True,
    ),
    Tool(
        "node_tree_inspect",
        "Inspect a material, world or node-group graph: nodes, enabled sockets and values, links, interface.",
        "materials:node_tree_inspect",
        {
            "target": string(enum=["MATERIAL", "WORLD", "NODE_GROUP"]),
            "name": string(),
            "nodes": array(string()),
            "sockets": boolean(default=True),
        },
        ("target", "name"),
    ),
    Tool(
        "object_materials_set",
        "Replace a mesh object's material slots with named materials; optionally put every face in one slot.",
        "materials:object_materials_set",
        {
            "object": string(),
            "materials": array(string(), minItems=1),
            "assign_all": integer(minimum=0),
            "link": string(enum=["DATA", "OBJECT"], default="DATA"),
        },
        ("object", "materials"),
        True,
    ),
]
