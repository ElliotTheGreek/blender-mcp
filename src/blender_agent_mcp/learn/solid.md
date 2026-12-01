# Parametric solids and physical exports

solid_create extrudes an XY profile along local Z, centered on the local origin.
Positions, profile dimensions and depth are millimeters, converted with the caller's
explicit unit_scale_mm. Rotation is XYZ Euler radians. Profiles are rectangles
(optionally rounded), circles (including regular polygons via segments), or simple
explicit polygons. No enclosure dimensions, printer settings or tolerances are defaults.

Compose these solids with discovered Boolean/bevel modifiers to make editable shells,
cutters, posts, rails, clips and pockets. Inputs are generic geometry; a cantilever
or fastener's engineering requirements belong in the caller's design specification.
solid_inspect reports the stored profile. solid_update rebuilds the base mesh while
retaining its transform and modifier stack. It does not adjust dependent objects.

Preserve original electronics. Before a substantial edit, save a project checkpoint.
Use separate discovered/user-chosen collections for printable parts, construction
geometry and reference envelopes. Hide construction cutters from rendering.

mesh_export_stl writes evaluated, closed, positive-volume meshes as binary STL in
millimeters. Optional rotation and translation_mm affect only the exported copy,
allowing explicit print orientations. Files must not already exist. A failure can
leave completed files and a partial current file; inspect the reported paths before
retrying. Closed topology alone does not establish strength, fit or printability.

Export also validates the serialized float32 triangle coordinates. Translation or
rotation can collapse tiny Boolean slivers even when the source mesh passes. An
explicit weld_tolerance_mm enables merging nearby vertices and dissolving degenerate
edges in an export-only copy before triangulation. Zero (default) disables cleanup.
Choose a tolerance much smaller than intentional features and report it; the tool
does not select a printer tolerance. Source geometry and modifiers remain unchanged.
All targets are checked before any file is written, and each export reports source
and output triangle counts, tolerance and serialized topology validation.
