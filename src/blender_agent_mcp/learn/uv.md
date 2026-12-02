# Metric UV projection and texel density

uv_project writes UVs to chosen faces of a mesh object in Object Mode. Coordinates are
the object's local space; scale is metres per UV unit (scale=1 gives 1 UV = 1 m, so a
texture tiles once per metre; scale=0.5 tiles twice per metre). scale_v sets V separately
for non-square textures: a 2048x512 strip covering 1.2 m x 0.3 m takes scale=1.2,
scale_v=0.3, so texels stay square on the surface. Apply object scale first
if the mesh is scaled, or account for it: the projection never reads matrix_world.

Modes:
- BOX: each face is projected onto the plane of its dominant normal axis (X, Y or Z),
  signed so the image is not mirrored on opposite sides. Good for blocky parts.
- PLANE: project onto the plane perpendicular to axis; u_axis sets the U direction.
- CYLINDER: around axis through origin. U is the arc length (angle x radius), V the
  height along the axis. radius fixes the arc-length radius (otherwise each face uses
  its own mean radius). wrap_tiles=true rounds U so a full turn holds a whole number of
  tiles, making the wrap-around seam invisible on tiling textures. u_axis sets angle 0.
- POLAR: for faces across the axis (discs, rims, sidewalls). U is the arc length around
  the axis and V the radial distance, so streaky textures run in circles (brushed or
  turned metal). Combine with wrap_tiles for seamless rings.

Each face's corners are unwrapped together, so faces never span the angle seam
backwards. Choose faces with any of: materials (slot material names), normal_direction
plus max_angle_deg (normal_abs=true also accepts the opposite direction), and
invert_filter. Typical round part: CYLINDER on faces whose normal is within ~45 degrees
of perpendicular to the axis (invert a filter along the axis), then POLAR on the rest.

offset, swap_uv, flip_u and flip_v orient the result (for direction-sensitive textures
such as tread or wood grain). texture_px adds the achieved px per metre to the result.

uv_density reports, per material slot and in world metres (object scale included), the
mean texel density for a given texture size, the 5th/95th percentile per face, faces
with zero UV area, and UV bounds. Use it to check a density target and to find faces
that were missed or collapsed. It does not detect overlaps; tiling metric UVs overlap by
design.
