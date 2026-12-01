"""Run with isolated BLENDER_USER_SCRIPTS/CONFIG directories for packaging verification."""

import sys
from pathlib import Path

import bpy

archive = Path(sys.argv[sys.argv.index("--") + 1]).resolve()
bpy.ops.preferences.addon_install(filepath=str(archive))
bpy.ops.preferences.addon_enable(module="blender_agent")
assert "blender_agent" in bpy.context.preferences.addons
bpy.ops.preferences.addon_disable(module="blender_agent")
print("BLENDER_AGENT_PACKAGE_INSTALL_OK")
