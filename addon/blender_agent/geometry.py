"""Evaluated mesh measurements in explicitly supplied physical units.

Triangle distance uses branch-and-bound. Its lower/upper bounds are reported if
the caller's work budget is exhausted. No manufacturing tolerance is implicit.
"""

import heapq
import itertools
import math
from collections import Counter

import bpy
from mathutils import Vector, geometry
from mathutils.bvhtree import BVHTree

from .errors import require
from .scene import object_by_name


def bounds(points):
    return (
        tuple(min(p[i] for p in points) for i in range(3)),
        tuple(max(p[i] for p in points) for i in range(3)),
    )


def diagnostics(object, unit_scale_mm, limit=100):
    """Locate evaluated topology defects without changing the source or modifiers."""
    require(type(limit) is int and 1 <= limit <= 2000, "INVALID_LIMIT", "Use 1-2000 entries.")
    snap = Snapshot(object, unit_scale_mm)
    triangles = []
    edges, directions = Counter(), Counter()
    for index, (face, tri) in enumerate(zip(snap.faces, snap.triangles)):
        if (tri[1] - tri[0]).cross(tri[2] - tri[0]).length_squared <= 1e-20:
            triangles.append({"triangle_index": index, "points_mm": [list(p) for p in tri]})
        for a, b in zip(face, (*face[1:], face[0])):
            edge = (min(a, b), max(a, b))
            edges[edge] += 1
            directions[edge] += 1 if a < b else -1
    bad_edges = [
        {
            "vertex_indices": list(e),
            "points_mm": [list(snap.points[i]) for i in e],
            "incident_triangles": count,
            "orientation_balance": directions[e],
        }
        for e, count in edges.items()
        if count != 2 or directions[e] != 0
    ]
    return {
        "summary": snap.summary(),
        "degenerate_triangles": triangles[:limit],
        "problem_edges": bad_edges[:limit],
        "truncated": len(triangles) > limit or len(bad_edges) > limit,
        "note": "Evaluated triangulation indices; not original mesh indices. Does not test self-intersections.",
    }


def box_distance(a, b):
    return sum(max(a[0][i] - b[1][i], b[0][i] - a[1][i], 0) ** 2 for i in range(3))


class Snapshot:
    def __init__(self, name, unit_scale_mm):
        require(
            type(unit_scale_mm) in (int, float) and math.isfinite(unit_scale_mm) and unit_scale_mm > 0,
            "INVALID_UNITS",
            "Supply a positive, finite millimeters-per-Blender-unit conversion.",
        )
        obj = object_by_name(name, mesh=True)
        evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
        mesh = evaluated.to_mesh()
        try:
            mesh.calc_loop_triangles()
            self.points = [evaluated.matrix_world @ v.co * unit_scale_mm for v in mesh.vertices]
            self.faces = [tuple(t.vertices) for t in mesh.loop_triangles]
        finally:
            evaluated.to_mesh_clear()
        require(self.points and self.faces, "EMPTY_MESH", f"{name} has no evaluated mesh surface.")
        require(
            all(math.isfinite(x) for p in self.points for x in p),
            "INVALID_GEOMETRY",
            "Mesh has non-finite coordinates.",
        )
        self.name = name
        self.box = bounds(self.points)
        self.triangles = [tuple(self.points[i] for i in f) for f in self.faces]
        counts, directions = Counter(), Counter()
        self.parents = list(range(len(self.points)))

        def root(i):
            while self.parents[i] != i:
                self.parents[i] = self.parents[self.parents[i]]
                i = self.parents[i]
            return i

        self.degenerate = 0
        for face, tri in zip(self.faces, self.triangles):
            if (tri[1] - tri[0]).cross(tri[2] - tri[0]).length_squared <= 1e-20:
                self.degenerate += 1
            for a, b in zip(face, (*face[1:], face[0])):
                edge = (min(a, b), max(a, b))
                counts[edge] += 1
                directions[edge] += 1 if a < b else -1
                self.parents[root(a)] = root(b)
        self.nonmanifold_edges = sum(v != 2 for v in counts.values())
        self.inconsistent_edges = sum(counts[e] == 2 and v != 0 for e, v in directions.items())
        self.closed = not (self.nonmanifold_edges or self.inconsistent_edges or self.degenerate)
        used = {i for f in self.faces for i in f}
        self.components = list({root(i): self.points[i] for i in used}.values())
        self.signed_volume = sum(a.dot(b.cross(c)) for a, b, c in self.triangles) / 6
        self.tree = BVHTree.FromPolygons(self.points, self.faces, all_triangles=True)
        self.extent = max((Vector(self.box[1]) - Vector(self.box[0])).length, 1e-6)
        self.epsilon = max(self.extent * 1e-7, 1e-7)

    def summary(self):
        return {
            "object": self.name,
            "bounds_mm": self.box,
            "dimensions_mm": [self.box[1][i] - self.box[0][i] for i in range(3)],
            "vertices": len(self.points),
            "triangles": len(self.faces),
            "closed_oriented_surface": self.closed,
            "nonmanifold_edges": self.nonmanifold_edges,
            "inconsistent_edges": self.inconsistent_edges,
            "degenerate_triangles": self.degenerate,
            "components": len(self.components),
            "signed_volume_mm3": self.signed_volume if self.closed else None,
            "geometry": "evaluated mesh with viewport-enabled modifiers",
        }

    def contains(self, point):
        answers = []
        for direction in (Vector((1, 0.137, 0.371)), Vector((0.277, 1, 0.193)), Vector((0.163, 0.331, 1))):
            direction.normalize()
            origin, hits = point.copy(), 0
            for _ in range(len(self.faces) + 1):
                hit, _normal, _index, distance = self.tree.ray_cast(origin, direction, self.extent * 4)
                if hit is None:
                    break
                if distance < self.epsilon:
                    if hits == 0:
                        return None  # Query point lies on or numerically near the surface.
                    # A float32 ray origin can round back onto a previously crossed
                    # face. Skip that numerical repeat, never count it as a new hit.
                    origin += direction * (self.epsilon * 4)
                    continue
                hits += 1
                origin = hit + direction * (self.epsilon * 4)
            else:
                return None  # An exhausted traversal is not an inside/outside proof.
            answers.append(hits % 2 == 1)
        return answers[0] if len(set(answers)) == 1 else None


