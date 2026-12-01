"""Structured sequential execution with explicit partial-failure reporting."""

import inspect

from .errors import AgentError, require


def run(operations, dry_run=False):
    from .runtime import Runtime

    runtime = Runtime(allow_python=False)
    require(
        isinstance(operations, list) and 1 <= len(operations) <= 200,
        "INVALID_BATCH",
        "Supply 1-200 operations.",
    )
    prepared = []
    for index, step in enumerate(operations):
        name, args = step.get("operation"), step.get("arguments")
        require(
            name in runtime.tools
            and name in runtime.operations
            and name not in {"operation_batch", "python_execute", "project_reload_tools"},
            "INVALID_BATCH_OPERATION",
            "Batch requires registered, non-service operations; no recursive batches or Python.",
            index=index,
        )
        require(
            isinstance(args, dict),
            "INVALID_ARGUMENT",
            "Each operation needs argument mapping.",
            index=index,
        )
        require(
            name != "operator_run"
            or args.get("operator", "").split(".")[0] not in {"wm", "preferences", "script", "agent"},
            "BATCH_LIFECYCLE",
            "Run lifecycle and file operators outside batches.",
            index=index,
        )
        try:
            inspect.signature(runtime.operations[name]).bind(**args)
        except TypeError as exc:
            raise AgentError("INVALID_ARGUMENT", str(exc), index=index) from exc
        prepared.append((name, args))
    if dry_run:
        return {
            "validated_signatures": len(prepared),
            "note": "No operation executed. Scene references and handler values are not preflighted.",
        }
    completed = []
    for index, (name, args) in enumerate(prepared):
        try:
            result = runtime.operations[name](**args)
            completed.append({"index": index, "operation": name, "result": result})
        except Exception as exc:  # noqa: BLE001 -- report partial batch state for arbitrary handler failures
            error = {
                "code": getattr(exc, "code", "BLENDER_ERROR"),
                "message": str(exc),
                **getattr(exc, "details", {}),
            }
            return {
                "complete": False,
                "completed": completed,
                "failed_index": index,
                "failed_operation": name,
                "error": error,
                "remaining": len(prepared) - index - 1,
                "rollback": False,
                "recovery": "Inspect the failed operation for partial changes. Do not rerun the entire batch.",
            }
    return {"complete": True, "completed": completed, "rollback": False}
