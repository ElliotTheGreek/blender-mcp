"""Generic structured access to Blender RNA, with no evaluated Python expressions."""

import math

import bpy

from . import properties
from .errors import AgentError, require
from .properties import serial as _serial


def stores():
    return {p.identifier: p for p in bpy.data.bl_rna.properties if p.type == "COLLECTION"}


def list_data(kind=None, offset=0, limit=100):
    available = stores()
    if kind is None:
        return {
            "stores": [
                {"kind": k, "item_type": p.fixed_type.identifier, "count": len(getattr(bpy.data, k))}
                for k, p in available.items()
            ]
        }
    require(kind in available, "UNKNOWN_STORE", "Discover available stores with data_list first.")
    require(
        type(offset) is int and offset >= 0 and type(limit) is int and 1 <= limit <= 500,
        "INVALID_PAGE",
        "Use offset >= 0 and limit 1-500.",
    )
    items = sorted(getattr(bpy.data, kind), key=lambda x: x.name)
    return {
        "kind": kind,
        "items": [{"name": x.name, "type": x.bl_rna.identifier} for x in items[offset : offset + limit]],
        "total": len(items),
        "next_offset": offset + limit if offset + limit < len(items) else None,
    }


def find(kind, name):
    require(kind in stores(), "UNKNOWN_STORE", "Discover available stores with data_list first.")
    owner = getattr(bpy.data, kind).get(name)
    require(owner is not None, "DATABLOCK_NOT_FOUND", "Requested Blender datablock was not found.")
    return owner


def target(kind, name, path=""):
    owner = find(kind, name)
    if not path:
        return owner
    require("__" not in path, "INVALID_PATH", "Use a Blender RNA path.")
    try:
        return owner.path_resolve(path)
    except (ValueError, TypeError) as exc:
        require(False, "INVALID_PATH", str(exc))


def inspect_data(kind, name, path=""):
    owner = target(kind, name, path)
    require(
        hasattr(owner, "bl_rna"),
        "NOT_A_STRUCT",
        "Use data_items for collections; inspect a struct or node/socket.",
    )
    return properties.describe(owner)


def items(kind, name, path, offset=0, limit=100):
    collection = target(kind, name, path)
    require(
        isinstance(collection, bpy.types.bpy_prop_collection),
        "NOT_A_COLLECTION",
        "Path must resolve to an RNA collection.",
    )
    require(
        type(offset) is int and offset >= 0 and type(limit) is int and 1 <= limit <= 500,
        "INVALID_PAGE",
        "Use offset >= 0 and limit 1-500.",
    )
    output = []
    for index, item in enumerate(collection):
        if offset <= index < offset + limit:
            output.append(
                {
                    "index": index,
                    "name": getattr(item, "name", None),
                    "identifier": getattr(item, "identifier", None),
                    "rna_type": item.bl_rna.identifier,
                }
            )
    return {
        "items": output,
        "total": len(collection),
        "next_offset": offset + limit if offset + limit < len(collection) else None,
    }


def update_data(kind, name, settings, path=""):
    owner = target(kind, name, path)
    require(hasattr(owner, "bl_rna"), "NOT_A_STRUCT", "Select a datablock or settings struct.")
    identity = owner if isinstance(owner, bpy.types.ID) else owner.id_data
    require(
        identity.library is None or identity.override_library is not None,
        "LINKED_DATA",
        "Datablock is linked and not editable.",
    )
    if "name" in settings and not path:
        require(
            getattr(bpy.data, kind).get(settings["name"]) in (None, owner),
            "NAME_CONFLICT",
            "Name already exists.",
        )
    return {"kind": kind, "name": name, "path": path, "changed": properties.update(owner, settings)}


def _custom_value(key, value):
    require(
        isinstance(key, str) and key and not key.startswith("_") and len(key) <= 63,
        "INVALID_KEY",
        "Custom property keys are 1-63 characters and do not start with an underscore.",
    )
    if value is None or isinstance(value, (bool, str)):
        return value
    if type(value) in (int, float):
        require(math.isfinite(value), "INVALID_VALUE", f"{key}: expected a finite number.")
        return value
    require(
        isinstance(value, list) and value,
        "INVALID_VALUE",
        f"{key}: use a boolean, number, string, or a nonempty list of numbers or of strings.",
    )
    if all(isinstance(v, str) for v in value):
        return value
    require(
        all(type(v) in (int, float) and math.isfinite(v) for v in value),
        "INVALID_VALUE",
        f"{key}: a list holds finite numbers only, or strings only.",
    )
    return [float(v) for v in value] if any(type(v) is float for v in value) else value


def set_custom_properties(kind, name, properties):
    """Set (value) or delete (null) user custom properties (ID properties) on a datablock."""
    owner = find(kind, name)
    require(owner.library is None, "LINKED_DATA", "Datablock is linked and not editable.")
    require(isinstance(properties, dict) and properties, "INVALID_ARGUMENT", "Supply properties to set.")
    values = {k: _custom_value(k, v) for k, v in properties.items()}
    previous = {k: owner.get(k, _MISSING) for k in values}
    try:
        for key, value in values.items():
            if value is None:
                if key in owner:
                    del owner[key]
            else:
                owner[key] = value
    except (TypeError, ValueError, KeyError) as exc:
        failures = []
        for key, old in previous.items():
            try:
                if old is _MISSING:
                    if key in owner:
                        del owner[key]
                else:
                    owner[key] = old
            except (TypeError, ValueError, KeyError):
                failures.append(key)
        raise AgentError("PROPERTY_UPDATE_FAILED", str(exc), restore_failures=failures) from exc
    names = [k for k in owner.keys() if not k.startswith("_")]  # noqa: SIM118 -- ID has keys(), not iteration
    return {
        "kind": kind,
        "name": owner.name,
        "custom_properties": {k: _serial(owner[k]) for k in names},
    }


_MISSING = object()