def segment_distance(p1, q1, p2, q2):
    d1, d2, r = q1 - p1, q2 - p2, p1 - p2
    a, e, f = d1.dot(d1), d2.dot(d2), d2.dot(r)
    clamp = lambda x: max(0.0, min(1.0, x))
    if a <= 1e-24 and e <= 1e-24:
        return r.length_squared
    if a <= 1e-24:
        s, t = 0, clamp(f / e)
    else:
        c = d1.dot(r)
        if e <= 1e-24:
            t, s = 0, clamp(-c / a)
        else:
            b = d1.dot(d2)
            denom = a * e - b * b
            s = clamp((b * f - c * e) / denom) if denom > 1e-24 else 0
            t = (b * s + f) / e
            if t < 0:
                t, s = 0, clamp(-c / a)
            elif t > 1:
                t, s = 1, clamp((b - c) / a)
    return ((p1 + d1 * s) - (p2 + d2 * t)).length_squared


def triangle_distance(a, b):
    best = min((p - geometry.closest_point_on_tri(p, *b)).length_squared for p in a)
    best = min(best, *((p - geometry.closest_point_on_tri(p, *a)).length_squared for p in b))
    for i in range(3):
        for j in range(3):
            best = min(best, segment_distance(a[i], a[(i + 1) % 3], b[j], b[(j + 1) % 3]))
    return best


class Node:
    def __init__(self, triangles):
        self.box = bounds([p for tri in triangles for p in tri])
        self.children = None
        self.triangles = triangles
        if len(triangles) > 8:
            axis = max(range(3), key=lambda i: self.box[1][i] - self.box[0][i])
            ordered = sorted(triangles, key=lambda t: sum(p[axis] for p in t))
            middle = len(ordered) // 2
            self.children = (Node(ordered[:middle]), Node(ordered[middle:]))
            self.triangles = None


def surface_distance(a, b, budget):
    left, right = Node(a.triangles), Node(b.triangles)
    best = triangle_distance(a.triangles[0], b.triangles[0])
    counter = itertools.count()
    pending = [(box_distance(left.box, right.box), next(counter), left, right)]
    used = 0
    while pending and used < budget:
        lower, _, x, y = heapq.heappop(pending)
        if lower >= best:
            continue
        if x.children is None and y.children is None:
            for tx in x.triangles:
                for ty in y.triangles:
                    best = min(best, triangle_distance(tx, ty))
                    used += 1
        else:
            pairs = (
                [(child, y) for child in x.children] if x.children else [(x, child) for child in y.children]
            )
            for nx, ny in pairs:
                bound = box_distance(nx.box, ny.box)
                if bound < best:
                    heapq.heappush(pending, (bound, next(counter), nx, ny))
    lower = min(best, pending[0][0]) if pending else best
    return {
        "lower_mm": math.sqrt(max(0, lower)),
        "upper_mm": math.sqrt(max(0, best)),
        "converged": not pending or lower >= best,
        "triangle_comparisons": used,
    }


def measure(objects, unit_scale_mm):
    bpy.context.view_layer.update()
    return {
        "unit_scale_mm": unit_scale_mm,
        "objects": [Snapshot(name, unit_scale_mm).summary() for name in objects],
    }


