"""Model import: single files, bounded chunks of many files, and image deduplication.

Every name, folder, pattern and layout is caller data. Nothing here knows about a
particular library or project.
"""

import hashlib
import math
import time
from pathlib import Path

import bpy
from mathutils import Vector

from .errors import AgentError, require

FORMATS = {".glb", ".gltf", ".obj", ".fbx"}
FOLDER_KEY = "agent_source_folder"
GEOMETRY_TYPES = {
    "MESH",
    "CURVE",
    "CURVES",
    "SURFACE",
    "META",
    "FONT",
    "POINTCLOUD",
    "VOLUME",
    "GREASEPENCIL",
}
_hash_cache = {}


def run_importer(target):
    """Run the importer for one validated file. Raises on importer failure."""
    suffix = target.suffix.lower()
    if suffix in {".glb", ".gltf"}:
        return bpy.ops.import_scene.gltf(filepath=str(target))
    if suffix == ".fbx":
        return bpy.ops.import_scene.fbx(filepath=str(target))
    return bpy.ops.wm.obj_import(filepath=str(target))


def require_object_mode():
    require(bpy.context.mode == "OBJECT", "WRONG_MODE", "Import currently requires Object Mode.")


# ---------------------------------------------------------------- image dedupe


def _image_key(image):
    """Content key for a packed or file-backed image, or None when it has no stable bytes."""
    if image.source != "FILE" or image.library is not None:
        return None
    packed = image.packed_file
    if packed is not None:
        size = packed.size
        cached = _hash_cache.get(image.session_uid)
        if cached and cached[0] == ("packed", size):
            digest = cached[1]
        else:
            digest = hashlib.sha256(bytes(packed.data)).hexdigest()
            _hash_cache[image.session_uid] = (("packed", size), digest)
        return ("packed", size, digest, image.colorspace_settings.name, image.alpha_mode)
    path = Path(bpy.path.abspath(image.filepath_from_user())) if image.filepath else None
    if path is None or not path.is_file():
        return None
    stat = path.stat()
    marker = ("file", stat.st_size, stat.st_mtime_ns, str(path))
    cached = _hash_cache.get(image.session_uid)
    if cached and cached[0] == marker:
        digest = cached[1]
    else:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        _hash_cache[image.session_uid] = (marker, digest)
    return ("file", stat.st_size, digest, image.colorspace_settings.name, image.alpha_mode)


def _size_of(image):
    if image.source != "FILE" or image.library is not None:
        return None
    if image.packed_file is not None:
        return ("packed", image.packed_file.size)
    if image.filepath:
        path = Path(bpy.path.abspath(image.filepath_from_user()))
        if path.is_file():
            return ("file", path.stat().st_size)
    return None


class ImageIndex:
    """Lazily hashed index of surviving images, bucketed by byte size."""

    def __init__(self, images):
        self.by_size = {}
        self.keys = {}
        for image in images:
            self.add(image)

    def add(self, image):
        size = _size_of(image)
        if size is not None:
            self.by_size.setdefault(size, []).append(image)

    def key(self, image):
        uid = image.session_uid
        if uid not in self.keys:
            self.keys[uid] = _image_key(image)
        return self.keys[uid]

    def match(self, image):
        size = _size_of(image)
        if size is None:
            return None
        candidates = [c for c in self.by_size.get(size, ()) if c != image]
        if not candidates:
            return None
        key = self.key(image)
        if key is None:
            return None
        for candidate in candidates:
            if self.key(candidate) == key:
                return candidate
        return None


def merge_images(candidates, index, dry_run=False):
    """Merge each candidate into an identical indexed image. Returns [{removed, kept}]."""
    merged = []
    for image in sorted(candidates, key=lambda i: i.name):
        keeper = index.match(image)
        if keeper is None:
            index.add(image)
            continue
        merged.append({"removed": image.name, "kept": keeper.name})
        if not dry_run:
            image.user_remap(keeper)
            _hash_cache.pop(image.session_uid, None)
            index.keys.pop(image.session_uid, None)
            bpy.data.images.remove(image)
    return merged


def image_dedupe(dry_run=False, limit=200):
    require(type(dry_run) is bool, "INVALID_ARGUMENT", "dry_run must be a boolean.")
    require(type(limit) is int and 0 <= limit <= 1000, "INVALID_ARGUMENT", "limit must be 0..1000.")
    images = sorted(bpy.data.images, key=lambda i: i.name)
    before = len(images)
    index = ImageIndex([])
    merged = merge_images(images, index, dry_run)
    return {
        "dry_run": dry_run,
        "images_before": before,
        "merged_count": len(merged),
        "merged": merged[:limit],
        "truncated": len(merged) > limit,
        "images_after": before - (0 if dry_run else len(merged)),
        "compared": "packed or file bytes plus colorspace and alpha mode; generated images are skipped",
    }


