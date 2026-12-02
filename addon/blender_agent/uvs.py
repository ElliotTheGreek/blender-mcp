"""Metric UV projection and texel-density measurement on mesh faces chosen by material or normal."""

import math

from mathutils import Vector

from .errors import require
from .scene import object_by_name, vector

MODES = {"BOX", "PLANE", "CYLINDER", "POLAR"}
TAU = 2 * math.pi


def _basis(axis, u_axis=None):
    a = Vector(vector(axis))
    require(a.length > 1e-9, "INVALID_AXIS", "axis must be nonzero.")
    a.normalize()
    if u_axis is not None:
        e1 = Vector(vector(u_axis))
        e1 = e1 - a * e1.dot(a)
        require(e1.length > 1e-9, "INVALID_AXIS", "u_axis must not be parallel to axis.")
    else:
        helper = Vector((0, 0, 1)) if abs(a.z) < 0.9 else Vector((1, 0, 0))
        e1 = helper.cross(a)
    e1.normalize()
    e2 = a.cross(e1)
    return a, e1, e2


def _faces(mesh, materials, slot_names, normal_direction, max_angle_deg, normal_abs, invert):
    chosen = []
    material_indices = None
    if materials is not None:
        require(isinstance(materials, list) and materials, "INVALID_FILTER", "materials is a list of names.")
        material_indices = {i for i, n in enumerate(slot_names) if n in materials}
        require(
            material_indices,
            "MATERIAL_NOT_FOUND",
            "None of those materials is in the object's slots.",
            slots=slot_names,
        )
    direction = None
    if normal_direction is not None:
        direction = Vector(vector(normal_direction))
        require(direction.length > 1e-9, "INVALID_FILTER", "normal_direction must be nonzero.")
        direction.normalize()
        require(
            type(max_angle_deg) in (int, float) and 0 <= max_angle_deg <= 180,
            "INVALID_FILTER",
            "max_angle_deg (0-180) is required with normal_direction.",
        )
        limit = math.cos(math.radians(max_angle_deg))
    for poly in mesh.polygons:
        keep = True
        if material_indices is not None and poly.material_index not in material_indices:
            keep = False
        if keep and direction is not None:
            d = poly.normal.dot(direction)
            keep = (abs(d) if normal_abs else d) >= limit - 1e-9
        if keep != bool(invert):
            chosen.append(poly)
    return chosen


def _face_angles(points, origin, e1, e2):
    raw = [math.atan2((p - origin).dot(e2), (p - origin).dot(e1)) for p in points]
    first = raw[0]
    out = []
    for t in raw:
        d = (t - first + math.pi) % TAU - math.pi
        out.append(first + d)
    mean = sum(out) / len(out)
    shift = TAU * math.floor((mean + math.pi) / TAU)
    return [t - shift for t in out]


