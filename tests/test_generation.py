import asyncio

import pytest

from blender_agent_mcp import generation


class FakeProvider:
    name = "synthetic"

    def __init__(self):
        self.calls = []

    def configured(self):
        return True

    def start(self, kind, params):
        self.calls.append((kind, params))
        return "remote-test"

    def status(self, kind, remote_id):
        return {"status": "SUCCEEDED", "remote_id": remote_id}


def test_generation_idempotency_survives_repeated_calls(tmp_path, monkeypatch):
    monkeypatch.setenv("BLENDER_AGENT_CONFIG", str(tmp_path / "connection.json"))
    provider = FakeProvider()
    monkeypatch.setattr(generation, "providers", lambda: {provider.name: provider})

    async def scenario():
        first = await generation.start(None, "synthetic", "model", {"prompt": "test"}, "intended-request")
        second = await generation.start(None, "synthetic", "model", {"prompt": "test"}, "intended-request")
        assert first["data"]["remote_id"] == second["data"]["remote_id"]
        assert second["data"]["reused"]
        assert len(provider.calls) == 1
        with pytest.raises(ValueError, match="different"):
            await generation.start(None, "synthetic", "model", {"prompt": "changed"}, "intended-request")

    asyncio.run(scenario())


def test_uncertain_submission_is_never_recharged_automatically(tmp_path, monkeypatch):
    monkeypatch.setenv("BLENDER_AGENT_CONFIG", str(tmp_path / "connection.json"))
    provider = FakeProvider()

    def fail(kind, params):
        provider.calls.append((kind, params))
        raise TimeoutError("Response lost after submission")

    provider.start = fail
    monkeypatch.setattr(generation, "providers", lambda: {provider.name: provider})

    async def scenario():
        first = await generation.start(None, "synthetic", "model", {}, "lost-response")
        assert first["error"]["code"] == "SUBMISSION_UNCERTAIN"
        second = await generation.start(None, "synthetic", "model", {}, "lost-response")
        assert second["data"]["state"] == "SUBMISSION_UNCERTAIN"
        assert len(provider.calls) == 1

    asyncio.run(scenario())
