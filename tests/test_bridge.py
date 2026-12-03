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
    with pytest.raises(AgentError, match="at its cap"):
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


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def fetch(queue, request_id):
    """What the HTTP handler does for a poll: read the job, then record a returned result."""
    job = queue.get(request_id)
    queue.mark_delivered(request_id)
    return job


def test_long_session_never_fills_when_results_are_returned():
    clock = FakeClock()
    queue = JobQueue(lambda _op, args: {"n": args["n"]}, capacity=50, clock=clock)
    for n in range(5000):
        queue.submit("edit", {"n": n}, f"job-{n}")
        queue.drain()
        assert fetch(queue, f"job-{n}")["result"]["data"] == {"n": n}
        clock.now += 0.05
        assert len(queue.jobs) <= 50
    assert queue.evicted_total >= 4950


def test_returned_results_survive_the_grace_period_then_expire():
    clock = FakeClock()
    queue = JobQueue(lambda *_: {}, delivered_grace=60, clock=clock)
    queue.submit("edit", {}, "kept")
    queue.drain()
    fetch(queue, "kept")
    clock.now += 59
    queue.submit("edit", {"other": 1})
    assert queue.get("kept")["state"] == "succeeded"
    queue.mark_delivered("kept")
    clock.now += 61
    queue.submit("edit", {"other": 2})
    with pytest.raises(AgentError) as error:
        queue.get("kept")
    assert error.value.code == "JOB_EXPIRED" and "already returned" in str(error.value)


def test_unfetched_results_are_kept_until_retention_even_under_pressure():
    clock = FakeClock()
    queue = JobQueue(lambda *_: {}, capacity=3, retention=600, clock=clock)
    for n in range(3):
        queue.submit("edit", {"n": n}, f"unfetched-{n}")
        queue.drain()
    with pytest.raises(AgentError) as error:
        queue.submit("edit", {"n": 3})
    assert error.value.code == "SESSION_FULL"
    assert "0 jobs are queued or running and 3 finished results have not been fetched" in str(error.value)
    assert all(queue.get(f"unfetched-{n}")["state"] == "succeeded" for n in range(3))
    clock.now += 601
    queue.submit("edit", {"n": 3}, "after-retention")
    with pytest.raises(AgentError) as error:
        queue.get("unfetched-0")
    assert error.value.code == "JOB_EXPIRED" and "never fetched" in str(error.value)


def test_live_jobs_are_never_evicted_and_full_error_says_so():
    clock = FakeClock()
    queue = JobQueue(lambda *_: {}, capacity=4, delivered_grace=0, retention=0, clock=clock)
    for n in range(4):
        queue.submit("edit", {"n": n}, f"live-{n}")
    clock.now += 10_000
    with pytest.raises(AgentError) as error:
        queue.submit("edit", {"n": 4})
    assert error.value.code == "SESSION_FULL"
    assert "4 jobs are queued or running and 0 finished results" in str(error.value)
    assert [queue.get(f"live-{n}")["state"] for n in range(4)] == ["queued"] * 4
    queue.drain()  # one finishes; it was never fetched but retention is 0 here
    queue.submit("edit", {"n": 4}, "room")
    assert queue.get("live-1")["state"] == "queued"


def test_pressure_evicts_returned_results_least_recently_used_first():
    clock = FakeClock()
    queue = JobQueue(lambda *_: {}, capacity=3, clock=clock)
    for name in ("a", "b", "c"):
        queue.submit("edit", {"id": name}, name)
        queue.drain()
        fetch(queue, name)
        clock.now += 1
    queue.get("a")  # a is now the most recently used
    queue.submit("edit", {"id": "d"}, "d")
    assert set(queue.jobs) == {"a", "c", "d"}


def test_evicted_request_id_is_never_run_again():
    effects = []
    clock = FakeClock()
    queue = JobQueue(lambda _op, args: effects.append(args["v"]) or {}, capacity=1, clock=clock)
    queue.submit("edit", {"v": 1}, "once")
    queue.drain()
    fetch(queue, "once")
    queue.submit("edit", {"v": 2}, "next")  # evicts "once" under pressure
    queue.drain()
    with pytest.raises(AgentError) as error:
        queue.submit("edit", {"v": 1}, "once")
    assert error.value.code == "JOB_EXPIRED"
    with pytest.raises(AgentError, match="already used"):
        queue.submit("edit", {"v": 9}, "once")
    queue.drain()
    assert effects == [1, 2]


def test_cancelled_job_released_before_its_turn_is_skipped():
    effects = []
    clock = FakeClock()
    queue = JobQueue(lambda *_: effects.append(1), capacity=1, clock=clock)
    queue.submit("edit", {}, "cancel-me")
    queue.cancel("cancel-me")
    queue.mark_delivered("cancel-me")
    queue.submit("edit", {"x": 1}, "replacement")
    assert "cancel-me" not in queue.jobs
    queue.drain()  # skips the released job's stale slot and runs the replacement in one tick
    assert effects == [1]
    assert queue.get("replacement")["state"] == "succeeded"


def test_http_poll_marks_results_returned_only_after_a_finished_reply():
    queue = JobQueue(lambda *_: {"done": True}, capacity=2)
    server = start_http(queue, "test-only-token", port=0)
    base = f"http://127.0.0.1:{server.server_port}"
    headers = {"Authorization": "Bearer test-only-token", "Content-Type": "application/json"}

    def http(route, body=None):
        data = json.dumps(body).encode() if body is not None else None
        with urlopen(Request(base + route, data=data, headers=headers), timeout=2) as response:
            return json.load(response)

    try:
        assert http("/jobs", {"operation": "edit", "request_id": "polled"})["state"] == "queued"
        assert http("/jobs/polled")["state"] == "queued"
        assert queue.jobs["polled"]["delivered"] is False
        queue.drain()
        assert queue.jobs["polled"]["delivered"] is False
        assert http("/jobs/polled")["result"] == {"ok": True, "data": {"done": True}}
        assert queue.jobs["polled"]["delivered"] is True
        assert "touched" not in http("/jobs/polled")
    finally:
        server.shutdown()
        server.server_close()
