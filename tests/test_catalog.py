import asyncio
import importlib
import json

import jsonschema
from blender_agent.catalog import load_tools

from blender_agent_mcp.server import Application


def test_catalog_is_valid_and_every_domain_has_a_guide():
    app = Application()
    for tool in load_tools().values():
        jsonschema.Draft202012Validator.check_schema(tool.schema())
        assert (app.guides / (tool.domain + ".md")).is_file()


def test_small_initial_surface_and_required_learning():
    async def scenario():
        app = Application()
        assert len(await app.list_tools()) == 3
        denied = await app.call_tool(
            "blender_call", {"operation": "object_inspect", "arguments": {"object": "any"}}
        )
        assert denied.isError
        assert denied.structuredContent["error"]["code"] == "LEARN_REQUIRED"
        await app.learn("start")
        await app.learn("modifier")
        exposed = {t.name for t in await app.list_tools()}
        assert "modifier_inspect" in exposed and "mesh_vertices_move" not in exposed
        await app.learn("mesh", replace=True)
        exposed = {t.name for t in await app.list_tools()}
        assert "mesh_vertices_move" in exposed and "modifier_inspect" not in exposed

    asyncio.run(scenario())


def test_external_module_registration_without_editing_core(tmp_path, monkeypatch):
    module = tmp_path / "example_extension.py"
    module.write_text(
        "from blender_agent.catalog import Tool\nDOMAIN='custom'\nTOOLS=[Tool('custom_inspect','Example','example_extension:inspect',{})]\ndef inspect(): return {}\n"
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.setenv("BLENDER_AGENT_MODULES", "example_extension")
    importlib.invalidate_caches()
    assert load_tools()["custom_inspect"].domain == "custom"


def test_tool_contracts_do_not_embed_scene_specific_defaults():
    for tool in load_tools().values():
        for key in (
            "object",
            "objects",
            "collection",
            "collections",
            "groups",
            "unit_scale_mm",
            "clearance_mm",
        ):
            if key in tool.parameters:
                assert "default" not in tool.parameters[key], (tool.name, key)
    # The catalog can be serialized without importing Blender.
    assert json.dumps({name: t.schema() for name, t in load_tools().items()})


def test_batch_requires_domains_and_validates_all_steps_before_submission():
    async def scenario():
        app = Application()
        await app.learn("start")
        await app.learn("batch")
        arguments = {
            "operations": [
                {"operation": "object_transform", "arguments": {"object": "Example", "location": [1, 2, 3]}}
            ]
        }
        denied = await app.call_tool("operation_batch", arguments)
        assert denied.isError and "learn://scene" in denied.structuredContent["error"]["message"]
        await app.learn("scene")
        arguments["operations"][0]["arguments"]["location"] = [1, 2]
        invalid = await app.call_tool("operation_batch", arguments)
        assert invalid.isError

    asyncio.run(scenario())
