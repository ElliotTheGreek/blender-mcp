"""Images, node graphs (materials, worlds, node groups) and object material slots, as structured data."""

import math
import os
from pathlib import Path

import bpy

from . import properties
from .errors import AgentError, require
from .scene import object_by_name

TREE_TYPES = {"ShaderNodeTree", "GeometryNodeTree", "CompositorNodeTree", "TextureNodeTree"}
SOCKET_IN_OUT = {"INPUT", "OUTPUT"}
MAX_NODES = 300


# ---------------- images ----------------


def _same_file(a, b):
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def _colorspaces():
    prop = bpy.types.ColorManagedInputColorspaceSettings.bl_rna.properties["name"]
    return [item.identifier for item in prop.enum_items]


def image_load(path, name=None, colorspace=None, alpha_mode=None, reuse=True, relative=True):
    require(isinstance(path, str) and Path(path).is_absolute(), "INVALID_PATH", "Use an absolute image path.")
    require(Path(path).is_file(), "FILE_NOT_FOUND", f"No image file at {path}")
    if colorspace is not None:
        require(
            colorspace in _colorspaces(), "INVALID_COLORSPACE", "Colour spaces: " + ", ".join(_colorspaces())
        )
    if alpha_mode is not None:
        choices = [i.identifier for i in bpy.types.Image.bl_rna.properties["alpha_mode"].enum_items]
        require(alpha_mode in choices, "INVALID_ALPHA_MODE", "Alpha modes: " + ", ".join(choices))
    if name is not None:
        require(isinstance(name, str) and name, "INVALID_NAME", "Image names are nonempty strings.")
    if reuse:
        for image in bpy.data.images:
            if image.source != "FILE" or not image.filepath or image.library is not None:
                continue
            if _same_file(bpy.path.abspath(image.filepath, library=image.library), path) and (
                colorspace is None or image.colorspace_settings.name == colorspace
            ):
                if name is not None and image.name != name:
                    require(bpy.data.images.get(name) is None, "NAME_CONFLICT", f"Image name in use: {name}")
                    image.name = name
                if alpha_mode is not None:
                    image.alpha_mode = alpha_mode
                return _image_summary(image, reused=True)
    if name is not None:
        require(bpy.data.images.get(name) is None, "NAME_CONFLICT", f"Image name in use: {name}")
    image = bpy.data.images.load(path, check_existing=False)
    try:
        if name is not None:
            image.name = name
        if colorspace is not None:
            image.colorspace_settings.name = colorspace
        if alpha_mode is not None:
            image.alpha_mode = alpha_mode
        if relative and bpy.data.filepath:
            try:
                image.filepath = bpy.path.relpath(path)
            except ValueError:
                pass  # another drive: keep the absolute path
    except Exception:
        bpy.data.images.remove(image)
        raise
    return _image_summary(image, reused=False)


def _image_summary(image, reused):
    return {
        "name": image.name,
        "filepath": image.filepath,
        "size": list(image.size),
        "colorspace": image.colorspace_settings.name,
        "alpha_mode": image.alpha_mode,
        "reused": reused,
    }


# ---------------- node trees ----------------


def _tree(target, name, tree_type, create):
    """(owner datablock, node tree, created?) for a MATERIAL, WORLD or NODE_GROUP target."""
    require(
        target in {"MATERIAL", "WORLD", "NODE_GROUP"},
        "INVALID_TARGET",
        "Targets: MATERIAL, WORLD, NODE_GROUP.",
    )
    require(isinstance(name, str) and name, "INVALID_NAME", "Supply a datablock name.")
    store = {"MATERIAL": bpy.data.materials, "WORLD": bpy.data.worlds, "NODE_GROUP": bpy.data.node_groups}[
        target
    ]
    owner = store.get(name)
    created = False
    if owner is None:
        require(create, "DATABLOCK_NOT_FOUND", f"No {target.lower()} named {name}; pass create=true.")
        if target == "NODE_GROUP":
            require(
                tree_type in TREE_TYPES, "INVALID_TREE_TYPE", "tree_type: " + ", ".join(sorted(TREE_TYPES))
            )
            owner = store.new(name, tree_type)
        else:
            owner = store.new(name)
        created = True
    require(owner.library is None, "LINKED_DATA", "Datablock is linked and not editable.")
    if target == "NODE_GROUP":
        require(
            tree_type is None or owner.bl_idname == tree_type,
            "TREE_TYPE_MISMATCH",
            f"{name} is {owner.bl_idname}.",
        )
        return owner, owner, created
    if hasattr(owner, "use_nodes") and not owner.use_nodes:
        owner.use_nodes = True
    require(owner.node_tree is not None, "NO_NODE_TREE", "This datablock has no node tree.")
    return owner, owner.node_tree, created


