"""Takes a question to Consilium, and brings its answer back.

Aurelia is where things are seen and done; Consilium is the room where they are discussed. What
goes there is what the person approved, word for word, as the envelopes of ``wire/v1``: a request,
the person's decision, and then the delivery. What comes back is only ever information and
proposals. A proposal that would change anything goes through the same approval as any action.

The envelopes are left in a folder on this computer that Consilium reads:

    <data folder>/consilium/outbox    <message id>.json, from Aurelia
    <data folder>/consilium/inbox     results, for Aurelia

Each envelope lasts at most two minutes, as the contract says, and is deleted once it is stale.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Optional

from ..sense.privacy import redact

log = logging.getLogger("aurelia.consilium")
LIFE = timedelta(seconds=110)
MAX_RESULT_BYTES = 1_000_000
SCOPE = "READ_WINDOW"


def canonical(value: Any) -> bytes:
    """RFC 8785 for what is sent here: text, whole numbers, lists and objects."""
    def check(item: Any) -> None:
        if isinstance(item, float):
            raise ValueError("Numbers with a fraction are sent as text.")
        for inner in item.values() if isinstance(item, dict) else item if isinstance(item, list) else ():
            check(inner)
    check(value)

    def ordered(item: Any) -> Any:
        if isinstance(item, dict):  # by UTF-16 code units, as the RFC orders them
            return {key: ordered(item[key]) for key in sorted(item, key=lambda k: k.encode("utf-16-be", "surrogatepass"))}
        return [ordered(inner) for inner in item] if isinstance(item, list) else item

    return json.dumps(ordered(value), ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _stamp(at: datetime) -> str:
    return at.strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass(frozen=True)
class Answer:
    question: str
    summary: str
    cards: list[dict]
    proposals: list[dict]
    partial: bool


class Consilium:
    """``ask_person(question, whole_text)`` shows exactly what would be shared and gives True or
    False. ``answered`` is called with an ``Answer`` when a result arrives."""

    def __init__(self, folder: Path, *, ask_person: Callable[[str, str], bool], now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)) -> None:
        self.outbox, self.inbox = folder / "outbox", folder / "inbox"
        self._ask, self._now = ask_person, now
        self._sent: dict[str, dict] = {}         # by grant, what each result must match
        self._lock = threading.Lock()

    def _write(self, envelope: dict) -> None:
        self.outbox.mkdir(parents=True, exist_ok=True, mode=0o700)
        draft = self.outbox / f".{envelope['message_id']}.part"
        handle = os.open(draft, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            json.dump(envelope, out, ensure_ascii=False)
        os.replace(draft, self.outbox / f"{envelope['message_id']}.json")

    def consult(self, question: str, context: str = "", source_app: str = "Aurelia") -> tuple[bool, str]:
        """Blocks while the person decides, so call it off the drawing thread."""
        question, context = redact(question.strip()), redact(context.strip())
        captured = self._now()
        content = {"schema_id": "aurelia.context.question.v1", "untrusted": True, "data": {"question": question, "context": context}}
        raw = canonical(content)
        digest, revision = hashlib.sha256(raw).hexdigest(), 1
        context_id, correlation = str(uuid.uuid4()), str(uuid.uuid4())

        def envelope(kind: str, source: str, to: str, payload: dict, cause: Optional[str] = None) -> dict:
            at = self._now()
            whole = {"wire_version": "1.0", "message_id": str(uuid.uuid4()), "message_type": f"aurelia.{kind}", "correlation_id": correlation}
            if cause:
                whole["causation_id"] = cause
            return whole | {"source": {"client_id": source, "instance_id": "local"}, "destination": {"client_id": to, "instance_id": "local"},
                            "sent_at": _stamp(at), "expires_at": _stamp(at + LIFE), "idempotency_key": f"{kind.replace('.', '-')}:{context_id}:r{revision}", "payload": payload}

        same = {"context_id": context_id, "context_revision": revision}
        request = envelope("context.share.request", "aurelia-hud", "aurelia-approval", {
            **same, "captured_at": _stamp(captured), "context_sha256": digest, "classification": "private", "provider_id": "consilium",
            "requested_scopes": [SCOPE], "purpose": f"Discuss: {question}"[:240],
            "descriptor": {"source_app": source_app[:120] or "Aurelia", "content_kind": "selection", "byte_length": len(raw), "summary": question[:160]}})
        shown = question + (f"\n\nWith this context:\n{context}" if context else "")
        if not self._ask(question, shown):
            return False, "The person did not want to share that with Consilium."
        # The person may have taken longer than an envelope lives; the decision counts from now.
        decided = self._now()
        grant = str(uuid.uuid4())
        decision = envelope("context.share.decision", "aurelia-approval", "aurelia-wire", {
            "request_message_id": request["message_id"], **same, "context_sha256": digest, "provider_id": "consilium", "decision": "approved",
            "decided_at": _stamp(decided), "decided_by": "human", "grant_id": grant, "approved_scopes": [SCOPE], "valid_until": _stamp(decided + LIFE)}, request["message_id"])
        delivery = envelope("context.share.delivery", "aurelia-wire", "consilium", {
            "request_message_id": request["message_id"], "grant_id": grant, **same, "captured_at": _stamp(captured), "context_sha256": digest,
            "provider_id": "consilium", "content": content}, decision["message_id"])
        with self._lock:
            self._sent[grant] = {"request_message_id": request["message_id"], "delivery": delivery["message_id"], "correlation_id": correlation, **same,
                                 "context_sha256": digest, "question": question}
        try:
            self._write(delivery)
        except OSError as error:
            return False, f"It could not be handed over: {error}."
        return True, "It is with Consilium now. The answer will come up on the HUD when it is ready."

    def tidy(self) -> None:
        """Takes away what Consilium did not collect in time: approved content does not lie around."""
        for path in self.outbox.glob("*.json") if self.outbox.is_dir() else ():
            try:
                if datetime.fromisoformat(json.loads(path.read_text(encoding="utf-8"))["expires_at"].replace("Z", "+00:00")) < self._now():
                    path.unlink()
            except (OSError, ValueError, KeyError):
                continue

    def collect(self) -> list[Answer]:
        """Answers that arrived. Each must belong to something the person approved, to the letter."""
        out = []
        for path in sorted(self.inbox.glob("*.json")) if self.inbox.is_dir() else ():
            try:
                if path.is_symlink() or path.stat().st_size > MAX_RESULT_BYTES:
                    raise ValueError("it is not a plain, small file")
                out.append(self._accept(json.loads(path.read_text(encoding="utf-8"))))
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
                log.warning("A result from Consilium was not accepted: %s", error)
            try:
                path.unlink()
            except OSError:
                pass
        return out

    def _accept(self, message: dict) -> Answer:
        payload = message["payload"]
        with self._lock:
            sent = self._sent.get(payload["grant_id"])
        if message["message_type"] != "aurelia.context.result" or message["source"]["client_id"] != "consilium" or sent is None:
            raise ValueError("it answers nothing that was asked")
        if message["correlation_id"] != sent["correlation_id"] or message["causation_id"] != sent["delivery"]:
            raise ValueError("it belongs to another exchange")
        if any(payload[name] != sent[name] for name in ("request_message_id", "context_id", "context_revision", "context_sha256")):
            raise ValueError("it is about something else than what was shared")
        if datetime.fromisoformat(message["expires_at"].replace("Z", "+00:00")) < self._now():
            raise ValueError("it is out of date")
        result = payload["result"]
        if result["schema_id"] != "aurelia.result.cards.v1" or not isinstance(result["summary"], str):
            raise ValueError("its result is of an unknown kind")
        cards = [{"title": str(card["title"])[:160], "kind": str(card["kind"]), "data": card["data"]} for card in result["cards"][:32] if isinstance(card["data"], dict)]
        proposals = [{"title": str(p["title"])[:160], "command": p["command"], "parameters": p["parameters"]} for p in (result.get("proposals") or [])[:32]
                     if re.fullmatch(r"hud\.[a-z][a-z0-9]*(\.[a-z][a-z0-9]*)+", p["command"])]
        if payload["status"] == "complete":
            with self._lock:
                self._sent.pop(payload["grant_id"], None)
        return Answer(sent["question"], result["summary"][:4000], cards, proposals, payload["status"] != "complete")
