# Extending Blender Agent

The top rule is dynamic, modular behavior. Add capabilities, not rules for a particular
scene. Names and dimensions belong in input data. Runtime Blender schemas determine
available fields, enum choices and operators.

## Domain modules

Add a manifest to `addon/blender_agent/modules/` or set `BLENDER_AGENT_MODULES` to an
importable external module in both processes. It exports `TOOLS`, a sequence of
`blender_agent.catalog.Tool` values. Each tool includes a name, short description,
handler reference, parameter JSON schemas, required fields, mutation flag and domain.
Set `DOMAIN` on the module to group it with an existing learning domain.

```python
from blender_agent.catalog import Tool, string

DOMAIN = "inspection"
TOOLS = [
    Tool(
        "inspect_custom_feature",
        "Inspect an explicitly selected feature.",
        "my_extension.handlers:inspect_feature",
        {"object": string()},
        ("object",),
        False,
    )
]
```

Keep manifest imports dependency-free: they are loaded outside Blender too. Handler
modules may import `bpy`; they load inside Blender. Handler arguments must match the
contract. Return JSON-compatible data. Raise `AgentError(code, message, **details)`
for expected errors. Every Blender handler is executed on the main thread.

For new built-in domains, include `src/blender_agent_mcp/learn/<domain>.md`. External
domains receive generated contracts and a basic guide if no bundled guide exists;
ship task-specific learning material with the extension and teach the host to read it.
The domain only appears after learning. Never add an enormous startup tool list.

Validate all inputs before editing; undo is not rollback. If a multi-field operation
can fail partway through, restore its previous values or report exactly what changed.
Use `bpy.context.temp_override` and restore context when invoking context-dependent
operators. Test success, invalid inputs, stale state, and partial failure using a
separate Blender process.

For a connected development session, copy changed add-on files into the installed
add-on, then call `project_reload_tools` outside a batch. The handler modules and
runtime catalog are rebuilt without stopping the HTTP queue or losing request IDs.
New MCP sessions discover external catalog changes from the repository. Keep bridge
protocol changes compatible or explicitly arrange a reconnect when that is required.

`operation_batch` validates nested contracts and learning requirements before
submitting. Its Blender handler stops at the first runtime failure, reports completed
operations and does not claim atomic rollback. New domains should fit this contract
rather than introducing special dispatch branches or project-specific recipes.

## External services

A manifest handler starting with `service:<module>:<function>` executes in the MCP
process rather than Blender. These handlers are async and receive the bridge client
as their first argument. Keep network I/O outside Blender's main thread.

Generation provider modules export `ADAPTER` with:

- `name`: unique provider identifier.
- `configured()`: whether credentials are available, without exposing them.
- `describe()`: task types, required parameters, documentation, billing information.
- `start(task_type, parameters)`: submit exactly once and return a remote id.
- `status(task_type, remote_id)`: return status/progress plus model/image URLs.

Register extra modules through `BLENDER_AGENT_PROVIDERS`. The generation service
owns request-id persistence and fetch/import orchestration. Never automatically retry
a paid submission with an uncertain result. A provider's API endpoints are protocol
details inside its adapter; model choices and scene assumptions are input data.

## Contributor checklist

- One module owns each operation. No duplicate tool names.
- Learning material explains units, context, failure behavior and relevant limitations.
- Dynamic settings are inspected from Blender, not copied from one local scene.
- Tests cover meaningful behavior; do not simply compare a wrapper to its own code.
- Preserve upstream notices when adding third-party implementation code.
- Update the package and run a real-Blender integration check before shipping.
