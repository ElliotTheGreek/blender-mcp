"""Persistent submissions prevent accidental repeated paid requests."""

import asyncio
import hashlib
import json
import sqlite3
import uuid
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import urlopen

from blender_agent import config_path

from .providers import providers


def database():
    folder = config_path().parent
    folder.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(folder / "generation.sqlite3")
    db.row_factory = sqlite3.Row
    db.execute(
        "CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, fingerprint TEXT, provider TEXT, kind TEXT, remote_id TEXT, state TEXT, error TEXT)"
    )
    return db


def lookup(job_id):
    with database() as db:
        row = db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
    if row is None:
        raise ValueError("Generation job was not found.")
    return dict(row)


async def describe(client, provider=None):
    installed = providers()
    if provider:
        if provider not in installed:
            raise ValueError("Unknown generation provider.")
        return {"ok": True, "data": installed[provider].describe()}
    return {"ok": True, "data": {"providers": [p.describe() for p in installed.values()]}}


async def start(client, provider, task_type, parameters, request_id):
    installed = providers()
    if provider not in installed:
        raise ValueError("Unknown provider; use generation_providers first.")
    adapter = installed[provider]
    if not adapter.configured():
        raise ValueError("Provider credentials are not configured.")
    if not request_id or len(request_id) > 128:
        raise ValueError("Supply a stable request_id for this intended generation.")
    fingerprint = hashlib.sha256(
        json.dumps([provider, task_type, parameters], sort_keys=True).encode()
    ).hexdigest()
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        old = db.execute("SELECT * FROM jobs WHERE id=?", (request_id,)).fetchone()
        if old:
            if old["fingerprint"] != fingerprint:
                raise ValueError("request_id was already used with different generation parameters.")
            return {
                "ok": True,
                "data": {
                    "job_id": request_id,
                    "remote_id": old["remote_id"],
                    "state": old["state"],
                    "error": old["error"],
                    "reused": True,
                },
            }
        db.execute(
            "INSERT INTO jobs VALUES (?,?,?,?,?,?,?)",
            (request_id, fingerprint, provider, task_type, None, "SUBMITTING", None),
        )
    try:
        remote_id = await asyncio.to_thread(adapter.start, task_type, parameters)
    except Exception as exc:  # noqa: BLE001 -- preserve uncertain submissions from arbitrary provider adapters
        # A network failure can occur after the provider accepts the paid job.
        with database() as db:
            db.execute(
                "UPDATE jobs SET state=?,error=? WHERE id=?", ("SUBMISSION_UNCERTAIN", str(exc), request_id)
            )
        return {
            "ok": False,
            "error": {"code": "SUBMISSION_UNCERTAIN", "message": str(exc)},
            "job_id": request_id,
            "recovery": "Check the provider's task history. This request id will not be submitted again automatically.",
        }
    with database() as db:
        db.execute("UPDATE jobs SET remote_id=?,state=? WHERE id=?", (remote_id, "SUBMITTED", request_id))
    return {"ok": True, "data": {"job_id": request_id, "remote_id": remote_id, "state": "SUBMITTED"}}


async def status(client, job_id):
    row = lookup(job_id)
    if not row["remote_id"]:
        return {"ok": True, "data": {"job_id": job_id, "state": row["state"], "error": row["error"]}}
    adapter = providers()[row["provider"]]
    details = await asyncio.to_thread(adapter.status, row["kind"], row["remote_id"])
    return {"ok": True, "data": {"job_id": job_id, **details}}


def download(url, target):
    if urlparse(url).scheme != "https":
        raise ValueError("Generation assets must use HTTPS.")
    # The URL comes from the selected provider's successful job, not a shell command.
    temporary = target.with_suffix(target.suffix + ".part")
    try:
        with urlopen(url, timeout=60) as response, temporary.open("wb") as output:
            size = 0
            while chunk := response.read(1024 * 1024):
                size += len(chunk)
                if size > 512 * 1024 * 1024:
                    raise ValueError("Generated asset exceeds the 512 MB download limit.")
                output.write(chunk)
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)


async def fetch(client, job_id, import_model=False):
    response = await status(client, job_id)
    data = response["data"]
    if data.get("status") != "SUCCEEDED":
        raise ValueError("Wait for a successful generation before fetching its asset.")
    folder = config_path().parent / "generated" / hashlib.sha256(job_id.encode()).hexdigest()[:24]
    folder.mkdir(parents=True, exist_ok=True)
    model = data.get("models", {}).get("glb")
    if model:
        path = folder / "model.glb"
        if not path.exists():
            await asyncio.to_thread(download, model, path)
        if import_model:
            result = await client.call(
                "asset_import",
                {"path": str(path)},
                request_id=str(uuid.uuid5(uuid.NAMESPACE_URL, job_id + ":import")),
            )
            result["generation_job_id"] = job_id
            return result
        return {"ok": True, "data": {"path": str(path), "format": "glb"}}
    images = data.get("images", [])
    if import_model:
        raise ValueError(
            "This job produced images. Start image_to_model using its remote_id as input_task_id first."
        )
    files = []
    for i, url in enumerate(images):
        suffix = Path(urlparse(url).path).suffix.lower()
        if suffix not in {".png", ".jpg", ".jpeg", ".webp"}:
            raise ValueError("Provider returned an unsupported image format.")
        path = folder / f"image-{i}{suffix}"
        if not path.exists():
            await asyncio.to_thread(download, url, path)
        files.append(str(path))
    return {"ok": True, "data": {"files": files}}
