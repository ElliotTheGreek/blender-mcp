# Explicit Python fallback

This domain exists only when BLENDER_AGENT_ALLOW_PYTHON=1 in the MCP process.
The Blender process must also have this environment variable when connecting.
It executes unrestricted Python with Blender process permissions; it is not a sandbox.

First learn the relevant domain, operator and data capabilities. If a structured
operation is missing, record that gap in reason. Keep code small, inspect results and
promote recurring work into a tested domain module. Never use Python just to avoid
learning an existing operation's schema.
