# Project connection, previews, imports and checkpoints

Connect the Blender Agent add-on in the 3D View sidebar's Agent tab. status reports
the running Blender and scene units. A separate MCP process talks to this local bridge.

view_capture renders the selected objects (or visible geometry) from named directions:
front, back, left, right, top, bottom, perspective, or explicit [x,y,z] view directions.
The perspective label is a three-quarter direction; choose projection=PERSP for a
perspective lens, or ORTHO for orthographic measurement views. The tool
returns image content, not just a filename. These are solid Workbench shape previews,
not final materials/lighting. Temporary scene, camera and evaluated geometry copies
are cleaned up. Explicit targets can be previewed even when hidden from final rendering.
For final renders use discovered render operators and inspect their output separately.

Save a new .blend copy with project_save_copy before consequential changes. It refuses
overwriting an existing path and does not change the active project filename.
asset_import accepts local glb/gltf/obj/fbx files and returns actual object names.
Importer availability depends on the installed/enabled Blender import extensions.
An import failure can leave partial data: inspect before retrying.

The connection file lives at ~/.blender-agent/connection.json unless
BLENDER_AGENT_CONFIG overrides it. It contains a local bearer token. Do not print it
or commit it. The bridge binds only to loopback. Disconnect stops the bridge.

After installing tested domain code, project_reload_tools reloads the installed
add-on modules and swaps the runtime without disconnecting or erasing job history.
Bridge (transport and job ledger) changes need Disconnect then Connect in Blender.
It does not copy workspace code into the installed add-on. Save a checkpoint before
updating code; a module import error can leave mixed module definitions. A subsequent
successful reload restores a consistent runtime. Refresh the external MCP process
separately so its catalog and learn resources match the installed add-on.

view_capture accepts color_mode=OBJECT to show per-object colors, or MATERIAL for
material colors. Both modes are solid shape previews.

## Importing many files

asset_import_many imports a bounded chunk of glb/gltf/obj/fbx files per call. Supply
either paths (absolute files) or directory plus optional pattern (a glob relative to
directory, default all supported files) and recursive. Directory listings are sorted
by relative path; files the pattern matches in other formats are counted in
unsupported_skipped. offset/limit select the chunk (limit 1-200, default 50); keep
chunks small enough that Blender stays responsive, and loop until next_offset is null.
Pass the returned listing_token on later chunks: if the folder changed, the call is
rejected with LISTING_CHANGED instead of silently shifting offsets. A long chunk may
come back as a pending job; poll it with blender_job and never resubmit it.

collection is the target (created under parent, default the scene collection, when
missing; parent is ignored for an existing collection). Imported objects are moved
into it exclusively and empty collections the importer created are removed.
subcollection_by_folder (directory mode only) adds one child collection per source
folder, named by its path relative to directory (for example "props" or
"props/small"); files directly in directory stay in collection itself. Folder
collections are tagged with the agent_source_folder custom property so later chunks
reuse them even if Blender had to rename one.

layout places each successfully imported file as a unit: its root (parentless)
objects' locations shift by one delta, so parented children follow; no transform is
applied. The file's world bounding box covers its geometry objects (origins only if it
has none). Cells are indexed by the file's position in the whole listing, so chunks
continue one grid and failed files leave their cell empty. Index i goes to column
i % columns and row i // columns; columns run along axis (X default, or Y) and rows
along the other horizontal axis, both in the positive direction, spacing apart
(centre to centre, Blender units). The bounding box centre is placed on the cell
centre in XY; ground=true (default) puts its bottom on origin z, ground=false leaves Z
alone. columns defaults to ceil(sqrt(total)). If spacing is omitted it is 1.1 x the
largest XY footprint among files in this call, so later chunks would get a different
pitch: for multi-chunk imports pass spacing explicitly (or reuse layout.spacing from the
first chunk). layout.oversized lists files wider than spacing, which may overlap
neighbours. Importers scale by the scene's unit scale_length; check status units.

dedupe_images (default true) runs after each file: a newly imported image whose packed
bytes (or, for file-backed images, file bytes) equal an existing image's, with the same
colorspace and alpha mode, has its users remapped to the existing image and is
removed. Sizes are compared before hashing, so this stays cheap. Generated or
non-file images are never merged. image_dedupe runs the same merge over every image
in the file on demand (dry_run=true reports without changing anything); it keeps the
first image by name in each identical group.

Failures do not stop a chunk. A file whose importer raises or cancels is listed under
failures with the importer's message; objects it partially created are removed and
named in partial_objects_removed, though orphan data blocks may remain until save.
Requests are validated (paths absolute and supported, page files exist, layout,
collections) before anything changes. Each imported file reports its path (relative to
directory in directory mode), actual root object names after any importer renaming,
object count, mesh triangles (mesh data, before modifiers) and, with layout, its cell
and dimensions.

## Lit renders

view_render renders lit material views (EEVEE by default, or Cycles/Workbench) of
evaluated copies of chosen objects in a temporary scene; the user's scenes, cameras and
render settings are untouched and the copies are removed afterwards. include_children
adds each object's descendants. arrange lays several groups (each a list of object
names) in a row along X with gap metres between them, aligned by centre or bottom,
for side-by-side comparisons; the originals do not move. fill is the fraction of the
frame height (or width, whichever is tighter) the targets span: about 0.85 for a close
look, 0.06-0.25 to judge a small on-screen size. fov_deg is the vertical field of view
(perspective) and aspect sets width/height. lighting=STUDIO adds a key, fill and rim sun
placed relative to each view plus a uniform world colour (world_color, world_strength);
WORLD uses only the world colour. view_transform takes a colour-management transform
name from the running Blender (Standard keeps tints literal; AgX compresses highlights).
output_dir keeps copies of the PNGs under prefix_<view>.png. Renders run on Blender's
main thread and can take seconds each; keep samples modest (16-64 for EEVEE).

## Writing a library file

library_write writes chosen datablocks (by data_list kind and name: materials,
node_groups, objects, collections, images...) to another .blend, together with every
datablock they reference, and nothing else from the open file. relative_paths=true
remaps image and library paths relative to the new file; fake_user=true keeps unused
datablocks alive when the library is opened. It refuses the open project's path and,
unless overwrite=true, an existing file.