def _existing_tree(target, name):
    store = {"MATERIAL": bpy.data.materials, "WORLD": bpy.data.worlds, "NODE_GROUP": bpy.data.node_groups}
    owner = store[target].get(name) if target in store else None
    if owner is None:
        return None
    return owner if target == "NODE_GROUP" else owner.node_tree


def _node_type(type_name, tree):
    cls = getattr(bpy.types, type_name, None) if isinstance(type_name, str) else None
    require(
        cls is not None and isinstance(cls, type) and issubclass(cls, bpy.types.Node),
        "UNKNOWN_NODE_TYPE",
        f"Unknown node type {type_name!r}; use a bl_idname such as ShaderNodeTexImage.",
    )
    return cls


def _socket(sockets, key, node_name, direction):
    require(isinstance(key, (str, int)), "INVALID_SOCKET", "Sockets are named by identifier, name or index.")
    if isinstance(key, int):
        require(0 <= key < len(sockets), "SOCKET_NOT_FOUND", f"{node_name} has no {direction} socket {key}.")
        return sockets[key]
    for s in sockets:
        if s.identifier == key:
            return s
    named = [s for s in sockets if s.name == key]
    enabled = [s for s in named if getattr(s, "enabled", True)]
    found = (enabled or named)[:1]
    if not found and key.isdigit():
        # JSON object keys are strings: "0" is the socket index when nothing is called "0"
        index = int(key)
        require(
            0 <= index < len(sockets), "SOCKET_NOT_FOUND", f"{node_name} has no {direction} socket {key}."
        )
        return sockets[index]
    require(
        found,
        "SOCKET_NOT_FOUND",
        f"{node_name} has no {direction} socket {key!r}.",
        available=[f"{s.identifier} ({s.name})" for s in sockets],
    )
    return found[0]


def _socket_value(socket, value, label):
    require(hasattr(socket, "default_value"), "NO_DEFAULT_VALUE", f"{label} has no editable value.")
    current = socket.default_value
    if isinstance(value, dict):
        prop = socket.bl_rna.properties["default_value"]
        socket.default_value = properties.coerce(prop, value)
        return
    if isinstance(value, list):
        length = len(current)
        require(
            all(type(v) in (int, float) and math.isfinite(v) for v in value),
            "INVALID_VALUE",
            f"{label}: expected finite numbers.",
        )
        if length == 4 and len(value) == 3:
            value = [*value, 1.0]
        require(len(value) == length, "INVALID_VALUE", f"{label}: expected {length} values.")
        socket.default_value = value
        return
    require(
        isinstance(value, (bool, str)) or (type(value) in (int, float) and math.isfinite(value)),
        "INVALID_VALUE",
        f"{label}: expected a number, boolean, string, list or datablock reference.",
    )
    socket.default_value = value


def _interface(tree, items):
    require(isinstance(items, list), "INVALID_INTERFACE", "interface is a list of sockets.")
    for item in items:
        require(
            isinstance(item, dict)
            and isinstance(item.get("name"), str)
            and item.get("in_out") in SOCKET_IN_OUT
            and isinstance(item.get("socket_type"), str),
            "INVALID_INTERFACE",
            "Interface sockets are {name, in_out: INPUT|OUTPUT, socket_type: NodeSocketFloat|...}.",
        )
        extra = set(item) - {
            "name",
            "in_out",
            "socket_type",
            "default",
            "min",
            "max",
            "description",
            "subtype",
        }
        require(not extra, "INVALID_INTERFACE", f"Unknown interface fields: {sorted(extra)}")
    tree.interface.clear()
    for item in items:
        try:
            sock = tree.interface.new_socket(
                item["name"], in_out=item["in_out"], socket_type=item["socket_type"]
            )
        except (TypeError, RuntimeError) as exc:
            raise AgentError("INVALID_INTERFACE", str(exc)) from exc
        if "subtype" in item and hasattr(sock, "subtype"):
            sock.subtype = item["subtype"]
        if "description" in item:
            sock.description = item["description"]
        for key in ("min", "max"):
            if key in item and hasattr(sock, key + "_value"):
                setattr(sock, key + "_value", item[key])
        if "default" in item and hasattr(sock, "default_value"):
            value = item["default"]
            if isinstance(value, list) and len(sock.default_value) == 4 and len(value) == 3:
                value = [*value, 1.0]
            sock.default_value = value


