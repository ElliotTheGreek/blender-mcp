"""Provider plug-ins live outside Blender's main thread."""

import importlib
import os
import pkgutil


def providers():
    names = [m.name for m in pkgutil.iter_modules(__path__, __name__ + ".")]
    names += [n.strip() for n in os.environ.get("BLENDER_AGENT_PROVIDERS", "").split(",") if n.strip()]
    output = {}
    for name in names:
        module = importlib.import_module(name)
        adapter = getattr(module, "ADAPTER", None)
        if adapter:
            if adapter.name in output:
                raise ValueError("Duplicate generation provider: " + adapter.name)
            output[adapter.name] = adapter
    return output
