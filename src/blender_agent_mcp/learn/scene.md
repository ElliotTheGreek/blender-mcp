# Scene inspection and organization

scene_hierarchy returns file-wide scene, collection and object records, including
unlinked data. Collection membership and object parenting are different relations.
An object or collection may have multiple parents/memberships. Never infer a
component's physical role from its name alone. Ask or propose a role mapping when uncertain.

Follow next_offset until null. If snapshot changes between pages, restart inspection
or narrow the work after the ongoing edits finish. A page size is not a scene limit.
Large individual collection records can still contain many names.

scene_dependencies discovers transitive datablock references from explicit root objects.
Use it to preserve operands, parents and instanced collections during cleanup. Checkpoint
first. scene_remove accepts explicit object/collection lists and defaults to a dry run.
It blocks retained semantic references, including modifier operands and scene cameras.
Collection children and directly linked objects must also be explicitly scheduled for
removal. It unlinks memberships and does not purge unrelated orphan datablocks. Review
the dry-run result, then use dry_run=false within the user's authorized cleanup scope.

Inspect before editing. object_transform takes local transforms; Euler angles are
radians. object_translate takes a world-space millimeter offset. object_resize uses
dimensions along local axes, scaled about the origin; remeasure evaluated world bounds
afterward. Neither operation automatically compensates for constraints, drivers or
parametric features. Inspect those via data/operator tools when needed.

collection_assign links by default. Set exclusive=true only when removing all other
memberships is intended. collection_reparent preserves other parents unless an
explicit previous_parent is supplied. Never collapse an unfamiliar hierarchy blindly.

object_create discovers mesh primitive operators at runtime (primitive identifier
without primitive_ and _add). Use operator discovery for other object types.

armature_bones reports bone heads and tails in world coordinates (Blender units,
after the armature object's transform), rest pose by default or the current pose with
pose=true. Use it to measure rigs: reference-bone distances for scale, socket and
limb placement, or checking that imported skeletons stand upright. names filters and
reports missing names explicitly; follow next_offset for large skeletons.

object_create_empty makes an empty (a grouping, pivot or LOD node) in a collection and
optionally under a parent, without touching selection or the active collection.
object_parent parents explicit objects to another object, or clears their parent when
parent is omitted. keep_transform=true (default) keeps world placement; the parent
inverse is reset to identity, so local transforms read plainly and export cleanly.
Cycles are rejected.
