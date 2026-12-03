"""Loopback transport. HTTP threads never access bpy; Blender drains queued jobs.

An accepted request has one id. Poll it after a timeout; do not resubmit a mutation.

Ledger lifetime. Queued and running jobs are never evicted. A finished, failed or
cancelled job stays until its result has been returned over HTTP and has then sat
idle for a grace period, or until it has sat idle and unfetched for the retention
window. Under capacity pressure, returned results go first, least recently used
first. Results that were never returned and are still inside the retention window
are never evicted: the MCP server or an agent may still poll for them.

Eviction is never silent: an evicted id keeps a small tombstone (fingerprint digest
and final state). Polling it reports JOB_EXPIRED, and resubmitting the same request
id is refused rather than run again.
"""

import hashlib
import hmac
import json
import queue
import threading
import time
import uuid
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .errors import AgentError

LIVE = frozenset({"queued", "running"})
TERMINAL = frozenset({"succeeded", "failed", "cancelled"})
# Hidden bookkeeping, never sent to clients.
PRIVATE = frozenset({"arguments", "fingerprint", "touched", "delivered"})


class JobQueue:
    def __init__(
        self,
        execute,
        capacity=2000,
        delivered_grace=120.0,
        retention=900.0,
        tombstone_capacity=50_000,
        clock=time.monotonic,
    ):
        self.execute = execute
        self.capacity = capacity
        # Seconds a returned result stays available for a repeat poll (blender_job).
        self.delivered_grace = delivered_grace
        # Seconds an unfetched finished result waits for a poll before release.
        self.retention = retention
        self.tombstone_capacity = tombstone_capacity
        self.clock = clock
        self.pending = queue.Queue()
        self.jobs = OrderedDict()  # least recently used first
        self.expired = OrderedDict()  # id -> (fingerprint digest, final state, reason)
        self.evicted_total = 0
        self.lock = threading.Lock()

    @staticmethod
    def _fingerprint(operation, arguments):
        raw = json.dumps([operation, arguments], sort_keys=True, allow_nan=False)
        return hashlib.sha256(raw.encode()).hexdigest()

    def _touch(self, job):
        job["touched"] = self.clock()
        self.jobs.move_to_end(job["id"])

    def _expired_error(self, request_id):
        _, state, reason = self.expired[request_id]
        why = (
            "its result was already returned"
            if reason == "delivered"
            else "its result was never fetched within the retention window"
        )
        return AgentError(
            "JOB_EXPIRED",
            f"Job finished ({state}) and was released from the ledger because {why}. "
            "It was not run again. Inspect the scene for its effect; use a new request id "
            "only if you mean to repeat the operation.",
            state=state,
        )

    def _evictable(self, job, now, pressure):
        if job["state"] not in TERMINAL:
            return False
        idle = now - job["touched"]
        if job["delivered"]:
            return pressure or idle >= self.delivered_grace
        return idle >= self.retention

    def _evict(self, request_id, reason):
        job = self.jobs.pop(request_id)
        self.expired[request_id] = (job["fingerprint"], job["state"], reason)
        self.expired.move_to_end(request_id)
        while len(self.expired) > self.tombstone_capacity:
            self.expired.popitem(last=False)
        self.evicted_total += 1

    def _prune(self, pressure=False):
        now = self.clock()
        for request_id, job in list(self.jobs.items()):
            if pressure and len(self.jobs) < self.capacity:
                return
            if self._evictable(job, now, pressure):
                self._evict(request_id, "delivered" if job["delivered"] else "retention")

    def stats(self):
        with self.lock:
            live = sum(job["state"] in LIVE for job in self.jobs.values())
            return {
                "capacity": self.capacity,
                "held": len(self.jobs),
                "live": live,
                "unfetched": sum(
                    job["state"] in TERMINAL and not job["delivered"] for job in self.jobs.values()
                ),
                "evicted": self.evicted_total,
            }

    def submit(self, operation, arguments, request_id=None):
        request_id = request_id or str(uuid.uuid4())
        fingerprint = self._fingerprint(operation, arguments)
        with self.lock:
            old = self.jobs.get(request_id)
            if old is not None or request_id in self.expired:
                previous = old["fingerprint"] if old is not None else self.expired[request_id][0]
                if previous != fingerprint:
                    raise AgentError(
                        "REQUEST_ID_CONFLICT", "Request id was already used for another operation."
                    )
                if old is None:
                    raise self._expired_error(request_id)
                self._touch(old)
                return request_id
            self._prune()
            if len(self.jobs) >= self.capacity:
                self._prune(pressure=True)
            if len(self.jobs) >= self.capacity:
                live = sum(job["state"] in LIVE for job in self.jobs.values())
                unfetched = len(self.jobs) - live
                raise AgentError(
                    "SESSION_FULL",
                    f"Job ledger is at its cap of {self.capacity}: {live} jobs are queued or running "
                    f"and {unfetched} finished results have not been fetched yet. Nothing was evicted "
                    "because none of these may be dropped. Poll finished jobs with blender_job, "
                    "cancel queued work you no longer need, or wait for running work, then retry.",
                    live=live,
                    unfetched=unfetched,
                )
            self.jobs[request_id] = {
                "id": request_id,
                "state": "queued",
                "operation": operation,
                "arguments": arguments,
                "fingerprint": fingerprint,
                "created": time.time(),
                "touched": self.clock(),
                "delivered": False,
            }
            self.pending.put(request_id)
        return request_id

    def get(self, request_id):
        with self.lock:
            job = self.jobs.get(request_id)
            if job is None:
                if request_id in self.expired:
                    raise self._expired_error(request_id)
                raise AgentError("JOB_NOT_FOUND", "Unknown job; it may belong to a previous Blender session.")
            self._touch(job)
            return {k: v for k, v in job.items() if k not in PRIVATE}

    def mark_delivered(self, request_id):
        """Record that a finished job's result reached a client (called after a successful reply)."""
        with self.lock:
            job = self.jobs.get(request_id)
            if job is not None and job["state"] in TERMINAL:
                job["delivered"] = True
                self._touch(job)

    def cancel(self, request_id):
        with self.lock:
            job = self.jobs.get(request_id)
            if job is None:
                if request_id in self.expired:
                    raise self._expired_error(request_id)
                raise AgentError("JOB_NOT_FOUND", "Unknown job.")
            if job["state"] != "queued":
                raise AgentError(
                    "NOT_CANCELLABLE", "Only queued work can be cancelled. Inspect running work."
                )
            job["state"] = "cancelled"
            job.pop("arguments", None)
            self._touch(job)
        return self.get(request_id)

    def drain(self):
        # One operation per tick lets Blender handle UI events between operations.
        # Slots of cancelled (possibly already released) jobs are skipped without using a tick.
        while True:
            try:
                request_id = self.pending.get_nowait()
            except queue.Empty:
                return 0.02
            with self.lock:
                job = self.jobs.get(request_id)
                if job is None or job["state"] != "queued":
                    continue
                job["state"] = "running"
                self._touch(job)
                operation, arguments = job["operation"], job.pop("arguments")
                break
        try:
            result = self.execute(operation, arguments)
            # Guarantee the response is serializable before recording success.
            json.dumps(result, allow_nan=False)
            result = {"ok": True, "data": result}
        except AgentError as exc:
            result = {"ok": False, "error": {"code": exc.code, "message": str(exc), **exc.details}}
        except Exception as exc:  # noqa: BLE001 -- boundary converts arbitrary Blender errors to structured results
            result = {"ok": False, "error": {"code": "BLENDER_ERROR", "message": str(exc)}}
        with self.lock:
            job.update(state="succeeded" if result["ok"] else "failed", result=result)
            self._touch(job)
        return 0.02


