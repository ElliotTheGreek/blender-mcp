# Installed operators

operator_search discovers bpy.ops identifiers from the running Blender, including
enabled add-ons. operator_describe returns that operator's properties, enum choices,
required fields and current poll result. Discover first; do not guess a schema.

operator_run executes a named operator with structured JSON properties. It does not
generate Python. Optional objects selects explicit targets; the first is active.
Optional mode establishes the requested editing mode. Optional area_type requires an
already-open matching editor and supplies its window/area/region context.

Selection and mode are restored for explicit-context calls where possible. Operations
can delete data or change the project, so inspect state afterward. Do not assume a
failed operator left the scene unchanged. A running/modal result is not reported as success.

Interactive tools that depend on continuous UI events may not support EXEC_DEFAULT.
Use desktop control for those workflows. File-open, shutdown, add-on disable and
similar lifecycle operations can end the bridge session; they are not ordinary edits.
Use the dedicated tool when one exists; it provides more targeted validation.