def node_tree_build(
    target,
    name,
    nodes=None,
    links=None,
    interface=None,
    tree_type=None,
    create=True,
    clear=False,
    unlink=None,
):
    """Create or edit a node tree: add/update named nodes, their settings and socket values, and links."""
    nodes = nodes or []
    links = links or []
    require(isinstance(nodes, list) and len(nodes) <= MAX_NODES, "INVALID_NODES", f"Up to {MAX_NODES} nodes.")
    require(isinstance(links, list), "INVALID_LINKS", "links is a list.")
    for spec in nodes:
        require(
            isinstance(spec, dict) and isinstance(spec.get("name"), str) and spec["name"],
            "INVALID_NODES",
            "Every node needs a name.",
        )
        extra = set(spec) - {"name", "type", "label", "location", "settings", "inputs", "outputs", "parent"}
        require(not extra, "INVALID_NODES", f"Unknown node fields: {sorted(extra)}")
        if "location" in spec:
            loc = spec["location"]
            require(
                isinstance(loc, list) and len(loc) == 2 and all(type(v) in (int, float) for v in loc),
                "INVALID_NODES",
                "location is [x, y].",
            )
    for link in links:
        require(
            isinstance(link, dict) and set(link) == {"from_node", "from_socket", "to_node", "to_socket"},
            "INVALID_LINKS",
            "Links are {from_node, from_socket, to_node, to_socket}.",
        )
    names = [spec["name"] for spec in nodes]
    require(len(set(names)) == len(names), "INVALID_NODES", "Node names must be unique.")
    require(
        interface is None or target == "NODE_GROUP",
        "INVALID_INTERFACE",
        "Only node groups have an interface.",
    )
    for spec in nodes:
        if spec.get("type") is not None:
            _node_type(spec["type"], None)
    # validate against the existing graph before changing anything
    existing_tree = _existing_tree(target, name)
    for spec in nodes:
        existing = existing_tree.nodes.get(spec["name"]) if existing_tree is not None and not clear else None
        if existing is None:
            require(spec.get("type"), "INVALID_NODES", f"New node {spec['name']} needs a type.")
        elif spec.get("type"):
            require(
                existing.bl_idname == spec["type"],
                "NODE_TYPE_MISMATCH",
                f"{spec['name']} is {existing.bl_idname}; clear it or use another name.",
            )
    owner, tree, created = _tree(target, name, tree_type, create)
    changed = []
    try:
        for spec in nodes:
            existing = tree.nodes.get(spec["name"])
            if existing is not None and not clear and spec.get("type"):
                require(
                    existing.bl_idname == spec["type"],
                    "NODE_TYPE_MISMATCH",
                    f"{spec['name']} is {existing.bl_idname}; clear it or use another name.",
                )
        if clear:
            tree.nodes.clear()
        if interface is not None:
            _interface(tree, interface)
        for spec in nodes:
            node = tree.nodes.get(spec["name"])
            if node is None:
                try:
                    node = tree.nodes.new(spec["type"])
                except RuntimeError as exc:
                    raise AgentError("UNKNOWN_NODE_TYPE", f"{spec['type']}: {exc}") from exc
                node.name = spec["name"]
            if "label" in spec:
                node.label = spec["label"]
            if "location" in spec:
                node.location = spec["location"]
            if spec.get("settings"):
                properties.update(node, spec["settings"])
            for key, value in (spec.get("inputs") or {}).items():
                _socket_value(_socket(node.inputs, key, node.name, "input"), value, f"{node.name}.{key}")
            for key, value in (spec.get("outputs") or {}).items():
                _socket_value(_socket(node.outputs, key, node.name, "output"), value, f"{node.name}.{key}")
            changed.append(node.name)
        for spec in nodes:
            if spec.get("parent"):
                frame = tree.nodes.get(spec["parent"])
                require(
                    frame is not None and frame.type == "FRAME",
                    "INVALID_NODES",
                    "parent must be a frame node.",
                )
                tree.nodes[spec["name"]].parent = frame
        for spec in unlink or []:
            require(
                isinstance(spec, dict) and set(spec) == {"to_node", "to_socket"},
                "INVALID_LINKS",
                "unlink entries are {to_node, to_socket}.",
            )
            node = tree.nodes.get(spec["to_node"])
            require(node is not None, "NODE_NOT_FOUND", f"No node {spec['to_node']}.")
            socket = _socket(node.inputs, spec["to_socket"], node.name, "input")
            for link in list(socket.links):
                tree.links.remove(link)
        made = 0
        for link in links:
            a, b = tree.nodes.get(link["from_node"]), tree.nodes.get(link["to_node"])
            require(
                a is not None and b is not None,
                "NODE_NOT_FOUND",
                f"Link endpoints must exist: {link['from_node']} -> {link['to_node']}.",
            )
            out = _socket(a.outputs, link["from_socket"], a.name, "output")
            inp = _socket(b.inputs, link["to_socket"], b.name, "input")
            if not getattr(inp, "is_multi_input", False):
                for old in list(inp.links):
                    tree.links.remove(old)
            tree.links.new(out, inp)
            made += 1
    except Exception:
        if created:
            store = {
                "MATERIAL": bpy.data.materials,
                "WORLD": bpy.data.worlds,
                "NODE_GROUP": bpy.data.node_groups,
            }
            store[target].remove(owner)
            raise
        raise
    invalid = [
        f"{l.from_node.name}.{l.from_socket.identifier} -> {l.to_node.name}.{l.to_socket.identifier}"
        for l in tree.links
        if not l.is_valid
    ]
    return {
        "target": target,
        "name": owner.name,
        "created": created,
        "nodes_changed": changed,
        "links_made": made,
        "node_count": len(tree.nodes),
        "link_count": len(tree.links),
        "invalid_links": invalid,
    }