# ---------------------------------------------------------------- bulk import


def _listing(paths, directory, pattern, recursive):
    if paths is not None:
        require(directory is None, "INVALID_ARGUMENT", "Supply paths or directory, not both.")
        require(pattern is None and not recursive, "INVALID_ARGUMENT", "pattern/recursive need directory.")
        require(
            isinstance(paths, list) and paths and all(isinstance(p, str) and p for p in paths),
            "INVALID_ARGUMENT",
            "paths must be a non-empty list of file paths.",
        )
        files = [Path(p).expanduser() for p in paths]
        relative = [str(p) for p in files]
        bad = [p for p in paths if not Path(p).expanduser().is_absolute()]
        require(not bad, "INVALID_PATH", "Paths must be absolute.", paths=bad[:20])
        bad = [p for p, f in zip(paths, files) if f.suffix.lower() not in FORMATS]
        require(not bad, "UNSUPPORTED_FORMAT", "Supported: glb, gltf, obj, fbx.", paths=bad[:20])
        duplicates = len(set(relative)) != len(relative)
        require(not duplicates, "INVALID_ARGUMENT", "paths contains duplicates.")
        return None, files, relative, 0
    require(directory is not None, "INVALID_ARGUMENT", "Supply paths or directory.")
    require(isinstance(directory, str) and directory, "INVALID_PATH", "directory must be a path.")
    root = Path(directory).expanduser()
    require(
        root.is_absolute() and root.is_dir(), "DIRECTORY_NOT_FOUND", "Supply an existing absolute directory."
    )
    require(type(recursive) is bool, "INVALID_ARGUMENT", "recursive must be a boolean.")
    glob = pattern if pattern is not None else "*"
    require(isinstance(glob, str) and glob.strip(), "INVALID_ARGUMENT", "pattern must be a glob string.")
    require(
        ".." not in Path(glob).parts and not Path(glob).is_absolute(),
        "INVALID_ARGUMENT",
        "pattern must be relative to directory.",
    )
    try:
        found = root.rglob(glob) if recursive else root.glob(glob)
        matched = [p for p in found if p.is_file()]
    except (OSError, ValueError) as exc:
        raise AgentError("INVALID_ARGUMENT", "Could not list directory: " + str(exc)) from exc
    supported = [p for p in matched if p.suffix.lower() in FORMATS]
    supported.sort(key=lambda p: (p.relative_to(root).as_posix().casefold(), p.relative_to(root).as_posix()))
    relative = [p.relative_to(root).as_posix() for p in supported]
    return root, supported, relative, len(matched) - len(supported)


def _layout(layout, total):
    if layout is None:
        return None
    require(isinstance(layout, dict), "INVALID_LAYOUT", "layout must be an object.")
    unknown = set(layout) - {"origin", "spacing", "columns", "axis", "ground"}
    require(not unknown, "INVALID_LAYOUT", "Unknown layout fields.", fields=sorted(unknown))
    origin = layout.get("origin", [0, 0, 0])
    require(
        isinstance(origin, list)
        and len(origin) == 3
        and all(type(v) in (int, float) and math.isfinite(v) for v in origin),
        "INVALID_LAYOUT",
        "origin must be three finite numbers.",
    )
    spacing = layout.get("spacing")
    require(
        spacing is None or (type(spacing) in (int, float) and math.isfinite(spacing) and spacing > 0),
        "INVALID_LAYOUT",
        "spacing must be a positive number.",
    )
    columns = layout.get("columns")
    require(
        columns is None or (type(columns) is int and columns >= 1), "INVALID_LAYOUT", "columns must be >= 1."
    )
    axis = layout.get("axis", "X")
    require(axis in ("X", "Y"), "INVALID_LAYOUT", "axis must be X or Y.")
    ground = layout.get("ground", True)
    require(type(ground) is bool, "INVALID_LAYOUT", "ground must be a boolean.")
    return {
        "origin": [float(v) for v in origin],
        "spacing": None if spacing is None else float(spacing),
        "columns": columns or max(1, math.ceil(math.sqrt(max(total, 1)))),
        "axis": axis,
        "ground": ground,
    }


def _in_scene(collection):
    scene_root = bpy.context.scene.collection
    return collection == scene_root or collection in scene_root.children_recursive


