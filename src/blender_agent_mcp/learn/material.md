# Materials, images and node graphs

Materials, worlds and node groups are node graphs. Build and edit them as data with
node_tree_build; read them back with node_tree_inspect. Nothing here evaluates Python.

image_load loads an image file (absolute path) as a datablock, or reuses an existing
datablock for the same file when its colour space matches. Pick the colour space
explicitly: colour/albedo maps are usually sRGB; normal, roughness, metal, AO, height
and mask maps are data (Non-Color). The valid names come from the running Blender and
are listed in the error if a name is wrong. Paths are stored relative to the open .blend
when possible (relative=true) so a library written elsewhere can remap them.

node_tree_build targets MATERIAL, WORLD or NODE_GROUP by name. create=true makes the
datablock when missing (NODE_GROUP also needs tree_type, e.g. ShaderNodeTree).
clear=true removes every node first; without it, nodes are matched by name and updated
in place (a node with the same name must have the same type), so a later call can just
change one value. Each node is:

- name (unique in the tree), type (bl_idname, e.g. ShaderNodeTexImage,
  ShaderNodeBsdfPrincipled, ShaderNodeGroup, ShaderNodeMapping, NodeGroupInput),
  optional label, location [x, y] and parent (a frame node's name).
- settings: the node's RNA fields (interpolation, extension, data_type, blend_type,
  operation, image, node_tree...). Datablock fields take {id_type, name}, e.g.
  {"image": {"id_type": "Image", "name": "rubber_albedo"}} or
  {"node_tree": {"id_type": "ShaderNodeTree", "name": "lib_rubber"}}. Settings apply
  before socket values, so a data_type that enables sockets comes first.
- inputs / outputs: socket values keyed by identifier, name or index. A name matches
  the first enabled socket with that name (nodes such as Mix have several "A" sockets;
  use identifiers like A_Color when in doubt). Colours accept [r, g, b] or [r, g, b, a].

links are {from_node, from_socket, to_node, to_socket}; a link into a single input
replaces the old one. unlink lists {to_node, to_socket} inputs to disconnect first.
interface (NODE_GROUP only) replaces the group's sockets: {name, in_out INPUT|OUTPUT,
socket_type NodeSocketColor|NodeSocketFloat|NodeSocketVector|NodeSocketShader...,
default, min, max, description, subtype}. Use NodeGroupInput / NodeGroupOutput nodes
inside the group to reach them.

Validation happens before changes where possible (node types, names, field shapes). A
graph created by the failing call is removed; edits to an existing graph may be partial
and the error says so. The result lists invalid_links (type mismatches Blender kept as
red links); inspect them.

A shared look is best kept as one node group with exposed inputs (tint, scale,
strength) and many small materials that each hold a group node with their own values.

object_materials_set replaces a mesh object's slots with named materials (DATA = on the
mesh, shared by its linked duplicates; OBJECT = on the object). assign_all puts every
face in one slot (useful before joining parts). Face indices beyond the new slot count
are clamped to the last slot.

Previews: view_capture (learn://project) shows material colours only. view_render
(learn://project) renders lit materials with textures in EEVEE or Cycles.
