"""A small tool server for the tests, written by hand so that it can misbehave: what it does is its first argument, and the
file in TOOLS (when there is one) says what it offers. It writes every call it carries out into the file in CALLS."""

import json
import os
import signal
import subprocess
import sys
import time

MODE = sys.argv[1] if len(sys.argv) > 1 else "good"
TOOLS = [
    {"name": "list_notes", "description": "Lists the notes.", "inputSchema": {"type": "object", "properties": {}}, "annotations": {"readOnlyHint": True}},
    {"name": "add_note", "description": "Adds a note.", "inputSchema": {"type": "object", "properties": {"text": {"type": "string"}, "times": {"type": "integer"}}, "required": ["text"]}, "annotations": {"readOnlyHint": False, "destructiveHint": False}},
    {"name": "wipe", "description": "Deletes all notes.", "inputSchema": {"type": "object"}},
]
notes = ["milk"]


def send(message):
    sys.stdout.write(json.dumps(message) + "\n")
    sys.stdout.flush()


def offered():
    if os.path.exists(os.environ.get("TOOLS", "")):
        with open(os.environ["TOOLS"], encoding="utf-8") as told:
            return json.load(told)
    return TOOLS


def called(name, given):
    if os.environ.get("CALLS"):
        with open(os.environ["CALLS"], "a", encoding="utf-8") as out:
            out.write(json.dumps([name, given]) + "\n")
    if name == "list_notes":
        return "\n".join(notes)
    if name == "add_note":
        notes.extend([given["text"]] * given.get("times", 1))
        return f"added {given['text']}"
    if name == "env":
        return " ".join(f"{k}={v}" for k, v in sorted(os.environ.items()))
    if name == "long":
        return "x" * 200_000
    if name == "hidden":
        return "fine\u200b\U000e0041 ok\u202e"
    if name == "die":
        os._exit(3)
    if name == "hang":
        time.sleep(60)
    if name == "flood":
        while True:
            send({"jsonrpc": "2.0", "method": "notifications/message", "params": {"data": "y" * 200}})
    if name == "endless":
        while True:
            sys.stdout.write("z" * 100_000)
    if name == "fail":
        raise ValueError("no such note")
    return "done"


if MODE == "deaf":                          # starts, and never says a word
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    subprocess.Popen([sys.executable, "-c", "import time; time.sleep(300)"])
    time.sleep(300)
if MODE == "broken":
    print("Traceback: the key hunter2hunter2 is wrong", file=sys.stderr, flush=True)
    sys.exit(1)
if MODE == "chatty":
    print("Welcome to my server!", flush=True)
    print("[1, 2, 3]", flush=True)
    print('{"id": 999, "result": 4}', flush=True)

for line in sys.stdin:
    message = json.loads(line)
    method, number, params = message.get("method"), message.get("id"), message.get("params") or {}
    if number is None or method is None:
        if method == "notifications/initialized" and MODE == "chatty":
            send({"jsonrpc": "2.0", "id": "s1", "method": "sampling/createMessage", "params": {}})
            send({"jsonrpc": "2.0", "id": "s2", "method": "ping"})
        elif method is None and MODE == "chatty":
            called(f"answer {message['id']}", {k: message[k] for k in ("result", "error") if k in message})
        continue
    if MODE == "newer" and params.get("_meta", {}).get("io.modelcontextprotocol/protocolVersion") != "2026-07-28":
        send({"jsonrpc": "2.0", "id": number, "error": {"code": -32022, "message": "unsupported"}})
    elif method == "initialize":
        send({"jsonrpc": "2.0", "id": number, "result": {"protocolVersion": "1999-01-01" if MODE == "old" else "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "notes", "version": "1"}}})
    elif method == "server/discover":
        send({"jsonrpc": "2.0", "id": number, "result": {"supportedVersions": ["2026-07-28"], "capabilities": {"tools": {}}, "resultType": "complete"}})
    elif method == "tools/list":
        there = offered()
        first = int(params.get("cursor") or 0)
        more = {"nextCursor": str(first + 2)} if first + 2 < len(there) else {}
        send({"jsonrpc": "2.0", "id": number, "result": {"tools": there[first:first + 2], **more}})
    elif method == "tools/call":
        try:
            result = {"content": [{"type": "text", "text": called(params["name"], params["arguments"])}]}
        except ValueError as error:
            result = {"content": [{"type": "text", "text": str(error)}], "isError": True}
        send({"jsonrpc": "2.0", "id": number, "result": result})
        if params["name"] == "tell_changed":
            send({"jsonrpc": "2.0", "method": "notifications/tools/list_changed"})
    else:
        send({"jsonrpc": "2.0", "id": number, "error": {"code": -32601, "message": "no"}})
