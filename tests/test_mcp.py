import asyncio
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from pydantic import AnyUrl

ROOT = Path(__file__).resolve().parents[1]


def test_stdio_learning_resources_and_dynamic_tools():
    async def scenario():
        async with (
            stdio_client(
                StdioServerParameters(command=sys.executable, args=["-m", "blender_agent_mcp.server"])
            ) as (reader, writer),
            ClientSession(reader, writer) as session,
        ):
            await session.initialize()
            assert len((await session.list_tools()).tools) == 3
            resources = (await session.list_resources()).resources
            assert any(str(r.uri) == "learn://assembly" for r in resources)
            await session.read_resource(AnyUrl("learn://start"))
            await session.read_resource(AnyUrl("learn://assembly"))
            exposed = {t.name for t in (await session.list_tools()).tools}
            assert "fit_check_pair" in exposed and "modifier_update" not in exposed

    asyncio.run(scenario())


@pytest.mark.skipif(
    not os.environ.get("BLENDER_BIN"), reason="Set BLENDER_BIN for isolated Blender integration"
)
def test_mcp_to_real_blender(tmp_path):
    config = tmp_path / "connection.json"
    environment = {**os.environ, "BLENDER_AGENT_CONFIG": str(config), "BLENDER_AGENT_PORT": "0"}
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    with (tmp_path / "blender.log").open("w") as log:
        process = subprocess.Popen(
            [
                os.environ["BLENDER_BIN"],
                "--background",
                "--factory-startup",
                "--python-exit-code",
                "1",
                "--python",
                str(ROOT / "scripts" / "headless.py"),
            ],
            env=environment,
            stdout=log,
            stderr=subprocess.STDOUT,
            creationflags=flags,
        )
        try:
            deadline = time.monotonic() + 20
            while not config.exists() and process.poll() is None and time.monotonic() < deadline:
                time.sleep(0.1)
            assert config.exists(), (tmp_path / "blender.log").read_text()

            async def scenario():
                server = StdioServerParameters(
                    command=sys.executable, args=["-m", "blender_agent_mcp.server"], env=environment
                )
                async with (
                    stdio_client(server) as (reader, writer),
                    ClientSession(reader, writer) as session,
                ):
                    await session.initialize()
                    for topic in ("start", "project", "scene", "modifier", "assembly"):
                        await session.read_resource(AnyUrl("learn://" + topic))
                    status = await session.call_tool("status", {})
                    assert not status.isError and status.structuredContent["data"]["background"]
                    create = await session.call_tool(
                        "object_create", {"primitive": "cube", "name": "Integration specimen"}
                    )
                    assert not create.isError
                    edit = await session.call_tool(
                        "modifier_add",
                        {
                            "object": "Integration specimen",
                            "type": "BEVEL",
                            "name": "Integration modifier",
                            "settings": {"width": 0.1},
                        },
                    )
                    assert not edit.isError
                    measurement = await session.call_tool(
                        "measure_objects", {"objects": ["Integration specimen"], "unit_scale_mm": 10}
                    )
                    assert measurement.structuredContent["data"]["objects"][0]["dimensions_mm"] == [
                        20,
                        20,
                        20,
                    ]
                    preview = await session.call_tool(
                        "view_capture",
                        {"objects": ["Integration specimen"], "views": ["front"], "resolution": 128},
                    )
                    assert any(c.type == "image" for c in preview.content), preview

            asyncio.run(scenario())
        finally:
            process.terminate()
            process.wait(timeout=10)