def check_pair(a, b, clearance_mm, unit_scale_mm, budget=200000, contact_limit=50):
    require(a != b, "SAME_OBJECT", "Choose two different objects.")
    require(
        type(clearance_mm) in (int, float) and math.isfinite(clearance_mm) and clearance_mm >= 0,
        "INVALID_CLEARANCE",
        "Supply a nonnegative physical clearance in millimeters.",
    )
    require(
        type(budget) is int and 100 <= budget <= 2_000_000,
        "INVALID_BUDGET",
        "Budget must be 100-2000000 comparisons.",
    )
    require(
        type(contact_limit) is int and 0 <= contact_limit <= 10000,
        "INVALID_CONTACT_LIMIT",
        "Contact limit must be 0-10000 triangle pairs.",
    )
    bpy.context.view_layer.update()
    x, y = Snapshot(a, unit_scale_mm), Snapshot(b, unit_scale_mm)
    contacts = x.tree.overlap(y.tree)
    crossings = len(contacts)
    contact_bounds = []
    for i, j in contacts[:contact_limit]:
        ax, by = bounds(x.triangles[i]), bounds(y.triangles[j])
        contact_bounds.append(
            [
                [max(ax[0][k], by[0][k]) for k in range(3)],
                [min(ax[1][k], by[1][k]) for k in range(3)],
            ]
        )
    containment = None
    if not crossings and x.closed and y.closed:
        tests = [y.contains(p) for p in x.components] + [x.contains(p) for p in y.components]
        containment = True if True in tests else (None if None in tests else False)
    if crossings:
        distance = {"lower_mm": 0, "upper_mm": 0, "converged": True, "triangle_comparisons": 0}
    else:
        distance = surface_distance(x, y, budget)
        numerical_epsilon = max(x.epsilon, y.epsilon)
        distance["lower_mm"] = max(0, distance["lower_mm"] - numerical_epsilon)
        distance["upper_mm"] += numerical_epsilon
    distance["numerical_epsilon_mm"] = max(x.epsilon, y.epsilon)
    if containment is True:
        outcome = "material_overlap"
    elif crossings:
        outcome = "surface_contact_or_intersection"
    elif distance["upper_mm"] < clearance_mm:
        outcome = "insufficient_clearance"
    elif not x.closed or not y.closed or containment is None:
        outcome = "inconclusive_topology"
    elif distance["lower_mm"] >= clearance_mm:
        outcome = "clearance_satisfied"
    else:
        outcome = "inconclusive_budget"
    return {
        "a": a,
        "b": b,
        "outcome": outcome,
        "required_clearance_mm": clearance_mm,
        "unit_scale_mm": unit_scale_mm,
        "surface_distance": distance,
        "intersecting_triangle_pairs": crossings,
        "contact_triangle_bounds_mm": contact_bounds,
        "contact_bounds_truncated": crossings > len(contact_bounds),
        "solid_containment_overlap": containment,
        "a_geometry": x.summary(),
        "b_geometry": y.summary(),
        "limitations": [
            "Triangle contact does not distinguish tangency from penetration.",
            "Self-intersections, assembly insertion paths and unmodeled parts are not checked.",
            "Physical fit still depends on real component dimensions and manufacturing tolerances.",
        ],
    }


def sample_thickness(object, unit_scale_mm, minimum_mm, samples=200):
    require(
        minimum_mm > 0 and math.isfinite(minimum_mm),
        "INVALID_THICKNESS",
        "Supply a positive minimum wall thickness.",
    )
    require(type(samples) is int and 1 <= samples <= 5000, "INVALID_SAMPLES", "Use 1-5000 samples.")
    surface = Snapshot(object, unit_scale_mm)
    require(surface.closed, "INVALID_SOLID", "Wall sampling requires a closed, consistently oriented mesh.")
    indices = sorted(
        {
            int(i * len(surface.faces) / min(samples, len(surface.faces)))
            for i in range(min(samples, len(surface.faces)))
        }
    )
    measurements = []
    missing = 0
    for i in indices:
        a, b, c = surface.triangles[i]
        point = (a + b + c) / 3
        normal = (b - a).cross(c - a).normalized()
        inward = -normal if surface.signed_volume > 0 else normal
        origin = point + inward * surface.epsilon
        hit, _, _, distance = surface.tree.ray_cast(origin, inward, surface.extent * 2)
        if hit is None:
            missing += 1
        else:
            measurements.append(
                {"triangle": i, "point_mm": list(point), "thickness_mm": distance + surface.epsilon}
            )
    thin = sorted(
        (m for m in measurements if m["thickness_mm"] < minimum_mm), key=lambda m: m["thickness_mm"]
    )
    return {
        "object": object,
        "requested_minimum_mm": minimum_mm,
        "sampled_minimum_mm": min((m["thickness_mm"] for m in measurements), default=None),
        "samples_measured": len(measurements),
        "missed_rays": missing,
        "thin_sample_count": len(thin),
        "thin_samples": thin[:100],
        "global_minimum_certified": False,
        "method": "Deterministic triangle-centroid inward rays; local features between samples can be missed.",
    }
