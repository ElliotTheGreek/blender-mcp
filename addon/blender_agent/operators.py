"""Runtime discovery and structured invocation of installed Blender operators."""

import re

import bpy

from .errors import require


def resolve(operator):
    require(
        isinstance(operator, str) and re.fullmatch(r"[a-z]\w*\.[a-z]\w*", operator),
        "INVALID_OPERATOR",
        "Use an operator identifier such as mesh.primitive_cube_add.",
    )
    namespace, name = operator.split(".")
    fn = getattr(getattr(bpy.ops, namespace), name)
    try:
        fn.get_rna_type()
    except (KeyError, AttributeError):
        require(False, "OPERATOR_NOT_FOUND", f"Installed Blender has no operator {operator}.")
    return fn


def search(query="", offset=0, limit=30):
    require(
        type(offset) is int and offset >= 0 and type(limit) is int and 1 <= limit <= 100,
        "INVALID_PAGE",
        "Use offset >= 0 and limit 1-100.",
    )
    matches = []
    for group in dir(bpy.ops):
        if group.startswith("_"):
            continue
        for name in dir(getattr(bpy.ops, group)):
            if not name.startswith("_"):
                identifier = group + "." + name
                if query.lower() in identifier.lower():
                    matches.append(identifier)
    matches.sort()
    return {
        "operators": matches[offset : offset + limit],
        "total": len(matches),
        "next_offset": offset + limit if offset + limit < len(matches) else None,
    }


def fields(rna, depth=0):
    result = []
    for p in rna.properties:
        if p.identifier == "rna_type":
            continue
        field = {
            "name": p.identifier,
            "type": p.type,
            "description": p.description,
            "required": p.is_required,
        }
        if p.type in {"INT", "FLOAT"}:
            field.update(min=p.hard_min, max=p.hard_max)
        if p.type == "ENUM":
            field["choices"] = [e.identifier for e in p.enum_items]
            field["multiple"] = p.is_enum_flag
        if getattr(p, "is_array", False):
            field["length"] = p.array_length
        if p.type in {"POINTER", "COLLECTION"} and depth < 3:
            field["fields"] = fields(p.fixed_type, depth + 1)
        result.append(field)
    return result


def describe(operator):
    fn = resolve(operator)
    rna = fn.get_rna_type()
    return {
        "operator": operator,
        "description": rna.description,
        "properties": fields(rna),
        "poll_in_current_context": fn.poll(),
        "mode": bpy.context.mode,
        "areas": sorted({a.type for w in bpy.context.window_manager.windows for a in w.screen.areas}),
    }


def run(operator, properties=None, objects=None, mode=None, area_type=None):
    fn = resolve(operator)
    properties = properties or {}
    require(isinstance(properties, dict), "INVALID_PROPERTIES", "Operator properties must be a JSON object.")
    allowed = {p.identifier: p for p in fn.get_rna_type().properties}
    require(
        set(properties) <= set(allowed) - {"rna_type"},
        "UNKNOWN_PROPERTY",
        "Inspect the operator's current schema first.",
    )
    props = dict(properties)
    for key, value in props.items():
        if allowed[key].type == "ENUM" and allowed[key].is_enum_flag and isinstance(value, list):
            props[key] = set(value)
    override = {}
    if area_type:
        match = next(
            (
                (w, a)
                for w in bpy.context.window_manager.windows
                for a in w.screen.areas
                if a.type == area_type
            ),
            None,
        )
        require(
            match is not None, "MISSING_EDITOR", f"Open a {area_type} editor before invoking this operator."
        )
        window, area = match
        override.update(window=window, area=area)
        region = next((r for r in area.regions if r.type == "WINDOW"), None)
        if region:
            override["region"] = region
    previous_selected = [o.name for o in bpy.context.selected_objects]
    previous_active = bpy.context.view_layer.objects.active
    previous_name = previous_active.name if previous_active else None
    previous_mode = previous_active.mode if previous_active else "OBJECT"
    previous_file = bpy.data.filepath
    resolved = None
    if objects is not None:
        require(objects, "INVALID_SELECTION", "Explicit selection must contain at least one object.")
        resolved = [bpy.context.view_layer.objects.get(name) for name in objects]
        require(
            all(o is not None for o in resolved),
            "NOT_IN_VIEW_LAYER",
            "All requested objects must be in the active view layer.",
        )
    try:
        if resolved is not None:
            if bpy.context.object and bpy.context.object.mode != "OBJECT":
                bpy.ops.object.mode_set(mode="OBJECT")
            for obj in bpy.context.selected_objects:
                obj.select_set(False)
            for obj in resolved:
                obj.select_set(True)
            bpy.context.view_layer.objects.active = resolved[0]
        with bpy.context.temp_override(**override):
            if mode:
                bpy.ops.object.mode_set(mode=mode)
            require(
                fn.poll(),
                "WRONG_CONTEXT",
                "Operator cannot run in the requested context. Read operator_describe and adjust selection/mode/editor.",
            )
            outcome = fn("EXEC_DEFAULT", **props)
            require(
                "FINISHED" in outcome,
                "OPERATOR_NOT_FINISHED",
                f"Operator returned {sorted(outcome)}. Inspect before retrying.",
            )
        return {"operator": operator, "result": sorted(outcome)}
    finally:
        if (resolved is not None or mode) and bpy.data.filepath == previous_file:
            if bpy.context.object and bpy.context.object.mode != "OBJECT":
                bpy.ops.object.mode_set(mode="OBJECT")
            for obj in bpy.context.selected_objects:
                obj.select_set(False)
            for name in previous_selected:
                obj = bpy.context.view_layer.objects.get(name)
                if obj:
                    obj.select_set(True)
            previous = bpy.context.view_layer.objects.get(previous_name) if previous_name else None
            bpy.context.view_layer.objects.active = previous
            if previous and previous_mode != "OBJECT":
                bpy.ops.object.mode_set(mode=previous_mode)
