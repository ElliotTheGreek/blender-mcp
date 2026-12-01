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
It does not copy workspace code into the installed add-on. Save a checkpoint before
updating code; a module import error can leave mixed module definitions. A subsequent
successful reload restores a consistent runtime. Refresh the external MCP process
separately so its catalog and learn resources match the installed add-on.

view_capture accepts color_mode=OBJECT to show per-object colors, or MATERIAL for
material colors. Both modes are solid shape previews.
