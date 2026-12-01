"""Dependency-free module contracts; importable both inside and outside Blender."""

import importlib
import os
import pkgutil
from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    handler: str
    parameters: dict
    required: tuple = ()
    mutation: bool = False
    domain: str = ""

    def schema(self):
        return {
            "type": "object",
            "properties": self.parameters,
            "required": list(self.required),
            "additionalProperties": False,
        }


def string(description="", **kwargs):
    return {"type": "string", "description": description, **kwargs}


def number(description="", **kwargs):
    return {"type": "number", "description": description, **kwargs}


def integer(description="", **kwargs):
    return {"type": "integer", "description": description, **kwargs}


def boolean(description="", **kwargs):
    return {"type": "boolean", "description": description, **kwargs}


def array(items, description="", **kwargs):
    return {"type": "array", "items": items, "description": description, **kwargs}


def vector(description=""):
    return array(number(), description, minItems=3, maxItems=3)


def mapping(description="", **kwargs):
    return {"type": "object", "description": description, **kwargs}


def load_tools():
    from . import modules

    names = [item.name for item in pkgutil.iter_modules(modules.__path__, modules.__name__ + ".")]
    names += [name.strip() for name in os.environ.get("BLENDER_AGENT_MODULES", "").split(",") if name.strip()]
    result = {}
    for name in sorted(names):
        module = importlib.import_module(name)
        for tool in getattr(module, "TOOLS", ()):
            if tool.name in result:
                raise ValueError(f"Duplicate tool name: {tool.name}")
            domain = getattr(module, "DOMAIN", name.rsplit(".", 1)[-1].removesuffix("_tools"))
            result[tool.name] = replace(tool, domain=tool.domain or domain)
    return result
