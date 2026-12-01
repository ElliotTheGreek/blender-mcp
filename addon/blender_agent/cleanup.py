"""Explicit dependency discovery and removal; no inferred project roles."""

import bpy

from .errors import require


def dependencies(objects):
    roots = [bpy.data.objects.get(n) for n in objects]
    require(roots and all(roots), "OBJECT_NOT_FOUND", "All requested objects must exist.")
    reverse = {}
    for dependency, users in bpy.data.user_map().items():
        for user in users:
            reverse.setdefault(user, set()).add(dependency)
    seen, stack = set(), list(roots)
    while stack:
        owner = stack.pop()
        if owner not in seen:
            seen.add(owner)
            stack.extend(reverse.get(owner, set()) - seen)
    return {
        "objects": sorted(v.name for v in seen if isinstance(v, bpy.types.Object)),
        "collections": sorted(v.name for v in seen if isinstance(v, bpy.types.Collection)),
        "note": "Transitive datablock references, including modifier operands, parents and instances; ordinary collection membership is not an object dependency.",
    }


def remove(objects=None, collections=None, dry_run=True):
    objects, collections = objects or [], collections or []
    require(objects or collections, "EMPTY_REMOVAL", "Supply explicit objects or collections.")
    objs = {bpy.data.objects.get(n) for n in objects}
    groups = {bpy.data.collections.get(n) for n in collections}
    require(
        None not in objs and None not in groups,
        "NOT_FOUND",
        "A requested object or collection does not exist.",
    )
    require(all(v.library is None for v in objs | groups), "LINKED_DATA", "Cannot remove linked datablocks.")
    for group in groups:
        require(
            set(group.objects) <= objs and set(group.children) <= groups,
            "COLLECTION_NOT_EMPTY",
            "Collection removal requires explicit removal of every directly linked object and child collection.",
            collection=group.name,
        )
    users = bpy.data.user_map(subset=objs | groups)
    blockers = []
    for item, owners in users.items():
        for owner in owners - objs - groups:
            # Ordinary memberships are unlinked, while semantic references are protected.
            if isinstance(owner, bpy.types.Collection):
                continue
            if isinstance(owner, bpy.types.Scene) and owner.camera != item:
                continue
            blockers.append({"target": item.name, "user": owner.name, "user_type": owner.bl_rna.identifier})
    require(
        not blockers,
        "DEPENDENCY_IN_USE",
        "Retained datablocks reference requested removals.",
        blockers=blockers,
    )
    result = {
        "objects": sorted(v.name for v in objs),
        "collections": sorted(v.name for v in groups),
        "dry_run": dry_run,
    }
    if not dry_run:
        for obj in objs:
            bpy.data.objects.remove(obj, do_unlink=True)
        for group in groups:
            bpy.data.collections.remove(group)
    return result
