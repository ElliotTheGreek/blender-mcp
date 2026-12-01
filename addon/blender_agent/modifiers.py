import bpy

from . import properties
from .errors import require
from .scene import active_object, object_by_name


def find(object, modifier):
    obj = object_by_name(object, editable=True)
    mod = obj.modifiers.get(modifier)
    require(mod is not None, "MODIFIER_NOT_FOUND", f"Modifier not found: {modifier}")
    return obj, mod


def types():
    parameter = bpy.types.ObjectModifiers.bl_rna.functions["new"].parameters["type"]
    return {
        "types": [
            {"id": e.identifier, "label": e.name, "description": e.description} for e in parameter.enum_items
        ]
    }


def node_bindings(mod):
    require(
        mod.type == "NODES" and mod.node_group is not None,
        "NOT_GEOMETRY_NODES",
        "Assign a geometry node group first.",
    )
    sockets = [
        s for s in mod.node_group.interface.items_tree if s.item_type == "SOCKET" and s.in_out == "INPUT"
    ]
    interface = getattr(getattr(mod, "properties", None), "inputs", None)
    candidates = [mod]
    if hasattr(mod, "bl_system_properties_get"):
        candidates.insert(0, mod.bl_system_properties_get())
    bindings = {}
    for socket in sockets:
        item = getattr(interface, socket.identifier, None) if interface is not None else None
        if item is not None and item.bl_rna.properties.get("value"):
            bindings[socket.identifier] = (socket, item, "value", item.bl_rna.properties["value"], False)
            continue
        for owner in candidates:
            try:
                present = socket.identifier in owner.keys()  # noqa: SIM118 -- RNA containers are not Python dicts
            except (AttributeError, TypeError):
                continue
            if present and socket.bl_rna.properties.get("default_value"):
                bindings[socket.identifier] = (
                    socket,
                    owner,
                    socket.identifier,
                    socket.bl_rna.properties["default_value"],
                    True,
                )
                break
    return bindings


def binding_value(binding):
    _socket, owner, field, _prop, mapping = binding
    return owner[field] if mapping else getattr(owner, field)


def set_binding(binding, value):
    _socket, owner, field, _prop, mapping = binding
    if mapping:
        owner[field] = value
    else:
        setattr(owner, field, value)


def node_inputs(object, modifier):
    _obj, mod = find(object, modifier)
    bindings = node_bindings(mod)
    return {
        "object": object,
        "modifier": modifier,
        "group": mod.node_group.name,
        "inputs": [
            {
                "id": key,
                "label": binding[0].name,
                "socket_type": binding[0].socket_type,
                "value": properties.serial(binding_value(binding)),
                "description": binding[0].description,
            }
            for key, binding in bindings.items()
        ],
    }


def update_node_inputs(object, modifier, values):
    obj, mod = find(object, modifier)
    bindings = node_bindings(mod)
    require(
        values and set(values) <= set(bindings),
        "UNKNOWN_INPUT",
        "Discover input identifiers with modifier_node_inputs first.",
    )
    changes = []
    for key, value in values.items():
        binding = bindings[key]
        prop = binding[3]
        old = binding_value(binding)
        if hasattr(old, "to_list"):
            old = old.to_list()
        elif getattr(prop, "is_array", False):
            old = list(old)
        changes.append((binding, old, properties.coerce(prop, value)))
    applied = []
    try:
        for binding, old, value in changes:
            applied.append((binding, old))
            set_binding(binding, value)
    except Exception:
        for binding, old in reversed(applied):
            set_binding(binding, old)
        raise
    obj.update_tag()
    return {
        "object": obj.name,
        "modifier": mod.name,
        "changed": {key: properties.serial(binding_value(bindings[key])) for key in values},
    }


def list_modifiers(object):
    obj = object_by_name(object)
    return {
        "object": obj.name,
        "modifiers": [
            {"name": m.name, "type": m.type, "index": i, "viewport": m.show_viewport, "render": m.show_render}
            for i, m in enumerate(obj.modifiers)
        ],
    }


def inspect_modifier(object, modifier, path=""):
    _obj, mod = find(object, modifier)
    return {"object": object, "modifier": modifier, **properties.describe(mod, path)}


def add(object, type, name, settings=None):
    obj = object_by_name(object, editable=True)
    require(name and obj.modifiers.get(name) is None, "NAME_CONFLICT", "Choose an unused modifier name.")
    mod = obj.modifiers.new(name=name, type=type)
    require(mod is not None, "UNSUPPORTED_MODIFIER", "This object does not support that modifier.")
    try:
        changed = properties.update(mod, settings) if settings else {}
    except Exception:
        obj.modifiers.remove(mod)
        raise
    return {"object": obj.name, "modifier": mod.name, "type": mod.type, "changed": changed}


def update(object, modifier, settings):
    obj, mod = find(object, modifier)
    new_name = settings.get("name")
    if new_name is not None:
        require(
            isinstance(new_name, str) and new_name and obj.modifiers.get(new_name) in (None, mod),
            "NAME_CONFLICT",
            "Choose an unused modifier name.",
        )
    changed = properties.update(mod, settings)
    return {"object": obj.name, "modifier": mod.name, "changed": changed}


def remove(object, modifier):
    obj, mod = find(object, modifier)
    obj.modifiers.remove(mod)
    return {"object": obj.name, "removed": modifier}


def reorder(object, modifier, index):
    obj, mod = find(object, modifier)
    require(
        isinstance(index, int) and 0 <= index < len(obj.modifiers),
        "INVALID_INDEX",
        "Index is outside the stack.",
    )
    old = list(obj.modifiers).index(mod)
    obj.modifiers.move(old, index)
    return {"object": object, "modifier": modifier, "previous_index": old, "index": index}


def apply(object, modifier):
    obj, mod = find(object, modifier)
    require(
        obj.data is not None and obj.data.users == 1, "SHARED_DATA", "Applying needs single-user object data."
    )
    with active_object(obj):
        outcome = bpy.ops.object.modifier_apply(modifier=mod.name)
    require("FINISHED" in outcome, "OPERATOR_CANCELLED", "Blender did not apply the modifier.")
    return {"object": obj.name, "applied": modifier}
