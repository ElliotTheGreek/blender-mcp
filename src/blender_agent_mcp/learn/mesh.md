# Mesh editing and simplification

mesh_components enumerates disconnected islands in the source mesh, without
applying modifiers or welding coincident coordinates. Its optional physical bounding
box filter can select intersecting or fully contained islands. Geometry is not a
semantic label: inspect bounds and views before deciding what each island represents.
Follow pagination and retain the revision. mesh_components_remove removes explicitly
chosen islands from local single-user meshes; it rejects stale revisions, shape keys,
and empty results. Preserve reference assets by duplicating independent mesh data
first. Blender may regenerate derived normals; inspect the resulting model.

Read vertices before editing and pass the returned revision to mesh_vertices_move.
Indices are valid only for that geometry revision. Any change to positions or topology
invalidates the revision. Do not reuse old indices after a modifier is applied.

The direct vertex tool works in Object Mode on a local, single-user mesh without
shape keys. It deliberately reports other cases rather than silently modifying shared
assets or breaking shape keys. Duplicate independent data when appropriate, or use
a context-aware operator for an Edit Mode workflow.

Supply either one offset for all selected indices, or one absolute position per index.
Choose LOCAL or WORLD explicitly when it matters. Coordinates here are Blender units,
not automatically millimeters. For whole-object physical moves use object_translate.

mesh_simplify adds an editable Decimate modifier. Reduction ratio is not a promise
that a mechanical fit remains valid. Inspect silhouettes, mating edges, holes and
thin walls, then rerun dimensional and clearance checks. Apply only when desired.

mesh_create builds a mesh object from explicit local vertices (metres, Blender units),
edges (pairs) and faces (index lists of three or more, counter-clockwise seen from the
outside so normals face out). Use it for profiles to revolve (a closed or open edge
loop, then a Screw modifier), cross-sections, and small custom parts; up to 20000
vertices per call. The object goes into collection (default the scene collection),
optionally under parent and at location. Blender's mesh validation runs; the result
reports if it corrected anything (duplicate faces, bad indices). smooth=true sets smooth
shading on every face; add a Smooth by Angle or Weighted Normal step for hard edges.
