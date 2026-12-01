"""Domain registry executed exclusively on Blender's main thread."""

import importlib
import inspect
from pathlib import Path

import bpy

from .catalog import load_tools
from .errors import AgentError, require


class Runtime:
    def __init__(self, allow_python=False):
        self.allow_python = allow_python
        self.tools = load_tools()
        if not allow_python:
            self.tools.pop("python_execute", None)
        self.operations = {}
        for name, tool in self.tools.items():
            if tool.handler.startswith("service:"):
                continue
            if tool.handler.startswith("@"):
                fn = getattr(self, tool.handler[1:])
            else:
                module, function = tool.handler.split(":")
                if "." in module:
                    imported = importlib.import_module(module)
                else:
                    try:
                        imported = importlib.import_module("." + module, __package__)
                    except ModuleNotFoundError as exc:
                        if exc.name != __package__ + "." + module:
                            raise
                        imported = importlib.import_module(module)
                fn = getattr(imported, function)
            self.operations[name] = fn
        self.operations["catalog"] = self.catalog

    def catalog(self):
        return [
            {
                "name": t.name,
                "description": t.description,
                "inputSchema": t.schema(),
                "mutation": t.mutation,
                "domain": t.domain,
            }
            for t in self.tools.values()
        ]

    def execute(self, operation, arguments):
        fn = self.operations.get(operation)
        require(fn is not None, "UNKNOWN_OPERATION", f"Unsupported operation: {operation}")
        try:
            inspect.signature(fn).bind(**arguments)
        except TypeError as exc:
            raise AgentError("INVALID_ARGUMENT", str(exc)) from exc
        mutation = operation in self.tools and self.tools[operation].mutation
        undo = mutation and not bpy.app.background and bpy.ops.ed.undo_push.poll()
        if undo:
            bpy.ops.ed.undo_push(message="Before Agent: " + operation)
        try:
            return fn(**arguments)
        finally:
            if undo:
                bpy.ops.ed.undo_push(message="Agent: " + operation)

    def status(self):
        return {
            "version": "0.1.0",
            "blender": bpy.app.version_string,
            "background": bpy.app.background,
            "file": bpy.data.filepath,
            "scene": bpy.context.scene.name,
            "mode": bpy.context.mode,
            "units": {
                "system": bpy.context.scene.unit_settings.system,
                "scale_length": bpy.context.scene.unit_settings.scale_length,
                "interpretation": "Confirm physical modeling convention; NONE has no declared physical unit.",
            },
            "python_fallback": self.allow_python,
            "operation_count": len(self.operations) - 1,
            "domains": sorted({t.domain for t in self.tools.values()}),
            "discovery": "Read the relevant learn:// resource to discover operation contracts.",
            "limitations": [
                "Vertex edits currently require Object Mode and a single-user mesh without shape keys.",
                "Previews are solid shape views with selectable projection; they are not final material renders.",
                "Undo checkpoints require interactive Blender; operations are not global transactions.",
            ],
        }

    def save_copy(self, path):
        target = Path(path).expanduser()
        require(
            target.is_absolute() and target.suffix.lower() == ".blend",
            "INVALID_PATH",
            "Supply an absolute .blend path.",
        )
        require(not target.exists(), "FILE_EXISTS", "Choose a new filename for the checkpoint.")
        require(target.parent.is_dir(), "DIRECTORY_NOT_FOUND", "Parent directory must already exist.")
        result = bpy.ops.wm.save_as_mainfile(filepath=str(target), copy=True)
        require("FINISHED" in result, "SAVE_FAILED", "Blender did not save the checkpoint.")
        return {"path": str(target), "active_file": bpy.data.filepath}

    def asset_import(self, path):
        target = Path(path).expanduser()
        require(
            target.is_absolute() and target.is_file(),
            "FILE_NOT_FOUND",
            "Supply an existing absolute model path.",
        )
        require(bpy.context.mode == "OBJECT", "WRONG_MODE", "Import currently requires Object Mode.")
        suffix = target.suffix.lower()
        require(
            suffix in {".glb", ".gltf", ".obj", ".fbx"},
            "UNSUPPORTED_FORMAT",
            "Supported: glb, gltf, obj, fbx.",
        )
        before = set(bpy.data.objects)
        if suffix in {".glb", ".gltf"}:
            outcome = bpy.ops.import_scene.gltf(filepath=str(target))
        elif suffix == ".fbx":
            outcome = bpy.ops.import_scene.fbx(filepath=str(target))
        else:
            outcome = bpy.ops.wm.obj_import(filepath=str(target))
        added = sorted(o.name for o in set(bpy.data.objects) - before)
        require("FINISHED" in outcome, "IMPORT_CANCELLED", "Import did not finish.", objects_added=added)
        return {"path": str(target), "objects": added}

    def python_execute(self, code, reason):
        require(self.allow_python, "PYTHON_DISABLED", "Python fallback is disabled.")
        require(reason.strip(), "REASON_REQUIRED", "Explain the missing structured capability.")
        import io
        from contextlib import redirect_stdout

        output = io.StringIO()
        with redirect_stdout(output):
            try:
                exec(compile(code, "<agent-fallback>", "exec"), {"bpy": bpy, "__name__": "__agent__"})  # noqa: S102 -- explicit opt-in fallback
            except BaseException as exc:
                raise AgentError("PYTHON_FAILED", str(exc)) from exc
        return {"reason": reason, "output": output.getvalue()[:16000], "fallback_used": True}
