import json
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest
from blender_agent.bridge import JobQueue, start_http
from blender_agent.errors import AgentError


def test_duplicate_request_never_repeats_mutation():
    effects = []
    queue = JobQueue(lambda operation, args: effects.append(args["value"]) or {"changed": True})
    queue.submit("edit", {"value": 1}, "same-id")
    queue.submit("edit", {"value": 1}, "same-id")
    queue.drain()
    queue.drain()
    assert effects == [1]
    assert queue.get("same-id")["state"] == "succeeded"
    with pytest.raises(AgentError, match="already used"):
        queue.submit("edit", {"value": 2}, "same-id")


def test_cancelled_queued_work_does_not_run():
    effects = []
    queue = JobQueue(lambda *_: effects.append(1))
    queue.submit("edit", {}, "cancel-me")
    queue.cancel("cancel-me")
    queue.drain()
    assert effects == []
    assert queue.get("cancel-me")["state"] == "cancelled"


def test_errors_and_capacity_are_explicit():
    def fail(*_):
        raise AgentError("STALE", "Read again")

    queue = JobQueue(fail, capacity=1)
    queue.submit("edit", {}, "first")
    queue.drain()
    assert queue.get("first")["result"]["error"]["code"] == "STALE"
    with pytest.raises(AgentError, match="full"):
        queue.submit("edit", {}, "second")


def test_http_requires_token_and_enqueues_without_executing():
    effects = []
    queue = JobQueue(lambda *_: effects.append(1))
    server = start_http(queue, "test-only-token", port=0)
    url = f"http://127.0.0.1:{server.server_port}/jobs"
    try:
        with pytest.raises(HTTPError) as error:
            urlopen(Request(url, data=b"{}"), timeout=2)
        assert error.value.code == 401
        request = Request(
            url,
            data=json.dumps({"operation": "edit", "request_id": "http-job"}).encode(),
            headers={"Authorization": "Bearer test-only-token", "Content-Type": "application/json"},
        )
        with urlopen(request, timeout=2) as response:
            assert json.load(response)["state"] == "queued"
        assert effects == []
        queue.drain()
        assert effects == [1]
    finally:
        server.shutdown()
        server.server_close()