def project(
    object,
    mode,
    scale,
    scale_v=None,
    uv_map="UVMap",
    origin=None,
    axis=None,
    u_axis=None,
    radius=None,
    wrap_tiles=False,
    materials=None,
    normal_direction=None,
    max_angle_deg=None,
    normal_abs=False,
    invert_filter=False,
    offset=None,
    swap_uv=False,
    flip_u=False,
    flip_v=False,
    texture_px=None,
):
    """Write metric UVs (1 UV unit = `scale` metres, object-local) to chosen faces."""
    obj = object_by_name(object, mesh=True, editable=True)
    require(obj.mode == "OBJECT", "WRONG_MODE", "UV projection requires Object Mode.")
    require(mode in MODES, "INVALID_MODE", "Modes: " + ", ".join(sorted(MODES)))
    require(
        type(scale) in (int, float) and scale > 0 and math.isfinite(scale),
        "INVALID_SCALE",
        "scale is metres per UV unit (> 0).",
    )
    if scale_v is None:
        scale_v = scale
    require(
        type(scale_v) in (int, float) and scale_v > 0 and math.isfinite(scale_v),
        "INVALID_SCALE",
        "scale_v is metres per V unit (> 0).",
    )
    require(isinstance(uv_map, str) and uv_map, "INVALID_UV_MAP", "Name the UV map.")
    if radius is not None:
        require(type(radius) in (int, float) and radius > 0, "INVALID_RADIUS", "radius must be > 0.")
    off = Vector(offset) if offset is not None else Vector((0, 0))
    if offset is not None:
        require(
            isinstance(offset, list) and len(offset) == 2 and all(type(v) in (int, float) for v in offset),
            "INVALID_OFFSET",
            "offset is [u, v].",
        )
    o = Vector(vector(origin)) if origin is not None else Vector((0, 0, 0))
    if mode in {"PLANE", "CYLINDER", "POLAR"}:
        require(axis is not None, "INVALID_AXIS", f"{mode} needs an axis.")
        a, e1, e2 = _basis(axis, u_axis)
    if texture_px is not None:
        require(
            type(texture_px) is int and texture_px > 0, "INVALID_TEXTURE_SIZE", "texture_px is an integer."
        )
    mesh = obj.data
    slot_names = [s.material.name if s.material else "" for s in obj.material_slots]
    faces = _faces(mesh, materials, slot_names, normal_direction, max_angle_deg, normal_abs, invert_filter)
    require(faces, "NO_FACES", "No faces match the filter.")
    created = mesh.uv_layers.get(uv_map) is None
    layer = mesh.uv_layers.get(uv_map) or mesh.uv_layers.new(name=uv_map)
    require(layer is not None, "UV_LIMIT", "Blender refused a new UV map (the limit is 8).")
    data = layer.data
    verts = mesh.vertices
    area3d = area_uv = 0.0
    lo = [math.inf, math.inf]
    hi = [-math.inf, -math.inf]
    for poly in faces:
        loops = list(poly.loop_indices)
        pts = [verts[mesh.loops[li].vertex_index].co for li in loops]
        if mode == "BOX":
            n = poly.normal
            k = max(range(3), key=lambda i: abs(n[i]))
            sign = 1 if n[k] >= 0 else -1
            if k == 0:
                uvs = [((p.y - o.y) * sign, p.z - o.z) for p in pts]
            elif k == 1:
                uvs = [((p.x - o.x) * -sign, p.z - o.z) for p in pts]
            else:
                uvs = [(p.x - o.x, (p.y - o.y) * sign) for p in pts]
            uvs = [(u / scale, v / scale_v) for u, v in uvs]
        elif mode == "PLANE":
            uvs = [((p - o).dot(e1) / scale, (p - o).dot(e2) / scale_v) for p in pts]
        else:
            thetas = _face_angles(pts, o, e1, e2)
            rho = [((p - o) - a * (p - o).dot(a)).length for p in pts]
            r = radius if radius is not None else sum(rho) / len(rho)
            if wrap_tiles:
                tiles = max(1, round(TAU * r / scale))
                us = [t / TAU * tiles for t in thetas]
            else:
                us = [t * r / scale for t in thetas]
            if mode == "CYLINDER":
                vs = [(p - o).dot(a) / scale_v for p in pts]
            else:
                vs = [x / scale_v for x in rho]
            uvs = list(zip(us, vs))
        out = []
        for u, v in uvs:
            if swap_uv:
                u, v = v, u
            if flip_u:
                u = -u
            if flip_v:
                v = -v
            out.append((u + off.x, v + off.y))
        for li, (u, v) in zip(loops, out):
            data[li].uv = (u, v)
            lo[0], lo[1] = min(lo[0], u), min(lo[1], v)
            hi[0], hi[1] = max(hi[0], u), max(hi[1], v)
        area3d += poly.area
        area_uv += _uv_area(out)
    mesh.update()
    result = {
        "object": obj.name,
        "uv_map": layer.name,
        "created": created,
        "faces_mapped": len(faces),
        "faces_total": len(mesh.polygons),
        "uv_bounds": [lo, hi],
        "metres_per_uv_measured": math.sqrt(area3d / area_uv) if area_uv > 1e-12 else None,
        "metres_per_uv": [scale, scale_v],
        "mesh_users": mesh.users,
    }
    if texture_px and area_uv > 1e-12:
        result["px_per_m"] = texture_px * math.sqrt(area_uv / area3d) if area3d > 1e-12 else None
    return result


