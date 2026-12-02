"""Write chosen datablocks (and what they reference) to a separate .blend library file."""

import os
from pathlib import Path

import bpy

from . import data_access
from .errors import require


def write(path, datablocks, overwrite=False, relative_paths=True, fake_user=True, compress=True):
    require(isinstance(path, str) and path.lower().endswith(".blend"), "INVALID_PATH", "Use a .blend path.")
    target = Path(path)
    require(target.is_absolute(), "INVALID_PATH", "Use an absolute path.")
    require(target.parent.is_dir(), "FOLDER_NOT_FOUND", "The destination folder does not exist.")
    require(
        bpy.data.filepath == ""
        or os.path.normcase(os.path.abspath(bpy.data.filepath))
        != os.path.normcase(os.path.abspath(str(target))),
        "ACTIVE_FILE",
        "Refusing to overwrite the open project; use a different library path.",
    )
    require(
        overwrite is True or not target.exists(),
        "FILE_EXISTS",
        "File exists; pass overwrite=true to replace it.",
    )
    require(isinstance(datablocks, list) and datablocks, "INVALID_ARGUMENT", "Supply datablocks to write.")
    ids = []
    for entry in datablocks:
        require(
            isinstance(entry, dict) and set(entry) == {"kind", "name"},
            "INVALID_ARGUMENT",
            "Each datablock is {kind, name}, e.g. {kind: materials, name: ...}.",
        )
        ids.append(data_access.find(entry["kind"], entry["name"]))
    bpy.data.libraries.write(
        str(target),
        set(ids),
        path_remap="RELATIVE_ALL" if relative_paths else "NONE",
        fake_user=bool(fake_user),
        compress=bool(compress),
    )
    require(target.is_file(), "WRITE_FAILED", "Blender did not write the library file.")
    return {
        "path": str(target),
        "bytes": target.stat().st_size,
        "datablocks": [{"kind": e["kind"], "name": i.name} for e, i in zip(datablocks, ids)],
        "note": "Referenced datablocks (images, node groups, meshes...) are written with them.",
    }
