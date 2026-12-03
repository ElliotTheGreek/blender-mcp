bl_info = {
    "name": "Blender Agent",
    "author": "Blender Agent contributors",
    "version": (0, 1, 0),
    "blender": (4, 3, 0),
    "location": "3D View > Sidebar > Agent",
    "description": "Structured tools and visual feedback for MCP agents",
    "category": "Interface",
}

import json
import os
import secrets
from pathlib import Path

_server = None
_jobs = None
_classes = []


def config_path():
    override = os.environ.get("BLENDER_AGENT_CONFIG")
    return Path(override) if override else Path.home() / ".blender-agent" / "connection.json"


def start(port=9878, allow_python=False):
    import importlib

    import bpy

    from . import bridge
    from .runtime import Runtime

    global _server, _jobs
    if _server is not None:
        return
    # Nothing holds the old ledger now, so pick up installed bridge changes on Connect.
    # project_reload_tools deliberately leaves the bridge alone to preserve the live ledger.
    bridge = importlib.reload(bridge)
    JobQueue, start_http = bridge.JobQueue, bridge.start_http
    runtime = Runtime(allow_python=allow_python)
    jobs = JobQueue(runtime.execute)
    token = secrets.token_urlsafe(32)
    server = start_http(jobs, token, port)
    try:
        path = config_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps({"url": f"http://127.0.0.1:{server.server_port}", "token": token}), encoding="utf-8"
        )
        if os.name != "nt":
            path.chmod(0o600)
        bpy.app.timers.register(jobs.drain, first_interval=0.02, persistent=True)
    except Exception:
        server.shutdown()
        server.server_close()
        raise
    _jobs, _server = jobs, server


def stop():
    import bpy

    global _server, _jobs
    if _server:
        _server.shutdown()
        _server.server_close()
    if _jobs and bpy.app.timers.is_registered(_jobs.drain):
        bpy.app.timers.unregister(_jobs.drain)
    _server, _jobs = None, None


def reload_tools():
    """Refresh installed domain code while keeping the bridge and job ledger alive."""
    import importlib
    import pkgutil
    import sys

    from .errors import require

    require(_jobs is not None, "NOT_CONNECTED", "Connect the add-on before reloading tools.")
    previous = _jobs.execute.__self__
    importlib.invalidate_caches()
    names = [
        item.name
        for item in pkgutil.walk_packages(__path__, __name__ + ".")
        if item.name.rsplit(".", 1)[-1] not in {"bridge", "errors"}
    ]
    # Refresh imported function references after all new definitions are loaded.
    for _ in range(2):
        for name in sorted(names):
            if name in sys.modules:
                importlib.reload(sys.modules[name])
            else:
                importlib.import_module(name)
    from .runtime import Runtime

    replacement = Runtime(allow_python=previous.allow_python)
    _jobs.execute = replacement.execute
    return {
        "reloaded": True,
        "operation_count": len(replacement.operations) - 1,
        "note": "Bridge and job ledger preserved. Refresh the external MCP process to discover new contracts.",
    }


def register():
    import bpy

    class AGENT_OT_connect(bpy.types.Operator):
        bl_idname = "agent.connect"
        bl_label = "Connect Agent"

        def execute(self, context):
            try:
                start(allow_python=os.environ.get("BLENDER_AGENT_ALLOW_PYTHON") == "1")
            except Exception as exc:  # noqa: BLE001 -- report any Blender/add-on startup error in the UI
                self.report({"ERROR"}, str(exc))
                return {"CANCELLED"}
            return {"FINISHED"}

    class AGENT_OT_disconnect(bpy.types.Operator):
        bl_idname = "agent.disconnect"
        bl_label = "Disconnect Agent"

        def execute(self, context):
            stop()
            return {"FINISHED"}

    class AGENT_OT_reload_tools(bpy.types.Operator):
        bl_idname = "agent.reload_tools"
        bl_label = "Reload Agent Tools"

        def execute(self, context):
            try:
                reload_tools()
            except Exception as exc:  # noqa: BLE001 -- display reload failures in Blender UI
                self.report({"ERROR"}, str(exc))
                return {"CANCELLED"}
            return {"FINISHED"}

    class AGENT_PT_panel(bpy.types.Panel):
        bl_label = "Blender Agent"
        bl_idname = "AGENT_PT_panel"
        bl_space_type = "VIEW_3D"
        bl_region_type = "UI"
        bl_category = "Agent"

        def draw(self, context):
            self.layout.label(text="Connected" if _server else "Disconnected")
            if _jobs is not None:
                stats = _jobs.stats()
                self.layout.label(text=f"Jobs held {stats['held']}/{stats['capacity']}, live {stats['live']}")
            self.layout.operator("agent.disconnect" if _server else "agent.connect")
            if _server:
                self.layout.operator("agent.reload_tools")

    _classes.extend([AGENT_OT_connect, AGENT_OT_disconnect, AGENT_OT_reload_tools, AGENT_PT_panel])
    for cls in _classes:
        bpy.utils.register_class(cls)


def unregister():
    import bpy

    stop()
    for cls in reversed(_classes):
        bpy.utils.unregister_class(cls)
    _classes.clear()