def _resolve_collection(collection, parent):
    """Validate the target collection; return (existing collection or None, parent collection)."""
    if collection is None:
        require(parent is None, "INVALID_ARGUMENT", "parent requires collection.")
        return None, None
    require(isinstance(collection, str) and collection, "INVALID_ARGUMENT", "collection must be a name.")
    existing = bpy.data.collections.get(collection)
    if existing is not None:
        require(existing.library is None, "LINKED_DATA", "Target collection is linked and not editable.")
        require(
            _in_scene(existing), "COLLECTION_NOT_IN_SCENE", "Target collection is not in the active scene."
        )
        return existing, None
    if parent is None:
        return None, bpy.context.scene.collection
    target = bpy.data.collections.get(parent)
    require(target is not None, "COLLECTION_NOT_FOUND", f"Parent collection not found: {parent}")
    require(target.library is None, "LINKED_DATA", "Parent collection is linked and not editable.")
    require(_in_scene(target), "COLLECTION_NOT_IN_SCENE", "Parent collection is not in the active scene.")
    return None, target


def _folder_collection(target, folder):
    for child in target.children:
        if child.get(FOLDER_KEY) == folder:
            return child
    for child in target.children:
        if child.name == folder and FOLDER_KEY not in child:
            child[FOLDER_KEY] = folder
            return child
    created = bpy.data.collections.new(folder)
    created[FOLDER_KEY] = folder
    target.children.link(created)
    return created


def _bounds(objects):
    """World bounds of geometry objects; object origins only when a file has no geometry."""
    depsgraph = bpy.context.evaluated_depsgraph_get()
    points = []
    geometry = [o for o in objects if o.type in GEOMETRY_TYPES]
    for obj in geometry:
        evaluated = obj.evaluated_get(depsgraph)
        points.extend(evaluated.matrix_world @ Vector(corner) for corner in evaluated.bound_box)
    if not geometry:
        points = [obj.evaluated_get(depsgraph).matrix_world.translation.copy() for obj in objects]
    if not points:
        return None
    low = [min(p[i] for p in points) for i in range(3)]
    high = [max(p[i] for p in points) for i in range(3)]
    return low, high


def _triangles(objects):
    import numpy

    total = 0
    for obj in objects:
        if obj.type != "MESH" or obj.data is None:
            continue
        polygons = obj.data.polygons
        counts = numpy.empty(len(polygons), dtype=numpy.int64)
        polygons.foreach_get("loop_total", counts)
        total += int(counts.sum()) - 2 * len(polygons)
    return total


def _remove_objects(objects):
    removed = []
    for obj in objects:
        try:
            name = obj.name
            bpy.data.objects.remove(obj, do_unlink=True)
            removed.append(name)
        except Exception:  # noqa: BLE001,S112 -- removal failure is reported by omission
            continue
    return removed