def _uv_area(uvs):
    s = 0.0
    for i in range(len(uvs)):
        u1, v1 = uvs[i]
        u2, v2 = uvs[(i + 1) % len(uvs)]
        s += u1 * v2 - u2 * v1
    return abs(s) / 2


def _percentile(values, q):
    if not values:
        return None
    ordered = sorted(values)
    k = min(len(ordered) - 1, max(0, round(q * (len(ordered) - 1))))
    return ordered[k]


def density(object, texture_px, uv_map=None):
    """Texel density (px per metre, world scale) and UV coverage per material slot."""
    obj = object_by_name(object, mesh=True)
    require(type(texture_px) is int and texture_px > 0, "INVALID_TEXTURE_SIZE", "texture_px is an integer.")
    mesh = obj.data
    layer = mesh.uv_layers.get(uv_map) if uv_map else mesh.uv_layers.active
    require(layer is not None, "NO_UV_MAP", "The mesh has no such UV map.")
    m = obj.matrix_world
    world = [m @ v.co for v in mesh.vertices]
    slots = [s.material.name if s.material else "" for s in obj.material_slots] or [""]
    groups = {}
    for poly in mesh.polygons:
        loops = list(poly.loop_indices)
        uvs = [tuple(layer.data[li].uv) for li in loops]
        pts = [world[mesh.loops[li].vertex_index] for li in loops]
        a3 = _poly_area(pts)
        au = _uv_area(uvs)
        key = slots[poly.material_index] if poly.material_index < len(slots) else ""
        g = groups.setdefault(
            key,
            {
                "faces": 0,
                "area_m2": 0.0,
                "uv_area": 0.0,
                "density": [],
                "zero_uv": 0,
                "lo": [math.inf, math.inf],
                "hi": [-math.inf, -math.inf],
            },
        )
        g["faces"] += 1
        g["area_m2"] += a3
        g["uv_area"] += au
        if au < 1e-14:
            g["zero_uv"] += 1
        elif a3 > 1e-14:
            g["density"].append(texture_px * math.sqrt(au / a3))
        for u, v in uvs:
            g["lo"] = [min(g["lo"][0], u), min(g["lo"][1], v)]
            g["hi"] = [max(g["hi"][0], u), max(g["hi"][1], v)]
    report = {}
    for key, g in groups.items():
        report[key or "(no material)"] = {
            "faces": g["faces"],
            "area_m2": round(g["area_m2"], 6),
            "px_per_m_mean": round(texture_px * math.sqrt(g["uv_area"] / g["area_m2"]), 2)
            if g["area_m2"] > 1e-12 and g["uv_area"] > 1e-14
            else None,
            "px_per_m_p5": _percentile(g["density"], 0.05),
            "px_per_m_p95": _percentile(g["density"], 0.95),
            "zero_area_uv_faces": g["zero_uv"],
            "uv_bounds": [g["lo"], g["hi"]],
        }
    return {
        "object": obj.name,
        "uv_map": layer.name,
        "texture_px": texture_px,
        "space": "WORLD",
        "slots": report,
    }


def _poly_area(points):
    if len(points) < 3:
        return 0.0
    total = Vector((0, 0, 0))
    for i in range(1, len(points) - 1):
        total += (points[i] - points[0]).cross(points[i + 1] - points[0])
    return total.length / 2
