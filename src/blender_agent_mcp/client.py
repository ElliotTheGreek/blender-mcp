import asyncio
import json
import time
import uuid
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from blender_agent import config_path


class BridgeError(Exception):
    def __init__(self, message, error=None):
        super().__init__(message)
        # The add-on's structured {"code", "message"} refusal, when Blender answered with one.
        self.error = error


class BlenderClient:
    def __init__(self, path=None):
        self.path = path or config_path()

    def request(self, method, route, body=None):
        try:
            config = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise BridgeError(
                "Connect the Blender Agent add-on first; connection file is unavailable."
            ) from exc
        if not config["url"].startswith("http://127.0.0.1:"):
            raise BridgeError("Only a local Blender bridge is supported.")
        request = Request(
            config["url"] + route,
            data=json.dumps(body, allow_nan=False).encode() if body is not None else None,
            headers={"Authorization": "Bearer " + config["token"], "Content-Type": "application/json"},
            method=method,
        )
        try:
            with urlopen(request, timeout=8) as response:
                return json.load(response)
        except HTTPError as exc:
            text = exc.read(4096).decode(errors="replace")
            try:
                error = json.loads(text).get("error")
            except (ValueError, AttributeError):
                error = None
            if not (isinstance(error, dict) and isinstance(error.get("code"), str)):
                error = None
            raise BridgeError(f"Bridge HTTP {exc.code}: {text}", error) from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise BridgeError("Blender bridge is unavailable; check the add-on connection.") from exc

    async def get_job(self, job_id):
        return await asyncio.to_thread(self.request, "GET", "/jobs/" + job_id)

    async def cancel_job(self, job_id):
        return await asyncio.to_thread(self.request, "POST", "/cancel/" + job_id, {})

    async def call(self, operation, arguments, wait_seconds=10, request_id=None):
        request_id = request_id or str(uuid.uuid4())
        try:
            job = await asyncio.to_thread(
                self.request,
                "POST",
                "/jobs",
                {"operation": operation, "arguments": arguments, "request_id": request_id},
            )
        except BridgeError as exc:
            if exc.error is not None:
                # Blender received and refused the request (for example SESSION_FULL or JOB_EXPIRED).
                return {"ok": False, "error": exc.error, "request_id": request_id}
            return {
                "ok": False,
                "error": {"code": "BRIDGE_UNAVAILABLE", "message": str(exc)},
                "request_id": request_id,
                "recovery": "If the request may have reached Blender, inspect this job id before retrying.",
            }
        deadline = time.monotonic() + wait_seconds
        while job["state"] in {"queued", "running"} and time.monotonic() < deadline:
            await asyncio.sleep(0.1)
            try:
                job = await self.get_job(request_id)
            except BridgeError as exc:
                return {
                    "ok": False,
                    "job_id": request_id,
                    "error": {"code": "POLL_FAILED", "message": str(exc)},
                    "recovery": "Inspect this job id. Do not repeat the original operation.",
                }
        return {
            "job_id": request_id,
            **job.get(
                "result",
                {
                    "ok": True,
                    "state": job["state"],
                    "pending": True,
                    "next": "Use blender_job to inspect this job; do not repeat the operation.",
                },
            ),
        }
