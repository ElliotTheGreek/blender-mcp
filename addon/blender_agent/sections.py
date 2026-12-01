"""Planar cross-sections of evaluated meshes, with geometric loop measurements."""

import math
from collections import defaultdict

from mathutils import Matrix, Vector

from .errors import require
from .geometry import Snapshot
from .scene import vector


def planes(object, unit_scale_mm, distance_tolerance_mm, normal_tolerance, limit=30):
    require(
        type(distance_tolerance_mm) in (int, float)
        and math.isfinite(distance_tolerance_mm)
        and distance_tolerance_mm > 0,
        "INVALID_TOLERANCE",
        "Provide a positive distance tolerance.",
    )
    require(
        type(normal_tolerance) in (int, float)
        and math.isfinite(normal_tolerance)
        and 0 < normal_tolerance < 1,
        "INVALID_TOLERANCE",
        "Provide a normal quantization between 0 and 1.",
    )
    require(type(limit) is int and 1 <= limit <= 1000, "INVALID_LIMIT", "Use limit 1-1000.")
    snap = Snapshot(object, unit_scale_mm)
    groups = {}
    for a, b, c in snap.triangles:
        cross = (b - a).cross(c - a)
        area = cross.length / 2
        if area < 1e-12:
            continue
        n = cross.normalized()
        centroid = (a + b + c) / 3
        distance = n.dot(centroid)
        key = (*[round(x / normal_tolerance) for x in n], round(distance / distance_tolerance_mm))
        if key not in groups:
            groups[key] = {"normal": n, "weighted_center": Vector((0, 0, 0)), "area_mm2": 0, "triangles": 0}
        group = groups[key]
        group["weighted_center"] += centroid * area
        group["area_mm2"] += area
        group["triangles"] += 1
    ranked = sorted(groups.values(), key=lambda g: g["area_mm2"], reverse=True)
    return {
        "object": object,
        "planes": [
            {
                "normal": list(g["normal"]),
                "center_mm": list(g["weighted_center"] / g["area_mm2"]),
                "area_mm2": g["area_mm2"],
                "triangles": g["triangles"],
            }
            for g in ranked[:limit]
        ],
        "total": len(ranked),
        "truncated": len(ranked) > limit,
        "note": "Quantized coplanar triangle groups, possibly disconnected. Inspect before assigning semantic roles.",
    }


