"""Send a scene to the HUD from a script or another program.

    python -m aurelia.spatial.emit scene.json                 one message, or a list of them
    python -m aurelia.spatial.emit scene.json --wait 30       stay and print what comes back
    some-tool | python -m aurelia.spatial.emit -              read from standard input

Every message is checked against the contract before it is sent, so a mistake is reported here
with its reason rather than refused by the bus. ``send`` is the same thing for Python code.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from typing import Any, Iterable, Optional

from .schema import PROVIDER_SENDS, SceneError, accept
from .widget_call import CallError, from_outside, is_call, read
from .wire_bus import BusRefused, open_peer


async def send(messages: Iterable[dict[str, Any]], *, client_id: str = "aurelia-script", wait: float = 0.0,
               url: Optional[str] = None, token: Optional[str] = None) -> list[dict[str, Any]]:
    """Checks and sends ``messages`` in order. Returns what the bus and the HUD sent back
    within ``wait`` seconds (clicks, focus, refusals). Raises ``SceneError`` or ``BusRefused``."""
    checked = []
    for message in messages:
        if is_call(message):
            if read(message).action == "spawn_widget":      # what changes one that is up is checked against it by the bus
                from_outside(message, client_id)
            checked.append(message)
            continue
        if not isinstance(message, dict) or message.get("type") not in PROVIDER_SENDS:
            raise SceneError(f"A provider sends {', '.join(sorted(PROVIDER_SENDS))}.")
        checked.append(message)
        if message["type"] == "SCENE_SPAWN" and not any(m.get("storyline_id") == message.get("storyline_id") for m in checked[:-1]):
            accept(message)  # a first spawn must stand alone; a later one is checked against the storyline by the bus
    peer = await open_peer("provider", client_id, url=url, token=token)
    replies: list[dict[str, Any]] = []
    try:
        for message in checked:
            await peer.send(message)
        deadline = asyncio.get_running_loop().time() + max(wait, 0.25)
        while (left := deadline - asyncio.get_running_loop().time()) > 0:
            try:
                reply = await peer.receive(left)
                if reply.get("type") != "PRESENCE":  # that a HUD came or went answers nothing that was sent
                    replies.append(reply)
            except asyncio.TimeoutError:
                break
    finally:
        await peer.close()
    return replies


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m aurelia.spatial.emit", description="Send scene messages to the Aurelia HUD.")
    parser.add_argument("file", help="a JSON file holding one message or a list of them; - for standard input")
    parser.add_argument("--wait", type=float, default=0.0, metavar="SECONDS", help="stay connected and print what comes back")
    parser.add_argument("--client-id", default="aurelia-script", help="the name this sender is shown under")
    options = parser.parse_args(argv)
    try:
        text = sys.stdin.read() if options.file == "-" else open(options.file, encoding="utf-8").read()
        loaded = json.loads(text)
    except (OSError, ValueError) as error:
        print(f"Could not read {options.file}: {error}", file=sys.stderr)
        return 2
    try:
        replies = asyncio.run(send(loaded if isinstance(loaded, list) else [loaded], client_id=options.client_id, wait=options.wait))
    except (SceneError, CallError) as error:
        print(f"Not sent: {error}", file=sys.stderr)
        return 2
    except BusRefused as error:
        print(f"Not sent: {error}", file=sys.stderr)
        return 3
    refused = False
    for reply in replies:
        print(json.dumps(reply, ensure_ascii=False))
        refused = refused or reply.get("type") == "ERROR"
    return 1 if refused else 0


if __name__ == "__main__":
    sys.exit(main())