def import_many(
    paths=None,
    directory=None,
    pattern=None,
    recursive=False,
    offset=0,
    limit=50,
    collection=None,
    parent=None,
    subcollection_by_folder=False,
    layout=None,
    dedupe_images=True,
    listing_token=None,
):
    started = time.monotonic()
    require_object_mode()
    require(type(offset) is int and offset >= 0, "INVALID_PAGE", "offset must be >= 0.")
    require(type(limit) is int and 1 <= limit <= 200, "INVALID_PAGE", "limit must be 1..200.")
    require(type(dedupe_images) is bool, "INVALID_ARGUMENT", "dedupe_images must be a boolean.")
    require(
        type(subcollection_by_folder) is bool, "INVALID_ARGUMENT", "subcollection_by_folder must be boolean."
    )
    root, files, relative, unsupported = _listing(paths, directory, pattern, recursive)
    if subcollection_by_folder:
        require(root is not None, "INVALID_ARGUMENT", "subcollection_by_folder needs directory, not paths.")
        require(collection is not None, "INVALID_ARGUMENT", "subcollection_by_folder needs collection.")
    token = hashlib.sha1("\n".join(relative).encode()).hexdigest()[:16]
    require(
        listing_token is None or listing_token == token,
        "LISTING_CHANGED",
        "The file listing changed since listing_token was issued; offsets no longer line up.",
        listing_token=token,
        total=len(files),
    )
    total = len(files)
    plan = _layout(layout, total)
    existing, parent_collection = _resolve_collection(collection, parent)
    page = list(range(offset, min(total, offset + limit)))
    missing = [relative[i] for i in page if not files[i].is_file()]
    require(not missing, "FILE_NOT_FOUND", "Some files in this page do not exist.", paths=missing[:20])

    # Validation complete; mutations start here.
    target = existing
    created_collection = False
    if collection is not None and target is None:
        target = bpy.data.collections.new(collection)
        parent_collection.children.link(target)
        created_collection = True
    index = ImageIndex(bpy.data.images) if dedupe_images else None
    results, failures, placed = [], [], []
    merged_total = 0
    for position in page:
        path, label = files[position], relative[position]
        before_objects = set(bpy.data.objects)
        before_collections = set(bpy.data.collections)
        before_images = set(bpy.data.images)
        try:
            outcome = run_importer(path)
            error = None if "FINISHED" in outcome else "Importer returned " + ",".join(sorted(outcome))
        except Exception as exc:  # noqa: BLE001 -- importer failures are reported per file
            error = str(exc).strip() or type(exc).__name__
        added = [o for o in bpy.data.objects if o not in before_objects]
        if error is not None:
            removed = _remove_objects(added)
            for fresh in set(bpy.data.collections) - before_collections:
                if not fresh.objects and not fresh.children:
                    bpy.data.collections.remove(fresh)
            failures.append({"path": label, "message": error[:500], "partial_objects_removed": removed})
            continue
        added_set = set(added)
        try:
            destination = target
            if target is not None:
                if subcollection_by_folder:
                    folder = Path(label).parent.as_posix()
                    destination = target if folder in ("", ".") else _folder_collection(target, folder)
                for obj in added:
                    if obj.name not in destination.objects:
                        destination.objects.link(obj)
                    for old in list(obj.users_collection):
                        if old != destination:
                            old.objects.unlink(obj)
                for fresh in set(bpy.data.collections) - before_collections:
                    if (
                        fresh != destination
                        and FOLDER_KEY not in fresh
                        and not fresh.objects
                        and not fresh.children
                    ):
                        bpy.data.collections.remove(fresh)
            merged = []
            if index is not None:
                merged = merge_images([i for i in bpy.data.images if i not in before_images], index)
            roots = sorted(
                (o for o in added if o.parent is None or o.parent not in added_set), key=lambda o: o.name
            )
            record = {
                "path": label,
                "roots": [o.name for o in roots],
                "objects": len(added),
                "triangles": _triangles(added),
            }
            if destination is not None:
                record["collection"] = destination.name
            if merged:
                record["images_merged"] = len(merged)
        except Exception as exc:  # noqa: BLE001 -- report the file and keep going
            failures.append(
                {
                    "path": label,
                    "message": "Imported, but post-processing failed: " + (str(exc) or type(exc).__name__),
                    "objects_left": sorted(o.name for o in bpy.data.objects if o in added_set)[:50],
                }
            )
            continue
        merged_total += len(merged)
        results.append(record)
        placed.append((position, record, roots, added))

    layout_report = None
    if plan is not None:
        bpy.context.view_layer.update()
        boxes = [(position, record, roots, _bounds(added)) for position, record, roots, added in placed]
        footprints = [max(b[1][0] - b[0][0], b[1][1] - b[0][1]) for *_, b in boxes if b]
        spacing = plan["spacing"]
        if spacing is None:
            spacing = max(footprints, default=0.0) * 1.1 or 1.0
        oversized = []
        for position, record, roots, box in boxes:
            if box is None:
                continue
            low, high = box
            column, row = position % plan["columns"], position // plan["columns"]
            primary, secondary = column * spacing, row * spacing
            cell = [primary, secondary] if plan["axis"] == "X" else [secondary, primary]
            centre = [plan["origin"][0] + cell[0], plan["origin"][1] + cell[1]]
            delta = [centre[0] - (low[0] + high[0]) / 2, centre[1] - (low[1] + high[1]) / 2, 0.0]
            if plan["ground"]:
                delta[2] = plan["origin"][2] - low[2]
            for obj in roots:
                obj.location = [obj.location[i] + delta[i] for i in range(3)]
            record["cell"] = [column, row]
            record["dimensions"] = [round(high[i] - low[i], 6) for i in range(3)]
            if max(high[0] - low[0], high[1] - low[1]) > spacing:
                oversized.append(record["path"])
        bpy.context.view_layer.update()
        layout_report = {
            "origin": plan["origin"],
            "spacing": spacing,
            "spacing_source": "input"
            if plan["spacing"] is not None
            else "auto: 1.1 x largest footprint in this call",
            "columns": plan["columns"],
            "axis": plan["axis"],
            "ground": plan["ground"],
            "oversized": oversized,
        }

    end = offset + len(page)
    return {
        "directory": str(root) if root is not None else None,
        "total": total,
        "offset": offset,
        "next_offset": end if end < total else None,
        "listing_token": token,
        "unsupported_skipped": unsupported,
        "collection": target.name if target is not None else None,
        "collection_created": created_collection,
        "imported": len(results),
        "failed": len(failures),
        "files": results,
        "failures": failures,
        "images_merged": merged_total,
        "layout": layout_report,
        "seconds": round(time.monotonic() - started, 3),
    }
