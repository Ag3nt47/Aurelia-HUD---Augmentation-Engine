#!/usr/bin/env python3
"""Drive a separately installed NVIDIA NOCA CLI for Aurelia.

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
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys

SUPPORTED_VERSIONS = ("0.0.1", "0.0.2")
MAX_REQUEST = 64 * 1024
MAX_REPLY = 1024 * 1024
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
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def check(request):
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


def approval_digest(request):
    """Binds an approval to the exact sandbox, task and instructions that were shown."""
    shown = ["aurelia.noca.start.v1", request["target"], request["task_id"], request["query"]]
    return hashlib.sha256(json.dumps(shown).encode()).hexdigest()


def noca_path():
    path = os.environ.get("AURELIA_NOCA_BIN") or shutil.which("noca")
    if not path or not os.path.isabs(path) or not os.path.isfile(path):
        raise ProviderError("not_installed", "NOCA is not installed. Install it yourself, or set AURELIA_NOCA_BIN.")
    return path


def run(path, *args, timeout=60):
    try:
        done = subprocess.run([path, *args], stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise ProviderError("timeout", "NOCA did not answer in time. A task may still be running.") from None
    except OSError as error:
        raise ProviderError("not_runnable", f"NOCA could not be run: {error.strerror}.") from None
    if done.returncode:
        detail = done.stderr.decode("utf-8", "replace").strip()[-500:]
        raise ProviderError("noca_failed", detail or f"NOCA exited with code {done.returncode}.")
    if len(done.stdout) > MAX_REPLY:
        raise ProviderError("reply_too_large", "NOCA's reply was too large.")
    return done.stdout.decode("utf-8", "replace")


def run_json(path, *args):
    try:
        return json.loads(run(path, *args))
    except (ValueError, RecursionError):
        raise ProviderError("invalid_reply", "NOCA did not return valid JSON.") from None


def version(path):
    found = re.match(r"noca v?(\S+)", run(path, "version", timeout=20))
    return found.group(1) if found else "unknown"


def handle(request):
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


def main():
    operation = None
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
    print(json.dumps(reply))
    return 0 if reply["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
