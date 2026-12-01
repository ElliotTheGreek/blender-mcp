# Animation and presentation scenes

Inspect source objects and save a checkpoint. animation_scene_snapshot creates a new
scene of independent evaluated mesh copies at the current frame, with world transforms
and object colors preserved. It leaves source geometry, modifiers, parents and animation
alone. Snapshot materials are shared. Instances and procedural motion are not preserved;
inspect the snapshot. Names and selections are supplied by the caller.

After editing source geometry, use animation_snapshot_refresh to update explicitly
mapped copies in an existing presentation scene/collection. First evaluate the
presentation at its assembled reference frame, then activate the source scene.
Supply that reference_frame: a mismatch is rejected. Existing targets must have
matching snapshot provenance, be local unparented meshes, belong only to that
presentation scene, and have no modifiers, constraints or shape keys. New names
create additional copies. Geometry is rebased into each target's current reference
transform, including scale and rotation; existing animation, transforms and colors
are preserved. All mappings are checked and meshes prepared before replacement;
failure restores replaced mesh links. This does not infer assembly trajectories.

animation_keyframes_set accepts tracks for a named datablock, with explicit RNA paths,
frame/value pairs and interpolation. Discover fields with data_inspect. Only writable,
animatable numeric and boolean fields are supported. Paths use field or dotted nested
field syntax; custom properties and collection-index paths are not yet supported.
Values use native RNA units: object locations are LOCAL Blender coordinates, angles are
radians. Convert physical offsets using the confirmed scene convention. Snapshot copies
have no parent, so their location coordinates are world coordinates.

Each call replaces the supplied property tracks on a private action copy and retains
other tracks. It supports legacy and layered/slotted actions. Shared source actions are
never edited. Existing NLA tracks and conflicting drivers are rejected. All inputs are
validated first. On insertion failure the old action and field values are restored.
The original action datablock is retained; inspect ownership before removing old actions.
BEZIER keys use AUTO_CLAMPED handles. Use animation_inspect to verify actual keys.

animation_timeline configures frame range/fps, upserts named markers, evaluates a frame
and optionally activates a named scene. Frame changes evaluate existing animations.
animation_camera_create creates an aimed orthographic camera from explicit physical
positions, scale and clipping distances. Its data and transforms can be animated using
the same keyframe operation. Use data tools for discovered renderer and shading settings.

animation_render_frames writes 1-24 explicit frames using that scene's camera and render
settings. It refuses existing files, returns completed frames on error, and restores the
scene frame/output settings. Split long renders into bounded requests; poll job IDs after
timeouts without repeating a render. Frame PNGs can be encoded with a media CLI. A saved
scene also supports Blender's native background animation-render command.

An assembly animation is an illustration, not a swept-volume collision check or proof
of insertion, tool access, screw engagement, cable routing, clip flex or physical fit.
Say which parts or operations are omitted. Do not move live Boolean targets without
their dependencies; use evaluated copies for a presentation when appropriate.
