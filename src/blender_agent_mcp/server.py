"""Small initial tool surface; learn resources activate domain-specific tools."""

import asyncio
import base64
import importlib
import json
from pathlib import Path

import jsonschema
from blender_agent.catalog import load_tools
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server
from mcp.types import CallToolResult, ImageContent, Resource, TextContent, ToolAnnotations
from mcp.types import Tool as MCPTool

from .client import BlenderClient, BridgeError

BOOTSTRAP = [
    MCPTool(
        name="blender_learn",
        description="START HERE. Read learn://start, then a domain guide. Activates only that domain's tools.",
        inputSchema={
            "type": "object",
            "properties": {
                "topic": {"type": "string", "default": "start"},
                "replace": {"type": "boolean", "default": False},
            },
            "additionalProperties": False,
        },
    ),
    MCPTool(
        name="blender_call",
        description="Call a learned structured operation if your client does not refresh its tool list. Read its learn:// guide first.",
        inputSchema={
            "type": "object",
            "properties": {
                "operation": {"type": "string"},
                "arguments": {"type": "object"},
                "request_id": {"type": "string"},
            },
            "required": ["operation", "arguments"],
            "additionalProperties": False,
        },
    ),
    MCPTool(
        name="blender_job",
        description="Inspect an accepted Blender job, or cancel it before it starts. Never repeat a pending mutation.",
        inputSchema={
            "type": "object",
            "properties": {"job_id": {"type": "string"}, "cancel": {"type": "boolean", "default": False}},
            "required": ["job_id"],
            "additionalProperties": False,
        },
    ),
]


def result(payload):
    content = [TextContent(type="text", text=json.dumps(payload, ensure_ascii=False))]
    if payload.get("ok"):
        for image in payload.get("data", {}).get("images", []):
            path = image.get("path")
            if path:
                content.append(TextContent(type="text", text=image.get("view", "Preview")))
                content.append(
                    ImageContent(
                        type="image",
                        mimeType="image/png",
                        data=base64.b64encode(Path(path).read_bytes()).decode(),
                    )
                )
    return CallToolResult(content=content, structuredContent=payload, isError=not payload.get("ok", True))


class Application:
    def __init__(self):
        self.server = Server(
            "blender-agent",
            version="0.1.0",
            instructions="Read learn://start before work. Read a domain guide to enable its structured tools. "
            "Discover scene data and live Blender schemas; never assume object names, units or manufacturing tolerance.",
        )
        self.client = BlenderClient()
        self.active = set()
        self.started = False
        self.tools = load_tools()
        self.guides = Path(__file__).parent / "learn"
        self.server.list_tools()(self.list_tools)
        self.server.list_resources()(self.list_resources)
        self.server.read_resource()(self.read_resource)
        self.server.call_tool()(self.call_tool)

    def domains(self):
        return sorted({t.domain for t in self.tools.values()})

    async def list_tools(self):
        return [
            *BOOTSTRAP,
            *[
                MCPTool(
                    name=t.name,
                    description=t.description,
                    inputSchema=t.schema(),
                    annotations=ToolAnnotations(readOnlyHint=not t.mutation),
                )
                for t in self.tools.values()
                if t.domain in self.active
            ],
        ]

    async def list_resources(self):
        return [
            Resource(
                uri="learn://" + topic,
                name=topic,
                description="Blender Agent learning guide: " + topic,
                mimeType="text/markdown",
            )
            for topic in ["start", *self.domains()]
        ]

    async def learn(self, topic, replace=False):
        topic = topic.removeprefix("learn://").rstrip("/")
        if topic != "start" and not self.started:
            raise ValueError("Read learn://start first.")
        if topic != "start" and topic not in self.domains():
            raise ValueError("Unknown topic. Available: start, " + ", ".join(self.domains()))
        guide = self.guides / (topic + ".md")
        text = (
            guide.read_text(encoding="utf-8")
            if guide.exists()
            else "Use the structured contracts below. Inspect before modifying."
        )
        if topic == "start":
            self.started = True
            text += "\n\nAvailable domains:\n" + "\n".join("- learn://" + name for name in self.domains())
        else:
            if replace:
                self.active.clear()
            self.active.add(topic)
            definitions = [
                {"name": t.name, "description": t.description, "inputSchema": t.schema()}
                for t in self.tools.values()
                if t.domain == topic
            ]
            text += "\n\nStructured tool contracts:\n```json\n" + json.dumps(definitions, indent=2) + "\n```"
            try:
                await self.server.request_context.session.send_tool_list_changed()
            except (LookupError, AttributeError):
                pass  # Direct unit test; an MCP request has a session.
        return text

    async def read_resource(self, uri):
        return await self.learn(str(uri))

    async def call_tool(self, name, arguments):
        try:
            if name == "blender_learn":
                return result(
                    {
                        "ok": True,
                        "data": {
                            "guide": await self.learn(
                                arguments.get("topic", "start"), arguments.get("replace", False)
                            )
                        },
                    }
                )
            if name == "blender_job":
                try:
                    job = await (
                        self.client.cancel_job(arguments["job_id"])
                        if arguments.get("cancel")
                        else self.client.get_job(arguments["job_id"])
                    )
                except BridgeError as exc:
                    if exc.error is None:
                        raise
                    # e.g. JOB_EXPIRED: the job ran and its result was released; never rerun it.
                    return result({"ok": False, "job_id": arguments["job_id"], "error": exc.error})
                return result({"job_id": job["id"], **job.get("result", {"ok": True, "state": job["state"]})})
            request_id = None
            if name == "blender_call":
                request_id = arguments.get("request_id")
                name, arguments = arguments["operation"], arguments["arguments"]
            tool = self.tools.get(name)
            if tool is None:
                raise ValueError("Unknown structured operation.")
            if not self.started or tool.domain not in self.active:
                return result(
                    {
                        "ok": False,
                        "error": {
                            "code": "LEARN_REQUIRED",
                            "message": f"Read learn://start, then learn://{tool.domain} before using this operation.",
                        },
                    }
                )
            jsonschema.validate(arguments, tool.schema())
            if name == "operation_batch":
                for index, step in enumerate(arguments["operations"]):
                    nested = self.tools.get(step["operation"])
                    if (
                        nested is None
                        or nested.name in {"operation_batch", "python_execute", "project_reload_tools"}
                        or nested.handler.startswith("service:")
                    ):
                        raise ValueError(f"Batch step {index} is not an allowed structured operation.")
                    if nested.domain not in self.active:
                        raise ValueError(f"Batch step {index}: read learn://{nested.domain} first.")
                    jsonschema.validate(step["arguments"], nested.schema())
            if tool.handler.startswith("service:"):
                _, module, function = tool.handler.split(":")
                fn = getattr(importlib.import_module("." + module, __package__), function)
                return result(await fn(self.client, **arguments))
            return result(await self.client.call(name, arguments, request_id=request_id))
        except (ValueError, KeyError, BridgeError, jsonschema.ValidationError) as exc:
            return result({"ok": False, "error": {"code": "INVALID_REQUEST", "message": str(exc)}})

    async def run(self):
        async with stdio_server() as (reader, writer):
            await self.server.run(reader, writer, self.server.create_initialization_options())


def main():
    asyncio.run(Application().run())


if __name__ == "__main__":
    main()