def section(object, origin_mm, normal, unit_scale_mm, tolerance_mm, limit=250):
    require(
        type(tolerance_mm) in (int, float) and math.isfinite(tolerance_mm) and tolerance_mm > 0,
        "INVALID_TOLERANCE",
        "Supply a positive section welding tolerance in millimeters.",
    )
    require(type(limit) is int and 1 <= limit <= 2000, "INVALID_LIMIT", "Use limit 1-2000.")
    origin, n = Vector(vector(origin_mm)), Vector(vector(normal))
    require(n.length > 0, "INVALID_NORMAL", "Plane normal must be nonzero.")
    n.normalize()
    reference = min((Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1))), key=lambda v: abs(v.dot(n)))
    u = (reference - reference.dot(n) * n).normalized()
    v = n.cross(u).normalized()
    snap = Snapshot(object, unit_scale_mm)
    tolerance = tolerance_mm
    positions, buckets = [], defaultdict(list)

    def weld(p):
        cell = tuple(math.floor(c / tolerance) for c in p)
        for dx in [-1, 0, 1]:
            for dy in [-1, 0, 1]:
                for dz in [-1, 0, 1]:
                    for index in buckets[(cell[0] + dx, cell[1] + dy, cell[2] + dz)]:
                        if (positions[index] - p).length <= tolerance:
                            return index
        index = len(positions)
        positions.append(p)
        buckets[cell].append(index)
        return index

    edges = set()
    coplanar = 0
    for triangle in snap.triangles:
        distances = [n.dot(p - origin) for p in triangle]
        if all(abs(d) <= tolerance for d in distances):
            coplanar += 1
            continue
        hits = []
        for i in range(3):
            a, b = triangle[i], triangle[(i + 1) % 3]
            da, db = distances[i], distances[(i + 1) % 3]
            if abs(da) <= tolerance:
                hits.append(a)
            if (da < -tolerance and db > tolerance) or (db < -tolerance and da > tolerance):
                hits.append(a + (b - a) * (da / (da - db)))
        unique = []
        for p in hits:
            if all((p - q).length > tolerance for q in unique):
                unique.append(p)
        if len(unique) == 2:
            a, b = map(weld, unique)
            if a != b:
                edges.add(tuple(sorted((a, b))))
    adjacency = defaultdict(set)
    for a, b in edges:
        adjacency[a].add(b)
        adjacency[b].add(a)
    unused = set(adjacency)
    loops, ambiguous = [], []
    while unused:
        start = min(unused)
        component, stack = set(), [start]
        while stack:
            current = stack.pop()
            if current in component:
                continue
            component.add(current)
            stack.extend(adjacency[current] - component)
        unused -= component
        if not all(len(adjacency[i]) == 2 for i in component):
            ambiguous.append(
                {
                    "vertices": len(component),
                    "branch_or_endpoints": sum(len(adjacency[i]) != 2 for i in component),
                }
            )
            continue
        ordered, previous, current = [], None, start
        while current not in ordered:
            ordered.append(current)
            following = next(i for i in sorted(adjacency[current]) if i != previous)
            previous, current = current, following
        points = [positions[i] for i in ordered]
        xy = [Vector(((p - origin).dot(u), (p - origin).dot(v))) for p in points]
        # Remove intermediate collinear points introduced by mesh triangulation.
        changed = True
        while changed and len(xy) > 3:
            changed = False
            for i in range(len(xy)):
                a, b, c = xy[i - 1], xy[i], xy[(i + 1) % len(xy)]
                if abs((b - a).x * (c - b).y - (b - a).y * (c - b).x) <= tolerance * max(
                    (b - a).length + (c - b).length, 1e-9
                ):
                    del xy[i]
                    changed = True
                    break
        area = sum(a.x * b.y - b.x * a.y for a, b in zip(xy, xy[1:] + xy[:1])) / 2
        perimeter = sum((a - b).length for a, b in zip(xy, xy[1:] + xy[:1]))
        center = sum(xy, Vector((0, 0))) / len(xy)
        circle = None
        if len(xy) >= 6:
            # Least-squares circle fit after centering improves conditioning.
            q = [p - center for p in xy]
            matrix = Matrix(
                (
                    (sum(p.x * p.x for p in q), sum(p.x * p.y for p in q), sum(p.x for p in q)),
                    (sum(p.x * p.y for p in q), sum(p.y * p.y for p in q), sum(p.y for p in q)),
                    (sum(p.x for p in q), sum(p.y for p in q), len(q)),
                )
            )
            if abs(matrix.determinant()) > 1e-16:
                rhs = Vector(
                    (
                        -sum(p.x * p.length_squared for p in q),
                        -sum(p.y * p.length_squared for p in q),
                        -sum(p.length_squared for p in q),
                    )
                )
                a, b, c = matrix.inverted() @ rhs
                local = Vector((-a / 2, -b / 2))
                radius2 = local.length_squared - c
                if radius2 > 0:
                    radius = math.sqrt(radius2)
                    center_xy = center + local
                    residual = max(abs((p - center_xy).length - radius) for p in xy)
                    circle = {
                        "center_mm": list(origin + u * center_xy.x + v * center_xy.y),
                        "radius_mm": radius,
                        "max_radial_error_mm": residual,
                    }
        loops.append(
            {
                "vertices": len(xy),
                "area_mm2": abs(area),
                "perimeter_mm": perimeter,
                "center_mm": list(origin + u * center.x + v * center.y),
                "bounds_2d_mm": [
                    [min(p[i] for p in xy) for i in range(2)],
                    [max(p[i] for p in xy) for i in range(2)],
                ],
                "circle_fit": circle,
                "points_mm": [list(origin + u * p.x + v * p.y) for p in xy],
            }
        )
    loops.sort(key=lambda x: x["area_mm2"], reverse=True)
    return {
        "object": object,
        "origin_mm": list(origin),
        "normal": list(n),
        "basis_u": list(u),
        "basis_v": list(v),
        "loops": loops[:limit],
        "total_loops": len(loops),
        "truncated": len(loops) > limit,
        "ambiguous_components": ambiguous,
        "coplanar_triangles_skipped": coplanar,
        "tolerance_mm": tolerance,
        "note": "Loop fits are geometric candidates, not semantic mounting-hole identification. Move the plane off coplanar surfaces.",
    }
