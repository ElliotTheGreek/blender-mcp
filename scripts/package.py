"""Build a portable add-on and machine-local MCP config without changing app settings."""

import json
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
destination = ROOT / "dist"
destination.mkdir(exist_ok=True)
addon = ROOT / "addon" / "blender_agent"
archive = destination / "blender_agent-0.1.0.zip"
with ZipFile(archive, "w", ZIP_DEFLATED) as output:
    for path in sorted(addon.rglob("*.py")):
        if "__pycache__" not in path.parts:
            output.write(path, path.relative_to(addon.parent))
    for name in ("LICENSE", "SOURCES.md"):
        if (ROOT / name).exists():
            output.write(ROOT / name, "blender_agent/" + name)
configuration = {
    "mcpServers": {"blender-agent": {"command": sys.executable, "args": ["-m", "blender_agent_mcp.server"]}}
}
(destination / "mcp-config.json").write_text(json.dumps(configuration, indent=2), encoding="utf-8")
(destination / "mcp-config.toml").write_text(
    "[mcp_servers.blender-agent]\ncommand = "
    + json.dumps(sys.executable)
    + '\nargs = ["-m", "blender_agent_mcp.server"]\n',
    encoding="utf-8",
)
print(archive)
print(destination / "mcp-config.json")
print(destination / "mcp-config.toml")
