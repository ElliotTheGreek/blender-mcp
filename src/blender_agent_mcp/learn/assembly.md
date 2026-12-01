# Assembly measurements and fit reasoning

mesh_diagnostics locates evaluated degenerate triangles and invalid edges in world
millimeters. Its indices belong to the evaluated triangulation, not the editable
source mesh. Use the coordinates to identify a driving feature or coincident Boolean
boundary; do not blindly move original vertices using evaluated indices. Results
are bounded by limit and report truncation. Self-intersections are not tested.

Start with scene hierarchy and views. Map semantic labels to discovered collections
and/or objects through assembly_inspect. Any label is accepted; the server has no
predefined enclosure, electronics, punch or support collection names.

Supply unit_scale_mm: millimeters per Blender coordinate unit. Confirm the modeling
convention with scene settings and known component dimensions. A unit label alone
does not prove imported geometry was scaled correctly. Supply clearance_mm based on
the user's manufacturing process and intended fit; never silently invent a tolerance.

assembly_inspect reports evaluated dimensions and Boolean dependencies. The physical
solid is the evaluated mesh, not its original bounds and not the Boolean cutter.
Decide which objects are real parts and which are construction geometry before pairing them.

fit_check_pair evaluates two mesh solids. It checks triangle surface contacts,
closed-solid containment, and minimum triangle distance using bounded branch-and-bound.
It reports lower/upper distance bounds if the work budget is exhausted. A contained
solid is material overlap; a part inside a Boolean cavity can correctly have free space.
Contact reports include up to contact_limit overlapping triangle bounding-box
intersections (default 50, maximum 10000) in world millimeters to help locate
interference. Set 0 for only the count and distance. These boxes are not exact contact
points, penetration depths, or a complete contact manifold; truncation is explicit.

Interpret outcomes:
- material_overlap: one solid contains material from the other.
- surface_contact_or_intersection: surfaces touch or cross; tangency versus penetration is not distinguished.
- insufficient_clearance: a measured surface distance is below the requested gap.
- clearance_satisfied: modeled mesh clearance satisfies the supplied threshold under reported assumptions.
- inconclusive_topology / inconclusive_budget: resolve the issue or increase the budget; never report a pass.

This is evidence about the modeled geometry, not a guarantee of printed fit. It does
not check self-intersections, insertion/assembly motion, screw engagement, flexible
cables, thermal expansion, printer behavior or components missing from the scene.
Viewport-enabled modifiers are evaluated; check for differences in render visibility.

Mechanical clearance is not functional clearance. If a design depends on a passage
for air, light, cables or a tool, inspect that passage explicitly. Create caller-sized
clearance solids in a separate reference collection and check them against the
evaluated obstructions with fit_check_pair; use mesh_section to inspect openings.
Check connections between successive passage volumes, not only isolated endpoints.
Document any excluded proxies: a solid envelope may represent a device that has an
unmodeled internal passage. An unobstructed modeled corridor does not predict flow
rate, pressure loss, optical performance, cable bend behavior or tool accessibility.

mesh_sample_thickness uses face-centroid inward rays. Thin regions between samples
can be missed, so the reported sampled minimum is never a certified global minimum.

For adjustments: checkpoint; identify the driving dimension, cutter, modifier or
geometry-node input; make a small structured edit; rerun the affected checks; inspect
multiple views. Keep the source of each dimension and each physical assumption in the
agent's report. Do not blindly scale a whole enclosure to fix one connector opening.

mesh_section intersects evaluated triangles with an explicit world-space plane in
millimeters. Choose a plane through the material (e.g. the middle of a board), not
coplanar with its skin. tolerance_mm controls welding; choose it smaller than the
features being inspected. Closed loops include circular-fit center/radius/error.
These are geometric candidates, not automatically mounting holes: inspect their
positions, sizes and surrounding material. Open/branched components and skipped
coplanar triangles are reported; truncated results must be narrowed or requested
with a larger limit. The section can include component outlines as well as holes.

mesh_planes ranks approximately coplanar triangle groups by physical surface area.
Use explicit distance and normal quantization tolerances. A group can contain
disconnected patches; it is not automatically one physical face. Opposite dominant
board faces can provide a reliable material-midplane for mesh_section without
guessing the PCB depth from the full component bounding box.