def _socket_record(s):
    record = {"identifier": s.identifier, "name": s.name, "type": s.type, "linked": s.is_linked}
    if not getattr(s, "enabled", True):
        record["enabled"] = False
    if hasattr(s, "default_value") and not s.is_linked:
        record["value"] = properties.serial(s.default_value)
    return record


def node_tree_inspect(target, name, nodes=None, sockets=True):
    store = {"MATERIAL": bpy.data.materials, "WORLD": bpy.data.worlds, "NODE_GROUP": bpy.data.node_groups}
    require(target in store, "INVALID_TARGET", "Targets: MATERIAL, WORLD, NODE_GROUP.")
    owner = store[target].get(name)
    require(owner is not None, "DATABLOCK_NOT_FOUND", f"No {target.lower()} named {name}.")
    tree = owner if target == "NODE_GROUP" else owner.node_tree
    require(tree is not None, "NO_NODE_TREE", "This datablock has no node tree.")
    chosen = [n for n in tree.nodes if nodes is None or n.name in nodes]
    out = []
    for n in chosen:
        record = {"name": n.name, "type": n.bl_idname, "label": n.label, "location": list(n.location)}
        image = getattr(n, "image", None)
        if image is not None:
            record["image"] = image.name
        group = getattr(n, "node_tree", None)
        if group is not None:
            record["node_tree"] = group.name
        if sockets:
            record["inputs"] = [_socket_record(s) for s in n.inputs if getattr(s, "enabled", True)]
            record["outputs"] = [_socket_record(s) for s in n.outputs if getattr(s, "enabled", True)]
        out.append(record)
    result = {
        "target": target,
        "name": owner.name,
        "nodes": out,
        "links": [
            {
                "from_node": l.from_node.name,
                "from_socket": l.from_socket.identifier,
                "to_node": l.to_node.name,
                "to_socket": l.to_socket.identifier,
                "valid": l.is_valid,
            }
            for l in tree.links
        ],
    }
    if target == "NODE_GROUP":
        result["interface"] = [
            {"name": i.name, "in_out": i.in_out, "socket_type": i.socket_type}
            for i in tree.interface.items_tree
            if i.item_type == "SOCKET"
        ]
    return result


# ---------------- object material slots ----------------


def object_materials_set(object, materials, assign_all=None, link="DATA"):
    """Replace an object's material slots with named materials, optionally assigning every face to one slot."""
    obj = object_by_name(object, editable=True)
    require(obj.type == "MESH", "NOT_A_MESH", "Material slots are set on mesh objects.")
    require(
        isinstance(materials, list) and materials, "INVALID_ARGUMENT", "Supply at least one material name."
    )
    require(link in {"DATA", "OBJECT"}, "INVALID_LINK", "link is DATA (mesh) or OBJECT.")
    found = []
    for mname in materials:
        mat = bpy.data.materials.get(mname) if mname is not None else None
        require(mname is None or mat is not None, "MATERIAL_NOT_FOUND", f"No material named {mname}.")
        found.append(mat)
    mesh = obj.data
    if assign_all is not None:
        require(
            type(assign_all) is int and 0 <= assign_all < len(found),
            "INVALID_INDEX",
            "assign_all is a slot index.",
        )
    if link == "DATA":
        mesh.materials.clear()
        for mat in found:
            mesh.materials.append(mat)
    else:
        while len(obj.material_slots) < len(found):
            mesh.materials.append(None)
        for i, mat in enumerate(found):
            obj.material_slots[i].link = "OBJECT"
            obj.material_slots[i].material = mat
    count = len(found)
    if assign_all is not None:
        mesh.polygons.foreach_set("material_index", [assign_all] * len(mesh.polygons))
    else:
        indices = [0] * len(mesh.polygons)
        mesh.polygons.foreach_get("material_index", indices)
        if any(i >= count for i in indices):
            mesh.polygons.foreach_set("material_index", [min(i, count - 1) for i in indices])
    mesh.update()
    return {
        "object": obj.name,
        "slots": [s.material.name if s.material else None for s in obj.material_slots],
        "faces": len(mesh.polygons),
        "mesh_users": mesh.users,
    }
