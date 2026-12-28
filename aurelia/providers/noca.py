#!/usr/bin/env python3
"""Drive a separately installed NVIDIA NOCA CLI and optionally show its result on Aurelia.

One JSON request on stdin gives one JSON reply on stdout. The adapter never installs NOCA,
creates sandboxes or VMs, reads model keys, or pre-approves agent tools. Text that comes back
from NOCA is untrusted data and is labelled that way.

    {"operation": "health"}
    {"operation": "tasks",   "target": "smoke-main"}
    {"operation": "status",  "target": "smoke-main", "task_id": "t1"}
    {"operation": "result",  "target": "smoke-main", "task_id": "t1"}
    {"operation": "events",  "target": "smoke-main", "task_id": "t1", "limit": 50}
    {"operation": "propose", "target": "smoke-main", "task_id": "t1", "query": "..."}
    {"operation": "start",   ... same fields as propose ..., "approval": "<digest>"}
    {"operation": "stop",    "target": "smoke-main", "task_id": "t1"}

Pass ``--hud`` to also publish the reply as a read-only Wire Bus scene. A HUD failure is reported
beside the operation result and never changes whether the NOCA operation itself succeeded.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from typing import Any, BinaryIO, Optional

SUPPORTED_VERSIONS = ("0.0.1", "0.0.2")
MAX_REQUEST = 64 * 1024
MAX_REPLY = 1024 * 1024
MAX_ERROR = 64 * 1024
MAX_QUERY = 8000
READS = {"tasks": "list", "status": "status", "result": "result", "events": "events"}
FIELDS = {
    "health": set(),
    "tasks": {"target"},
    "status": {"target", "task_id"},
    "result": {"target", "task_id"},
    "events": {"target", "task_id", "limit"},
    "propose": {"target", "task_id", "query"},
    "start": {"target", "task_id", "query", "approval"},
    "stop": {"target", "task_id"},
}
OPTIONAL = {"limit"}
# NOCA sandbox names are RFC 1123 labels; its agent accepts these task identifiers.
TARGET = re.compile(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?")
TASK_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")


class ProviderError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def check(request: Any) -> str:
    if not isinstance(request, dict):
        raise ProviderError("invalid_request", "The request must be a JSON object.")
    operation = request.get("operation")
    if not isinstance(operation, str) or operation not in FIELDS:
        raise ProviderError("unknown_operation", "This operation is not offered.")
    given = set(request) - {"operation"}
    if given - FIELDS[operation] or FIELDS[operation] - OPTIONAL - given:
        raise ProviderError("invalid_request", f"{operation} takes: {sorted(FIELDS[operation])}.")
    for name, pattern in (("target", TARGET), ("task_id", TASK_ID)):
        if name in given and not (isinstance(request[name], str) and pattern.fullmatch(request[name])):
            raise ProviderError("invalid_request", f"{name} is not a valid NOCA name.")
    if "query" in given:
        query = request["query"]
        if not isinstance(query, str) or not query.strip() or len(query) > MAX_QUERY or "\0" in query:
            raise ProviderError("invalid_request", f"query must be 1 to {MAX_QUERY} characters.")
    if "limit" in given and (type(request["limit"]) is not int or not 1 <= request["limit"] <= 500):
        raise ProviderError("invalid_request", "limit must be 1 to 500.")
    return operation


def approval_digest(request: dict[str, Any]) -> str:
    """Binds an approval to the exact sandbox, task and instructions that were shown."""
    shown = ["aurelia.noca.start.v1", request["target"], request["task_id"], request["query"]]
    return hashlib.sha256(json.dumps(shown).encode()).hexdigest()


def noca_path() -> str:
    path = os.environ.get("AURELIA_NOCA_BIN") or shutil.which("noca")
    if not path or not os.path.isabs(path) or not os.path.isfile(path):
        raise ProviderError("not_installed", "NOCA is not installed. Install it yourself, or set AURELIA_NOCA_BIN.")
    return path


def _read_bounded(pipe: BinaryIO, limit: int, chunks: list[bytes], overflow: threading.Event) -> None:
    """Drain one child pipe without ever retaining more than ``limit`` bytes."""
    total = 0
    try:
        while chunk := pipe.read(64 * 1024):
            before = total
            total += len(chunk)
            if before < limit:
                chunks.append(chunk[: limit - before])
            if total > limit:
                overflow.set()
                return
    finally:
        pipe.close()


def run(path: str, *args: str, timeout: float = 60) -> str:
    try:
        process = subprocess.Popen(
            [path, *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE
        )
    except OSError as error:
        raise ProviderError("not_runnable", f"NOCA could not be run: {error.strerror}.") from None
    assert process.stdout is not None and process.stderr is not None
    stdout: list[bytes] = []
    stderr: list[bytes] = []
    stdout_overflow, stderr_overflow = threading.Event(), threading.Event()
    readers = (
        threading.Thread(target=_read_bounded, args=(process.stdout, MAX_REPLY, stdout, stdout_overflow), daemon=True),
        threading.Thread(target=_read_bounded, args=(process.stderr, MAX_ERROR, stderr, stderr_overflow), daemon=True),
    )
    for reader in readers:
        reader.start()
    deadline = time.monotonic() + timeout
    failure: Optional[ProviderError] = None
    while process.poll() is None:
        if stdout_overflow.is_set() or stderr_overflow.is_set():
            failure = ProviderError("reply_too_large", "NOCA wrote more output than Aurelia accepts.")
            process.kill()
            break
        left = deadline - time.monotonic()
        if left <= 0:
            failure = ProviderError("timeout", "NOCA did not answer in time. A task may still be running.")
            process.kill()
            break
        try:
            process.wait(timeout=min(0.05, left))
        except subprocess.TimeoutExpired:
            pass
    process.wait()
    for reader in readers:
        reader.join()
    if failure:
        raise failure
    if stdout_overflow.is_set() or stderr_overflow.is_set():
        raise ProviderError("reply_too_large", "NOCA wrote more output than Aurelia accepts.")
    out, error = b"".join(stdout), b"".join(stderr)
    if process.returncode:
        detail = error.decode("utf-8", "replace").strip()[-500:]
        raise ProviderError("noca_failed", detail or f"NOCA exited with code {process.returncode}.")
    return out.decode("utf-8", "replace")


def run_json(path: str, *args: str) -> Any:
    try:
        return json.loads(run(path, *args))
    except (ValueError, RecursionError):
        raise ProviderError("invalid_reply", "NOCA did not return valid JSON.") from None


def version(path: str) -> str:
    found = re.match(r"noca v?(\S+)", run(path, "version", timeout=20))
    return found.group(1) if found else "unknown"


def handle(request: dict[str, Any]) -> dict[str, Any]:
    operation = check(request)
    if operation == "propose":
        return {
            "approval": approval_digest(request),
            "summary": f"Let NOCA control the computer linked to sandbox {request['target']}.",
            "query": request["query"],
        }
    if operation == "start" and request["approval"] != approval_digest(request):
        raise ProviderError("approval_mismatch", "The approval does not match this sandbox, task and query.")
    path = noca_path()
    installed = version(path)
    supported = installed in SUPPORTED_VERSIONS
    if operation == "health":
        return {"version": installed, "supported": supported}
    if not supported:
        raise ProviderError("unsupported_version", f"NOCA {installed} has not been checked with this adapter.")
    target = request["target"]
    task = ["--task-id", request["task_id"]] if "task_id" in request else []
    if operation in READS:
        limit = ["--limit", str(request["limit"])] if "limit" in request else []
        return {"untrusted": True, "noca": run_json(path, "task", READS[operation], target, *task, *limit)}
    if operation == "stop":
        run(path, "task", "stop", target, *task, timeout=120)
        return {"stopped": True}
    # NOCA's Codex runtime runs without tool approval prompts, so only the native one may start.
    info = run_json(path, "--output", "json", "sandbox", "info", target)
    sandbox = info.get("sandbox") if isinstance(info, dict) else None
    if not isinstance(sandbox, dict) or sandbox.get("agent_runtime") != "native":
        raise ProviderError("runtime_refused", "Only sandboxes that NOCA reports as native can be started.")
    run(path, "task", "start", target, *task, "--query=" + request["query"], timeout=120)
    return {"started": True, "task_id": request["task_id"]}


def scene_for(request: dict[str, Any], reply: dict[str, Any]) -> dict[str, Any]:
    """Turn one operation reply into a strictly read-only, schema-checked HUD scene."""
    operation = str(reply.get("operation") or request.get("operation") or "reply")
    target = str(request.get("target") or "local")
    task_id = str(request.get("task_id") or operation)
    identity = hashlib.sha256(f"{target}\0{task_id}".encode()).hexdigest()[:16]
    ok = bool(reply.get("ok"))
    state = "failed" if not ok else "doing" if operation in ("start", "status") else "done"
    body = reply.get("data") if ok else reply.get("error")
    output = json.dumps(body, ensure_ascii=False, indent=2, sort_keys=True)
    if len(output) > 4000:
        output = output[:3985] + "\n… truncated"
    scene = {
        "type": "SCENE_SPAWN",
        "storyline_id": f"noca-{identity}",
        "phase": "CHAIN",
        "ttl_seconds": 900,
        "title": f"NVIDIA NOCA · {operation}"[:160],
        "hypothesis": "Untrusted task data reported by the separately installed NVIDIA NOCA provider.",
        "windows": [{
            "id": "noca_reply",
            "component": "steps",
            "title": f"{target} · {task_id}"[:120],
            "severity": "info" if ok else "critical",
            "version": 1,
            "payload": {"steps": [{
                "id": "noca_operation",
                "title": f"NOCA {operation}"[:160],
                "state": state,
                "output": output,
            }]},
        }],
        "briefing": {
            "headline": "NOCA reported a task update." if ok else "NOCA reported an error.",
            "voice": "off",
            "sources": [{"label": "NVIDIA NOCA (untrusted provider output)"}],
        },
    }
    from ..spatial.schema import accept

    accept(scene)
    return scene


async def publish_to_hud(request: dict[str, Any], reply: dict[str, Any]) -> dict[str, Any]:
    """Publish a reply on the local Wire Bus without granting or executing any HUD action."""
    from ..spatial.emit import send

    responses = await send([scene_for(request, reply)], client_id="nvidia-noca", wait=0.25)
    refused = next((item for item in responses if item.get("type") == "ERROR"), None)
    if refused:
        return {"shown": False, "error": str(refused.get("message") or refused.get("code") or "refused")[:500]}
    return {"shown": True}


def main(argv: Optional[list[str]] = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments not in ([], ["--hud"]):
        print("usage: aurelia-noca [--hud]", file=sys.stderr)
        return 2
    show_hud = arguments == ["--hud"]
    operation = None
    request: Any = None
    try:
        raw = sys.stdin.buffer.read(MAX_REQUEST + 1)
        if len(raw) > MAX_REQUEST:
            raise ProviderError("invalid_request", "The request is too large.")
        try:
            request = json.loads(raw)
        except (ValueError, RecursionError):
            raise ProviderError("invalid_request", "The request is not valid JSON.") from None
        operation = request.get("operation") if isinstance(request, dict) else None
        reply = {"ok": True, "operation": operation, "data": handle(request)}
    except ProviderError as error:
        reply = {"ok": False, "operation": operation, "error": {"code": error.code, "message": str(error)}}
    if show_hud and isinstance(request, dict) and isinstance(operation, str):
        try:
            reply["hud"] = asyncio.run(publish_to_hud(request, reply))
        except Exception as error:  # NOCA's answer still returns when the optional HUD is offline.
            reply["hud"] = {"shown": False, "error": str(error)[:500]}
    print(json.dumps(reply))
    return 0 if reply["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
