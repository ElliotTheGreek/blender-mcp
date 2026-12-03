"""Long-session job ledger, end to end: a separate headless Blender, the real HTTP bridge and the
MCP server's own client. Never the user's Blender: the connection file and port are isolated.

    BLENDER_BIN=/path/to/blender pytest tests/test_ledger_blender.py
"""

import asyncio
import os
import subprocess
import time
from pathlib import Path

import pytest

from blender_agent_mcp.client import BlenderClient, BridgeError

ROOT = Path(__file__).resolve().parents[1]
CAPACITY = 2000  # the add-on's default ledger cap
CALLS = 2600  # well past the cap


@pytest.fixture
def blender(tmp_path):
    config = tmp_path / "connection.json"
    environment = {**os.environ, "BLENDER_AGENT_CONFIG": str(config), "BLENDER_AGENT_PORT": "0"}
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    log_path = tmp_path / "blender.log"
    with log_path.open("w") as log:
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
            deadline = time.monotonic() + 30
            while not config.exists() and process.poll() is None and time.monotonic() < deadline:
                time.sleep(0.1)
            assert config.exists(), log_path.read_text()
            yield BlenderClient(path=config)
        finally:
            process.terminate()
            process.wait(timeout=10)


@pytest.mark.skipif(
    not os.environ.get("BLENDER_BIN"), reason="Set BLENDER_BIN for isolated Blender integration"
)
def test_long_session_runs_past_the_ledger_cap(blender):
    client = blender

    async def scenario():
        gate = asyncio.Semaphore(8)

        async def one(n):
            async with gate:
                if n % 10 == 0:
                    return await client.call(
                        "object_create_empty", {"name": f"Ledger empty {n}"}, request_id=f"ledger-{n}"
                    )
                return await client.call("scene_hierarchy", {"limit": 1}, request_id=f"ledger-{n}")

        results = await asyncio.gather(*(one(n) for n in range(CALLS)))
        failures = [r for r in results if not r.get("ok") or r.get("pending")]
        assert not failures, failures[:3]

        # Early results were returned long ago and have been released, visibly.
        with pytest.raises(BridgeError) as expired:
            await client.get_job("ledger-0")
        assert expired.value.error["code"] == "JOB_EXPIRED"
        # The newest result is still available for a repeat poll.
        assert (await client.get_job(f"ledger-{CALLS - 1}"))["state"] == "succeeded"

        # Resubmitting a released mutation is refused, not rerun.
        again = await client.call("object_create_empty", {"name": "Ledger empty 0"}, request_id="ledger-0")
        assert again["ok"] is False and again["error"]["code"] == "JOB_EXPIRED", again
        conflict = await client.call("scene_hierarchy", {"limit": 2}, request_id="ledger-0")
        assert conflict["error"]["code"] == "REQUEST_ID_CONFLICT", conflict

        # Fill the whole ledger with work nobody has fetched. Returned results make room,
        # but live and unfetched jobs never do, so the cap is finally reported clearly.
        held = []
        for n in range(CAPACITY):
            job = await asyncio.to_thread(
                client.request,
                "POST",
                "/jobs",
                {"operation": "scene_hierarchy", "arguments": {"limit": 1}, "request_id": f"held-{n}"},
            )
            held.append(job["id"])
        full = await client.call("scene_hierarchy", {"limit": 1}, request_id="over-cap")
        assert full["ok"] is False and full["error"]["code"] == "SESSION_FULL", full
        assert "queued or running" in full["error"]["message"]
        assert "not been fetched" in full["error"]["message"]
        # Every held job is still there to be polled or cancelled.
        for request_id in held:
            try:
                await client.cancel_job(request_id)
            except BridgeError as exc:
                assert exc.error["code"] == "NOT_CANCELLABLE", exc
                while (await client.get_job(request_id))["state"] in {"queued", "running"}:
                    await asyncio.sleep(0.05)
        # Once those results have been returned, the session continues.
        after = await client.call("scene_hierarchy", {"limit": 1}, request_id="after-cap")
        assert after["ok"] is True and not after.get("pending"), after

    asyncio.run(scenario())
