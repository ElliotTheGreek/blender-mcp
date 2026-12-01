"""Discover RNA fields from the running Blender; validate and restore failed edits."""

import math
import re

import bpy

from .errors import AgentError, require


def serial(value):
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, bpy.types.ID):
        return {"id_type": value.bl_rna.identifier, "name": value.name}
    if isinstance(value, set):
        return sorted(value)
    if isinstance(value, dict):
        return {str(k): serial(v) for k, v in value.items()}
    try:
        return [serial(item) for item in value]
    except TypeError:
        return {"rna_type": value.bl_rna.identifier}


def resolve(owner, path):
    require(
        isinstance(path, str) and re.fullmatch(r"[A-Za-z]\w*(\.[A-Za-z]\w*)*", path),
        "INVALID_PROPERTY",
        "Use an RNA field name or dotted nested field path.",
    )
    parts = path.split(".")
    for name in parts[:-1]:
        prop = owner.bl_rna.properties.get(name)
        require(
            prop is not None and prop.type == "POINTER",
            "INVALID_PROPERTY",
            f"{name} is not a nested setting.",
        )
        owner = getattr(owner, name)
        require(owner is not None, "EMPTY_POINTER", f"{name} has no assigned data.")
        # Changes across ID boundaries must be made explicitly through domain tools.
        require(
            not isinstance(owner, bpy.types.ID),
            "EXTERNAL_DATABLOCK",
            "Editing through a reference to another datablock is not supported by this tool.",
        )
    name = parts[-1]
    prop = owner.bl_rna.properties.get(name)
    require(prop is not None and name != "rna_type", "INVALID_PROPERTY", f"Unknown field: {path}")
    return owner, name, prop


def describe(owner, path=""):
    if path:
        parent, name, prop = resolve(owner, path)
        require(prop.type == "POINTER", "INVALID_PROPERTY", "Schema path must point to nested settings.")
        owner = getattr(parent, name)
        require(owner is not None, "EMPTY_POINTER", "Nested settings are not initialized.")
    fields = []
    for prop in owner.bl_rna.properties:
        key = prop.identifier
        if key == "rna_type":
            continue
        entry = {
            "name": key,
            "type": prop.type,
            "description": prop.description,
            "readonly": prop.is_readonly or owner.is_property_readonly(key),
        }
        if getattr(prop, "is_array", False):
            entry["length"] = prop.array_length
        if prop.type in {"INT", "FLOAT"}:
            entry["min"], entry["max"] = prop.hard_min, prop.hard_max
        if prop.type == "ENUM":
            entry["choices"] = [item.identifier for item in prop.enum_items]
            entry["multiple"] = prop.is_enum_flag
            entry["choices_note"] = (
                "RNA enumeration may omit dynamically registered choices; Blender validates assignments."
            )
        if prop.type == "POINTER":
            entry["target_type"] = prop.fixed_type.identifier
        if prop.type == "COLLECTION":
            entry["count"] = len(getattr(owner, key))
        else:
            entry["value"] = serial(getattr(owner, key))
        fields.append(entry)
    try:
        custom_keys = list(owner.keys())
    except (AttributeError, TypeError):
        custom_keys = []
    return {"rna_type": owner.bl_rna.identifier, "path": path, "fields": fields, "custom_keys": custom_keys}


def coerce(prop, value):
    if prop.type == "POINTER":
        if value is None:
            return None
        require(
            isinstance(value, dict) and set(value) == {"id_type", "name"},
            "INVALID_REFERENCE",
            "References use {id_type: Object|Collection|Material|..., name: ...}.",
        )
        stores = {
            "Object": "objects",
            "Collection": "collections",
            "Material": "materials",
            "Image": "images",
            "Texture": "textures",
            "NodeTree": "node_groups",
            "GeometryNodeTree": "node_groups",
            "ShaderNodeTree": "node_groups",
            "Scene": "scenes",
            "World": "worlds",
            "Action": "actions",
        }
        store = stores.get(value["id_type"])
        require(store is not None, "INVALID_REFERENCE", "Unsupported datablock reference type.")
        result = getattr(bpy.data, store).get(value["name"])
        require(result is not None, "NOT_FOUND", f"Referenced datablock not found: {value['name']}")
        expected = getattr(bpy.types, prop.fixed_type.identifier)
        require(isinstance(result, expected), "INVALID_REFERENCE", f"Expected {prop.fixed_type.identifier}.")
        return result
    if prop.type == "COLLECTION":
        raise AgentError("UNSUPPORTED_PROPERTY", "Collection fields require a dedicated operation.")
    if prop.type == "ENUM":
        # RNA enum_items can omit valid registered choices (for example render engines).
        # Validate the input shape here; Blender's setter is authoritative for membership.
        if prop.is_enum_flag:
            require(
                isinstance(value, list) and all(isinstance(v, str) for v in value),
                "INVALID_VALUE",
                "Expected a list of enum names.",
            )
            return set(value)
        require(
            isinstance(value, str),
            "INVALID_VALUE",
            "Expected an enum identifier string.",
        )
        return value
    values = value if getattr(prop, "is_array", False) else [value]
    if getattr(prop, "is_array", False):
        require(
            isinstance(value, (list, tuple)) and len(value) == prop.array_length,
            "INVALID_VALUE",
            f"Expected {prop.array_length} values.",
        )
    for item in values:
        if prop.type in {"INT", "FLOAT"}:
            require(
                type(item) in (int, float) and math.isfinite(item),
                "INVALID_VALUE",
                "Expected finite numbers.",
            )
            require(prop.type != "INT" or type(item) is int, "INVALID_VALUE", "Expected an integer.")
            require(
                prop.hard_min <= item <= prop.hard_max,
                "OUT_OF_RANGE",
                "Value exceeds the field's allowed range.",
            )
        elif prop.type == "BOOLEAN":
            require(type(item) is bool, "INVALID_VALUE", "Expected a boolean.")
        elif prop.type == "STRING":
            require(isinstance(item, str), "INVALID_VALUE", "Expected a string.")
    return value


def update(owner, properties):
    require(
        isinstance(properties, dict) and properties,
        "INVALID_ARGUMENT",
        "Supply at least one field to change.",
    )
    changes = []
    # Resolve and validate every field before modifying anything.
    for path, value in properties.items():
        parent, name, prop = resolve(owner, path)
        require(
            not prop.is_readonly and not parent.is_property_readonly(name),
            "READ_ONLY",
            f"{path} is read-only.",
        )
        old = getattr(parent, name)
        if getattr(prop, "is_array", False):
            old = tuple(old)
        elif isinstance(old, set):
            old = set(old)
        changes.append((parent, name, old, coerce(prop, value)))
    applied = []
    try:
        for parent, name, old, value in changes:
            applied.append((parent, name, old))
            setattr(parent, name, value)
    except Exception as exc:
        failures = []
        for parent, name, old in reversed(applied):
            try:
                setattr(parent, name, old)
            except Exception:  # noqa: BLE001 -- every rollback failure must be reported to the caller
                failures.append(name)
        raise AgentError("PROPERTY_UPDATE_FAILED", str(exc), restore_failures=failures) from exc
    return {
        path: serial(getattr(parent, name)) for path, (parent, name, _old, _value) in zip(properties, changes)
    }
