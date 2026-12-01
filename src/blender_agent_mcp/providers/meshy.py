"""Meshy adapter based on its public API; no credentials or selected model embedded."""

import json
import os
from typing import ClassVar
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen


class Meshy:
    name = "meshy"
    operations: ClassVar[dict] = {
        "text_to_model": {
            "path": "/openapi/v2/text-to-3d",
            "required": ["prompt"],
            "fixed": {"mode": "preview"},
        },
        "refine_model": {
            "path": "/openapi/v2/text-to-3d",
            "required": ["preview_task_id"],
            "fixed": {"mode": "refine"},
        },
        "image_to_model": {"path": "/openapi/v1/image-to-3d", "required_any": ["image_url", "input_task_id"]},
        "text_to_image": {"path": "/openapi/v1/text-to-image", "required": ["prompt", "ai_model"]},
    }

    def configured(self):
        return bool(os.environ.get("MESHY_API_KEY"))

    def describe(self):
        return {
            "name": self.name,
            "configured": self.configured(),
            "credential_env": "MESHY_API_KEY",
            "tasks": self.operations,
            "documentation": "https://docs.meshy.ai/en/api",
            "billing": "Starting a generation can spend provider credits. Status calls do not create new generations.",
            "parameters": "Provider parameters are supplied as data. Select a currently available model explicitly when required.",
        }

    def request(self, path, payload=None):
        key = os.environ.get("MESHY_API_KEY")
        if not key:
            raise ValueError("Set MESHY_API_KEY in the MCP server's environment to use Meshy.")
        request = Request(
            "https://api.meshy.ai" + path,
            data=json.dumps(payload).encode() if payload is not None else None,
            headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
        )
        try:
            with urlopen(request, timeout=60) as response:
                return json.load(response)
        except HTTPError as exc:
            raise ValueError(f"Meshy HTTP {exc.code}: {exc.read(2048).decode(errors='replace')}") from exc

    def start(self, task_type, parameters):
        if task_type not in self.operations:
            raise ValueError("Unsupported provider task type.")
        spec = self.operations[task_type]
        if any(not parameters.get(k) for k in spec.get("required", [])):
            raise ValueError("Missing provider parameter: " + ", ".join(spec.get("required", [])))
        if spec.get("required_any") and not any(parameters.get(k) for k in spec["required_any"]):
            raise ValueError("Supply one of " + ", ".join(spec["required_any"]))
        payload = {**parameters, **spec.get("fixed", {})}
        return self.request(spec["path"], payload)["result"]

    def status(self, task_type, remote_id):
        response = self.request(self.operations[task_type]["path"] + "/" + quote(remote_id, safe=""))
        return {
            "remote_id": remote_id,
            "status": response["status"],
            "progress": response.get("progress"),
            "models": response.get("model_urls", {}),
            "images": response.get("image_urls", []),
            "error": response.get("task_error"),
        }


ADAPTER = Meshy()
