"""Loopback transport. HTTP threads never access bpy; Blender drains queued jobs.

An accepted request has one id. Poll it after a timeout; do not resubmit a mutation.
Completed job ids are retained for this bridge session (bounded, no silent eviction).
"""

import hmac
import json
import queue
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .errors import AgentError


class JobQueue:
    def __init__(self, execute, capacity=2000):
        self.execute = execute
        self.capacity = capacity
        self.pending = queue.Queue()
        self.jobs = {}
        self.lock = threading.Lock()

    def submit(self, operation, arguments, request_id=None):
        request_id = request_id or str(uuid.uuid4())
        fingerprint = json.dumps([operation, arguments], sort_keys=True, allow_nan=False)
        with self.lock:
            old = self.jobs.get(request_id)
            if old:
                if old["fingerprint"] != fingerprint:
                    raise AgentError(
                        "REQUEST_ID_CONFLICT", "Request id was already used for another operation."
                    )
                return request_id
            if len(self.jobs) >= self.capacity:
                raise AgentError(
                    "SESSION_FULL", "Job ledger is full. Reconnect the add-on to start a new session."
                )
            self.jobs[request_id] = {
                "id": request_id,
                "state": "queued",
                "operation": operation,
                "arguments": arguments,
                "fingerprint": fingerprint,
                "created": time.time(),
            }
            self.pending.put(request_id)
        return request_id

    def get(self, request_id):
        with self.lock:
            job = self.jobs.get(request_id)
            if job is None:
                raise AgentError("JOB_NOT_FOUND", "Unknown job; it may belong to a previous Blender session.")
            return {k: v for k, v in job.items() if k not in {"arguments", "fingerprint"}}

    def cancel(self, request_id):
        with self.lock:
            job = self.jobs.get(request_id)
            if job is None:
                raise AgentError("JOB_NOT_FOUND", "Unknown job.")
            if job["state"] != "queued":
                raise AgentError(
                    "NOT_CANCELLABLE", "Only queued work can be cancelled. Inspect running work."
                )
            job["state"] = "cancelled"
        return self.get(request_id)

    def drain(self):
        # One operation per tick lets Blender handle UI events between operations.
        try:
            request_id = self.pending.get_nowait()
        except queue.Empty:
            return 0.02
        with self.lock:
            job = self.jobs[request_id]
            if job["state"] == "cancelled":
                return 0.02
            job["state"] = "running"
            operation, arguments = job["operation"], job["arguments"]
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
        return 0.02


def start_http(jobs, token, port=9878):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def reply(self, status, data):
            raw = json.dumps(data, allow_nan=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            try:
                self.wfile.write(raw)
            except (BrokenPipeError, ConnectionResetError):
                pass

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
                        self.reply(202, jobs.get(job_id))
                        return
                    if self.path.startswith("/cancel/"):
                        self.reply(200, jobs.cancel(self.path.removeprefix("/cancel/")))
                        return
                if self.command == "GET" and self.path.startswith("/jobs/"):
                    self.reply(200, jobs.get(self.path.removeprefix("/jobs/")))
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