def start_http(jobs, token, port=9878):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def reply(self, status, data):
            raw = json.dumps(data, allow_nan=False).encode()
            try:
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                self.wfile.flush()
            except OSError:  # client went away; the result stays unreturned
                return False
            return True

        def reply_job(self, status, job):
            # Only a result that was actually written counts as returned; until then it is kept.
            if self.reply(status, job) and job.get("state") in TERMINAL:
                jobs.mark_delivered(job["id"])

        def dispatch(self):
            if not hmac.compare_digest(self.headers.get("Authorization", ""), "Bearer " + token):
                self.reply(401, {"error": "Authentication required"})
                return
            try:
                if self.command == "POST":
                    length = int(self.headers.get("Content-Length", "0"))
                    if not 0 < length <= 2_000_000:
                        raise AgentError("INVALID_BODY", "Expected a JSON body of at most 2 MB.")
                    self.connection.settimeout(5)
                    body = json.loads(self.rfile.read(length))
                    if not isinstance(body, dict):
                        raise AgentError("INVALID_BODY", "Expected a JSON object.")
                    if self.path == "/jobs":
                        operation = body.get("operation")
                        arguments = body.get("arguments", {})
                        request_id = body.get("request_id")
                        if not isinstance(operation, str) or not isinstance(arguments, dict):
                            raise AgentError(
                                "INVALID_BODY", "operation must be a string; arguments an object."
                            )
                        if request_id is not None and (
                            not isinstance(request_id, str) or len(request_id) > 128
                        ):
                            raise AgentError("INVALID_BODY", "Invalid request id.")
                        job_id = jobs.submit(operation, arguments, request_id)
                        self.reply_job(202, jobs.get(job_id))
                        return
                    if self.path.startswith("/cancel/"):
                        self.reply_job(200, jobs.cancel(self.path.removeprefix("/cancel/")))
                        return
                if self.command == "GET" and self.path.startswith("/jobs/"):
                    self.reply_job(200, jobs.get(self.path.removeprefix("/jobs/")))
                    return
                self.reply(404, {"error": "Unknown route"})
            except AgentError as exc:
                self.reply(400, {"error": {"code": exc.code, "message": str(exc)}})
            except (ValueError, TypeError, OSError) as exc:
                self.reply(400, {"error": {"code": "INVALID_BODY", "message": str(exc)}})

        do_POST = dispatch
        do_GET = dispatch

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, name="BlenderAgentHTTP", daemon=True)
    thread.start()
    return server
