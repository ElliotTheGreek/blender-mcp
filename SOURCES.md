# Design references and provenance

This implementation was written for this project. No third-party Blender MCP
implementation files are vendored in this release. Existing projects informed the
architecture; this does not establish that every implementation detail is production-proven.

| Reference | Observed idea used here | Upstream license/status |
|---|---|---|
| [ahujasid/mcp-for-blender](https://github.com/ahujasid/mcp-for-blender) | Multi-angle feedback, scene inspection, generation-provider integration, explicit Python escape hatch | GPL-3.0; implementation not copied |
| [PoBruno/mcp-blender-agent](https://github.com/PoBruno/mcp-blender-agent) | Structured operation contracts, main-thread queue, domain separation, undo grouping | MIT; implementation not copied |
| [bpy-dev/blender-mcp](https://github.com/bpy-dev/blender-mcp) | Inspect the active runtime API instead of guessing version-specific fields | GPL-3.0; implementation not copied |
| FlowDot MCP's exposed “Start Here” learning interface | Concise learn:// resources organized by feature area | Behavioral reference supplied through connected tool metadata; no source code copied |
| [Official MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk/tree/v1.x) | MCP resources, tools, notifications and stdio transport | MIT dependency, resolved in uv.lock |
| [Blender Python API](https://docs.blender.org/api/current/) | RNA, bpy.ops, evaluated meshes, BVH, properties and modifiers | Official API reference |
| [Blender slotted actions migration](https://developer.blender.org/docs/release_notes/4.4/upgrading/slotted_actions/) and [5.0 Python API changes](https://developer.blender.org/docs/release_notes/5.0/python_api/) | Action slots and channel bags; version-compatible animation inspection/editing | Official API documentation; implementation not copied |
| [Meshy API documentation](https://docs.meshy.ai/en/api) | Image/model task submission, polling and asset retrieval | Service documentation; provider calls not exercised with paid credentials |

Project license: GPL-3.0-or-later; see LICENSE. If future changes copy or adapt
upstream implementation code, add its exact source revision, file list, license
and required notices here. Do not silently mix licensed source into the project.
