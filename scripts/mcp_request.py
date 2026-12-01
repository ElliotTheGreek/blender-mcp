"""Run an explicit JSON manifest through the real MCP stdio server, never bpy.

Manifest: {learn: [domain,...], operations: [{operation,arguments},...]}
Outputs a durable request/result journal. Refuses to overwrite a prior journal;
inspect jobs/results before resuming a partially completed manifest.
"""

import argparse
import asyncio
import json
import sys
import uuid
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--print-results", action="store_true")
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text(encoding="utf-8-sig"))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump({"manifest": str(args.manifest), "requests": []}, stream)
    journal = {"manifest": str(args.manifest), "requests": []}

    def save():
        args.output.write_text(json.dumps(journal, indent=2), encoding="utf-8")

    async with (
        stdio_client(
            StdioServerParameters(command=sys.executable, args=["-m", "blender_agent_mcp.server"])
        ) as (reader, writer),
        ClientSession(reader, writer) as session,
    ):
        await session.initialize()
        for domain in dict.fromkeys(["start", *manifest.get("learn", [])]):
            response = await session.call_tool("blender_learn", {"topic": domain})
            if response.isError:
                raise RuntimeError(response.content[0].text)
        for index, step in enumerate(manifest["operations"]):
            request = {**step, "request_id": str(uuid.uuid4())}
            entry = {"index": index, "request": request}
            journal["requests"].append(entry)
            save()
            result = await session.call_tool("blender_call", request)
            payload = result.structuredContent or json.loads(result.content[0].text)
            entry["response"] = payload
            save()
            while payload.get("pending") or payload.get("state") in {"queued", "running"}:
                await asyncio.sleep(0.25)
                result = await session.call_tool("blender_job", {"job_id": request["request_id"]})
                payload = result.structuredContent or json.loads(result.content[0].text)
                entry["response"] = payload
                save()
            if args.print_results:
                print(
                    json.dumps({"index": index, "operation": step["operation"], "response": payload}),
                    flush=True,
                )
            else:
                print(
                    json.dumps(
                        {
                            "index": index,
                            "operation": step["operation"],
                            "ok": payload.get("ok"),
                            "complete": payload.get("data", {}).get("complete"),
                            "job_id": payload.get("job_id"),
                        }
                    ),
                    flush=True,
                )
            if not payload.get("ok") or (
                step["operation"] == "operation_batch" and payload.get("data", {}).get("complete") is False
            ):
                raise RuntimeError(
                    "Operation failed or batch partially completed; inspect journal: " + str(args.output)
                )


if __name__ == "__main__":
    asyncio.run(main())
