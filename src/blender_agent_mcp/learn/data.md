# Generic Blender data access

data_list with no kind discovers the datablock stores available in this Blender.
Then list a store and inspect a discovered datablock by kind and name. The schema
shows runtime RNA fields and values, including nested structs and datablock references.

Enum choice lists may omit dynamically registered values. Input types are prevalidated;
Blender's setter validates enum membership. A failed assignment restores fields already
changed by that call and reports any rollback failures. Do not treat an RNA enum listing
as exhaustive when installed capabilities register additional choices.

data_items lists an explicitly selected RNA collection. A target path uses Blender's
RNA path syntax, including quoted names or numeric indices for nodes, sockets, and
other members. data_inspect and data_update can target that explicit path. Paths are
resolved by Blender's RNA API; they are never evaluated as Python expressions.

data_update writes validated RNA properties. Within settings, dotted field paths may
traverse nested settings structs but cannot silently cross into another datablock.
Use an explicit target path or datablock to cross such a reference. A collection's
members can be inspected, but creating/removing elements still requires a dedicated
domain operation or operator.

This covers many settings beyond dedicated tools: scene render configuration, object
visibility, material settings, camera parameters, light settings, etc. Do not request
every datablock's full schema at once. Inspect the smallest relevant scope.

custom_properties_set sets or deletes user custom properties (ID properties) on any
datablock by kind and name: booleans, numbers, strings, or nonempty lists of numbers or
of strings; null deletes the key. Keys starting with an underscore are reserved. Many
exporters write these as metadata (glTF extras with Include > Custom Properties).
Changes are restored if one fails.
