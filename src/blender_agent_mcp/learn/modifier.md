# Modifiers and procedural inputs

List the stack, discover modifier_types if adding one, and inspect the particular
modifier's live schema. Property names, enums, ranges and read-only status come from
the installed Blender. Do not carry assumptions between Blender versions.

modifier_update accepts field->value pairs. Nested non-datablock settings use dotted
paths; inspect that path first. Datablock references are {"id_type":"Object",
"name":"<discovered name>"} (or the type required by that field). Assigning a reference
does not edit its target. Edit a referenced datablock explicitly through data tools.

Geometry Nodes inputs are separate from RNA fields: use modifier_node_inputs and
modifier_node_inputs_update with the discovered socket identifiers. Socket names and
identifiers are different. Collections of nested RNA entries need domain operations
or operator access; generic field assignment cannot create their contents.

Multiple fields are validated before assignment; a setter failure attempts to restore
earlier fields. Read errors carefully if restore_failures is nonempty. Adding a modifier
with invalid settings removes the newly created modifier.

Reordering changes evaluation order. Applying is destructive to the base mesh and
requires single-user data in Object Mode. Prefer keeping enclosure punches and
parametric dimensions editable. After a geometric change, inspect multiple views and
repeat any affected measurement or clearance checks.
