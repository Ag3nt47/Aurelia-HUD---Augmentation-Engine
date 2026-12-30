"""The models Aurelia can think with. Any of them, or none.

- **Claude**, through Anthropic's SDK, sees the screen and uses tools best.
- **Any OpenAI-compatible server**: Ollama or LM Studio on this computer, or a service elsewhere.
  On a GTX 1060 a 4B model at 4 bits answers from the video card, and nothing leaves the computer.
- **None**: the reticle, the braid, briefings and your own commands to the HUD work all the same.

A brain proposes. It is handed no key, no password and no way to act: only words, pictures of the
screen that have been through the privacy rules, and tools whose every use is checked.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from ..sense.profile import Profile
from . import fetch

log = logging.getLogger("aurelia.mind")
CLAUDE_MODEL = "claude-opus-5-6"
OLLAMA = "http://127.0.0.1:11434/v1"
KEEP = "10m"       # how long Ollama keeps the model in memory after it was used
WARM_S = 300.0     # used this recently, it is still there
SILENT_S = 90.0    # a service elsewhere that sends nothing for this long is taken for dead
SEES = r"vl|vision|llava|moondream|gemma3|minicpm"     # the names of models that take pictures


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    schema: dict


@dataclass(frozen=True)
class Call:
    id: str
    name: str
    args: Any
    #: What is wrong with the arguments as sent. A call with this set is answered, never run.
    broken: str = ""


@dataclass(frozen=True)
class Result:
    id: str
    text: str
    jpeg: Optional[bytes] = None
    failed: bool = False


@dataclass
class Reply:
    text: str = ""
    calls: list[Call] = field(default_factory=list)
    #: end, tools, cut (too long), refused, stopped (by the person), again (carry on as is)
    why: str = "end"
    note: str = ""


class BrainError(Exception):
    """In words for the person: what went wrong and what they can do. ``why`` says what may pass by itself: ``line`` (not
    reached), ``busy`` (asked too often; ``wait`` is what the service asks for, in seconds), ``down`` (its own fault), ``held``
    (the person works offline). Empty is what only the person can put right."""

    def __init__(self, words: str, why: str = "", wait: float = 0.0) -> None:
        super().__init__(words)
        self.why, self.wait = why, wait


def _wait(headers: Any) -> float:
    """How long a service asks to be left alone. It may name a date instead, which is as good as nothing said."""
    said = str((headers or {}).get("retry-after") or "")
    return min(float(said), 3600.0) if re.fullmatch(r"\d+(?:\.\d+)?", said) else 0.0


def _held(name: str) -> None:
    """While the person works offline nothing goes to a model elsewhere, whoever asks."""
    if fetch.held:
        raise BrainError(f"I am working offline, so I do not ask {name}. Say go back online first.", "held")


class Brain:
    """One conversation. ``say`` and ``answer`` add to it; ``think`` lets the model go on.

    ``on_text(piece, kind)`` is called as words arrive; kind is ``say`` for the reply itself and
    ``note`` for a short word on what is being done between steps. ``on_input(call, tool, piece)``,
    where one is set, is called with the input of a tool while the model still writes it."""

    name = "none"
    local = True
    sees = False
    address = ""        # where it is asked; empty for one that needs no line
    on_input: Optional[Callable[[str, str, str], None]] = None

    def reset(self) -> None:
        raise NotImplementedError

    def say(self, text: str, jpeg: Optional[bytes] = None) -> None:
        raise NotImplementedError

    def answer(self, results: list[Result]) -> None:
        raise NotImplementedError

    def think(self, on_text: Callable[[str, str], None], stop: threading.Event) -> Reply:
        raise NotImplementedError

    def warm(self) -> None:
        """Something will be asked soon: whatever can be made ready now shortens the wait. May take a while."""

    def release(self) -> None:
        """Gives back what it holds of this computer, such as the graphics card's memory."""

    def hurry(self, on: bool) -> None:
        """Another stands ready, so a failure is told at once instead of being tried again in silence."""

    def exchange(self, gone: Callable[[str], bool], new: list[Tool]) -> None:
        """Other tools in the middle of a talk, which goes on: those whose names ``gone`` is true for go, and ``new`` ones come."""

    def aside(self, system: str) -> Optional["Brain"]:
        """Another conversation with the same model, without tools, for work in the background. None where that costs money or cannot be had."""
        return None


class ClaudeBrain(Brain):
    """Claude through the Messages API. The history is only ever added to, which keeps the prompt
    cache warm and Claude's own thinking valid from step to step."""

    name, local, sees = "Claude", False, True
    BETAS = ["server-side-fallback-2026-07-01", "compact-2026-01-12", "thinking-display-updates-2026-08-18"]

    def __init__(self, system: str, tools: list[Tool], *, model: str = CLAUDE_MODEL, effort: str = "medium", client: Any = None) -> None:
        if client is None:
            try:
                import anthropic
            except ImportError:
                raise BrainError("Thinking with Claude needs one more package: pip install \"aurelia-hud[assistant]\".") from None
            client = anthropic.Anthropic()
        self._client = self._calm = client
        self.model, self.effort = model, effort
        self.address = str(getattr(client, "base_url", "") or "")
        self._system = system
        self._tools = self._written(tools)
        self.messages: list[dict] = []

    @staticmethod
    def _written(tools: list[Tool]) -> list[dict]:
        return [{"name": t.name, "description": t.description, "input_schema": t.schema, "eager_input_streaming": True} for t in tools]

    def exchange(self, gone: Callable[[str], bool], new: list[Tool]) -> None:
        self._tools = [t for t in self._tools if not gone(t["name"])] + self._written(new)

    def reset(self) -> None:
        self.messages = []

    def hurry(self, on: bool) -> None:
        import anthropic
        self._client = self._calm.with_options(max_retries=0, timeout=anthropic.Timeout(SILENT_S, connect=5)) if on else self._calm

    @staticmethod
    def _image(jpeg: bytes) -> dict:
        return {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": base64.b64encode(jpeg).decode("ascii")}}

    def say(self, text: str, jpeg: Optional[bytes] = None) -> None:
        self.messages.append({"role": "user", "content": ([self._image(jpeg)] if jpeg else []) + [{"type": "text", "text": text}]})

    def answer(self, results: list[Result]) -> None:
        content = []
        for result in results:
            inner = ([self._image(result.jpeg)] if result.jpeg else []) + [{"type": "text", "text": result.text or "Done."}]
            content.append({"type": "tool_result", "tool_use_id": result.id, "content": inner, "is_error": result.failed})
        self.messages.append({"role": "user", "content": content})

    def think(self, on_text: Callable[[str, str], None], stop: threading.Event) -> Reply:
        import anthropic
        _held(self.name)
        call: Optional[tuple[str, str]] = None
        try:
            with self._client.beta.messages.stream(
                    model=self.model, max_tokens=16000, system=self._system, tools=self._tools, messages=self.messages, betas=self.BETAS, fallbacks="default",
                    thinking={"type": "adaptive", "display": "updates"}, output_config={"effort": self.effort}, cache_control={"type": "ephemeral"},
                    context_management={"edits": [{"type": "compact_20260112"}]}) as stream:
                for event in stream:
                    if stop.is_set():
                        # What was not finished is not kept: the history holds whole replies only.
                        return Reply(why="stopped")
                    if event.type == "content_block_start":
                        call = (event.content_block.id, event.content_block.name) if event.content_block.type == "tool_use" else None
                    elif event.type == "content_block_delta":
                        if event.delta.type == "input_json_delta":
                            if call and self.on_input:
                                self.on_input(*call, event.delta.partial_json)
                        elif event.delta.type == "text_delta":
                            on_text(event.delta.text, "say")
                        elif event.delta.type == "thinking_delta" and event.delta.thinking:
                            on_text(event.delta.thinking, "note")
                    elif event.type == "content_block_stop":
                        on_text("", "end")
                message = stream.get_final_message()
        except ValueError as error:  # a tool's input that was not JSON at all; the reply is lost
            log.info("A reply could not be read: %s", error)
            return Reply(why="again")
        except anthropic.AuthenticationError:
            raise BrainError("Claude did not accept the sign-in. Set ANTHROPIC_API_KEY, or sign in with the ant tool, and try again.") from None
        except anthropic.RateLimitError as error:
            raise BrainError("Claude is answering too many requests for this account right now. Try again in a minute.", "busy", _wait(error.response.headers)) from None
        except anthropic.APIConnectionError:
            raise BrainError("Claude cannot be reached. Check the internet connection.", "line") from None
        except anthropic.APIStatusError as error:
            raise BrainError(f"Claude could not answer ({error.status_code}): {_reason(error)}", _passing(error), _wait(error.response.headers)) from None
        except TypeError as error:
            if "auth" in str(error).lower():
                raise BrainError("No sign-in for Claude was found. Set ANTHROPIC_API_KEY, or sign in with the ant tool.") from None
            raise
        except Exception as error:      # the line went in the middle of a reply: the package lets that through as its own library says it
            if isinstance(error, OSError) or type(error).__module__.partition(".")[0] in ("httpx", "httpx2", "httpcore"):
                raise BrainError("Claude stopped answering in the middle. Check the internet connection.", "line") from None
            raise
        text = "".join(block.text for block in message.content if block.type == "text")
        if message.stop_reason in ("refusal", "schema_enforcement_failed"):
            return Reply(text, why="refused" if message.stop_reason == "refusal" else "again")
        if message.content:
            self.messages.append({"role": "assistant", "content": message.content})
        calls = [Call(block.id, block.name, block.input) for block in message.content if block.type == "tool_use"]
        if message.stop_reason == "tool_use":
            return Reply(text, calls, "tools")
        if calls:  # cut off in the middle of asking for one: each is answered, none is run
            return Reply(text, [Call(c.id, c.name, c.args, "It was cut off before it was complete. Send it again, shorter.") for c in calls], "tools")
        return Reply(text, why={"max_tokens": "cut", "pause_turn": "again"}.get(message.stop_reason, "end"))


def _passing(error: Any) -> str:
    """Whether a refusal is the service's own trouble. One that breaks off a reply comes with the number 200, and says so in its text."""
    body = getattr(error, "body", None)
    inner = body.get("error") if isinstance(body, dict) else None
    kind = str(inner.get("type", "")) if isinstance(inner, dict) else ""
    if kind == "rate_limit_error":
        return "busy"
    return "down" if error.status_code >= 500 or error.status_code == 408 or kind in ("overloaded_error", "api_error", "timeout_error") else ""


def _reason(error: Any) -> str:
    body = getattr(error, "body", None)
    inner = body.get("error") if isinstance(body, dict) else None
    return str(inner.get("message") if isinstance(inner, dict) else error)[:300]


class OpenBrain(Brain):
    """Any server that speaks the OpenAI chat format, Ollama above all."""

    def __init__(self, system: str, tools: list[Tool], *, model: str, base_url: str = OLLAMA, key: str = "", sees: bool = False, context_tokens: int = 8192,
                 client: Any = None) -> None:
        import httpx
        host = httpx.URL(base_url).host
        self.local = host in ("127.0.0.1", "localhost", "::1")
        if not self.local and not base_url.startswith("https://"):
            raise BrainError("A model on another computer is only reached over https.")
        self.name, self.model, self.sees, self.context_tokens = f"{model} on this computer" if self.local else f"{model} at {host}", model, sees, context_tokens
        self.address = base_url
        self._base, self._ollama = base_url, base_url.rstrip("/").endswith(":11434/v1")
        # A server on this computer is never reached through a proxy meant for the internet.
        self._client = client or httpx.Client(timeout=httpx.Timeout(300, connect=5), trust_env=not self.local, headers={"Authorization": f"Bearer {key}"} if key else {})
        # Ollama's own address, not its OpenAI-style one: only there does it take the size of the
        # conversation, without which it silently forgets the start of it on a small card.
        self._url = base_url.rstrip("/").removesuffix("/v1") + "/api/chat" if self._ollama else base_url.rstrip("/") + "/chat/completions"
        self._system = {"role": "system", "content": system}
        self._tools = self._written(tools)
        self.messages: list[dict] = []
        self._used = -1e9

    @staticmethod
    def _written(tools: list[Tool]) -> list[dict]:
        return [{"type": "function", "function": {"name": t.name, "description": t.description, "parameters": t.schema}} for t in tools]

    def exchange(self, gone: Callable[[str], bool], new: list[Tool]) -> None:
        self._tools = [t for t in self._tools if not gone(t["function"]["name"])] + self._written(new)

    def reset(self) -> None:
        self.messages = []

    def hurry(self, on: bool) -> None:
        import httpx
        if not self.local:              # one on this computer may take minutes to load, and is no less alive
            self._client.timeout = httpx.Timeout(SILENT_S if on else 300, connect=5)

    def said(self, text: str) -> None:
        """What was answered before this model took over."""
        self.messages.append({"role": "assistant", "content": text})

    def aside(self, system: str) -> Optional[Brain]:
        # The same size of conversation, or Ollama would load the model a second time.
        return OpenBrain(system, [], model=self.model, base_url=self._base, context_tokens=self.context_tokens, client=self._client) if self.local else None

    def _ollama_body(self, messages: list[dict], most: int) -> dict[str, Any]:
        # The size of the conversation is the same each time: another one makes Ollama load the model anew.
        return {"model": self.model, "messages": [_for_ollama(message) for message in messages], "tools": self._tools, "keep_alive": KEEP,
                "options": {"num_ctx": self.context_tokens, "num_predict": most}, "think": False}

    def warm(self) -> None:
        """Has Ollama load the model and read the instructions, the slow part of a first answer on a
        small card. It keeps both, so the question that follows only adds to them."""
        if not self._ollama or time.monotonic() - self._used < WARM_S:
            return
        self._used = time.monotonic()
        self._quietly({**self._ollama_body([*self._fitting(), {"role": "user", "content": "Ready?"}], 1), "stream": False})

    def release(self) -> None:
        if self._ollama and time.monotonic() - self._used < WARM_S * 2:
            self._used = -1e9
            self._quietly({"model": self.model, "messages": [], "keep_alive": 0, "stream": False})

    def _quietly(self, body: dict) -> None:
        import httpx
        try:
            self._client.post(self._url, json=body)
        except httpx.HTTPError as error:
            log.info("The model could not be made ready or put away: %s", error)

    def _content(self, text: str, jpeg: Optional[bytes]) -> Any:
        if not jpeg or not self.sees:
            return text
        return [{"type": "text", "text": text}, {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(jpeg).decode("ascii")}}]

    def say(self, text: str, jpeg: Optional[bytes] = None) -> None:
        self.messages.append({"role": "user", "content": self._content(text, jpeg)})

    def answer(self, results: list[Result]) -> None:
        for result in results:
            self.messages.append({"role": "tool", "tool_call_id": result.id, "content": ("Failed: " if result.failed else "") + (result.text or "Done.")})
        seen = next((r for r in reversed(results) if r.jpeg), None)
        if seen and self.sees:
            self.messages.append({"role": "user", "content": self._content("The picture that goes with the last result.", seen.jpeg)})

    def _fitting(self) -> list[dict]:
        """As much of the recent conversation as the model has room for, starting at something the
        person said. Only the newest picture is kept: each costs as much as pages of text."""
        room = int((self.context_tokens - 1200) * 3.2) - len(json.dumps(self._tools)) - len(self._system["content"])
        out, pictures = [], 0
        for message in reversed(self.messages):
            content = message.get("content")
            if isinstance(content, list):
                pictures += 1
                size = 3000 + len(content[0]["text"])
                if pictures > 1:
                    message = {**message, "content": content[0]["text"] + " (picture left out)"}
                    size = len(content[0]["text"])
            else:
                size = len(content or "") + len(json.dumps(message.get("tool_calls") or ""))
            if out and size > room:
                break
            room -= size
            out.append(message)
        out.reverse()
        while len(out) > 1 and out[0]["role"] in ("tool", "assistant"):
            out.pop(0)
        return [self._system, *out]

    def think(self, on_text: Callable[[str, str], None], stop: threading.Event) -> Reply:
        import httpx
        if not self.local:
            _held(self.name)
        body: dict[str, Any] = {"model": self.model, "messages": self._fitting()}
        if self._tools:
            body["tools"] = self._tools
        if self._ollama:
            # Without "think" a small model answers at once instead of thinking aloud for a minute.
            body, self._used = self._ollama_body(body["messages"], 1500), time.monotonic()
        else:
            body["max_tokens"] = 1500 if self.local else 8000
        body["stream"] = True
        text, parts, why = "", {}, "end"
        hidden = _Hidden()
        try:
            with self._client.stream("POST", self._url, json=body) as response:
                if response.status_code >= 400:
                    response.read()
                    raise BrainError(self._trouble(response.status_code, response.text), "busy" if response.status_code == 429 else
                                     "down" if response.status_code >= 500 or response.status_code == 408 else "", _wait(response.headers))
                for line in response.iter_lines():
                    if stop.is_set():
                        return Reply(why="stopped")
                    try:
                        if self._ollama:
                            found = json.loads(line) if line.strip() else {}
                            if found.get("error"):
                                raise BrainError(self._trouble(500, str(found["error"])), "down")
                            delta = found.get("message") or {}
                            ended = found.get("done_reason")
                        else:
                            if not line.startswith("data:") or line.strip() == "data: [DONE]":
                                continue
                            found = json.loads(line[5:])
                            if found.get("error"):      # it broke off a reply it had begun
                                raise BrainError(self._trouble(500, str(found["error"])), "down")
                            choice = (found.get("choices") or [{}])[0]
                            delta, ended = choice.get("delta") or {}, choice.get("finish_reason")
                    except ValueError:
                        continue
                    piece = hidden.pass_on(delta.get("content") or "")
                    if piece:
                        text += piece
                        on_text(piece, "say")
                    for call in delta.get("tool_calls") or []:
                        # Ollama gives each call whole; elsewhere one arrives in pieces with a number.
                        slot = parts.setdefault(len(parts) if self._ollama else call.get("index", len(parts)), {"id": "", "name": "", "args": ""})
                        slot["id"] = call.get("id") or slot["id"]
                        slot["name"] = (call.get("function") or {}).get("name") or slot["name"]
                        given = (call.get("function") or {}).get("arguments") or ""
                        given = given if isinstance(given, str) else json.dumps(given)
                        slot["args"] += given
                        if self.on_input and slot["id"]:
                            self.on_input(slot["id"], slot["name"], given)
                    if ended == "length":
                        why = "cut"
        except httpx.ConnectError:
            raise BrainError("The model on this computer is not running. Start Ollama, then try again." if self.local else f"{self.name} cannot be reached.", "line") from None
        except httpx.HTTPError as error:
            raise BrainError(f"{self.name} stopped answering: {type(error).__name__}.", "line") from None
        on_text("", "end")
        calls = []
        for index, slot in sorted(parts.items()):
            args, broken = {}, ""
            try:
                args = json.loads(slot["args"] or "{}")
            except ValueError:
                broken = "Its input was not valid JSON. Send it again."
            if why == "cut":
                broken = "It was cut off before it was complete. Send it again, shorter."
            calls.append(Call(slot["id"] or f"call_{len(self.messages)}_{index}", slot["name"], args, broken))
        message: dict[str, Any] = {"role": "assistant", "content": text}
        if calls:
            message["tool_calls"] = [{"id": c.id, "type": "function", "function": {"name": c.name, "arguments": json.dumps(c.args)}} for c in calls]
        self.messages.append(message)
        return Reply(text, calls, "tools" if calls else why)

    def _trouble(self, status: int, text: str) -> str:
        if status == 404 and self.local:
            return f"The model {self.model} is not on this computer yet. Run: ollama pull {self.model}"
        if status in (401, 403):
            return f"{self.name} did not accept the key."
        if "does not support tools" in text:
            return f"{self.model} cannot use tools. Choose another model, such as qwen3:4b."
        return f"{self.name} could not answer ({status}): {text[:200]}"


def _for_ollama(message: dict) -> dict:
    """A message of the OpenAI format as Ollama's own chat takes it."""
    out = {"role": message["role"], "content": message.get("content") or ""}
    if isinstance(out["content"], list):
        pictures = [part["image_url"]["url"].split(",", 1)[1] for part in out["content"] if part["type"] == "image_url"]
        out |= {"content": " ".join(part["text"] for part in out["content"] if part["type"] == "text"), "images": pictures}
    if message.get("tool_calls"):
        out["tool_calls"] = [{"function": {"name": call["function"]["name"], "arguments": json.loads(call["function"]["arguments"])}} for call in message["tool_calls"]]
    return out


class _Hidden:
    """Leaves out what a model writes between <think> tags, which can arrive in pieces."""

    def __init__(self) -> None:
        self._held, self._inside = "", False

    def pass_on(self, piece: str) -> str:
        self._held += piece
        out = ""
        while self._held:
            tag = "</think>" if self._inside else "<think>"
            at = self._held.find(tag)
            if at >= 0:
                out += "" if self._inside else self._held[:at]
                self._held, self._inside = self._held[at + len(tag):], not self._inside
                continue
            keep = next((n for n in range(len(tag) - 1, 0, -1) if self._held.endswith(tag[:n])), 0)
            out += "" if self._inside else self._held[:len(self._held) - keep]
            self._held = self._held[len(self._held) - keep:] if keep else ""
            break
        return out


class ScriptedBrain(Brain):
    """Plays replies written beforehand, for tests and demonstrations. ``script`` holds a Reply, or a
    function that is given what was said so far and returns one."""

    name, sees = "a script", True

    def __init__(self, script: list) -> None:
        self.script, self.heard = list(script), []

    def reset(self) -> None:
        self.heard = []

    def say(self, text: str, jpeg: Optional[bytes] = None) -> None:
        self.heard.append(("person", text, jpeg))

    def answer(self, results: list[Result]) -> None:
        self.heard.append(("results", results, None))

    def think(self, on_text: Callable[[str, str], None], stop: threading.Event) -> Reply:
        reply = self.script.pop(0) if self.script else Reply("That is all I have.")
        reply = reply(self.heard) if callable(reply) else reply
        for word in re.findall(r"\S+\s*", reply.text):
            if stop.is_set():
                return Reply(why="stopped")
            on_text(word, "say")
        on_text("", "end")
        return reply


def ollama_models(timeout: float = 1.5) -> Optional[list[str]]:
    """The models on this computer, or None when Ollama is not running."""
    import httpx
    try:
        with httpx.Client(timeout=timeout, trust_env=False) as client:
            return [m["name"] for m in client.get(OLLAMA[:-3] + "/api/tags").json().get("models", [])]
    except (httpx.HTTPError, ValueError, KeyError):
        return None


def claude_ready() -> bool:
    """Whether a sign-in for Claude is around. The key itself is not looked at."""
    if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        return True
    folder = os.environ.get("ANTHROPIC_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".config", "anthropic")
    return os.path.isdir(folder) and any(os.scandir(folder))


def choose_brain(name: str, system: str, tools: list[Tool], profile: Profile, *, model: str = "", base_url: str = "", effort: str = "medium") -> Optional[Brain]:
    """``auto`` never sends the screen anywhere by itself: it takes a model on this computer, and
    Claude only if the person picked it."""
    if name == "none":
        return None
    if name == "claude":
        return ClaudeBrain(system, tools, model=model or CLAUDE_MODEL, effort=effort)
    if name == "openai":
        if not base_url or not model:
            raise BrainError("Give the server's address and the model: --brain-url and --brain-model.")
        return OpenBrain(system, tools, model=model, base_url=base_url, key=os.environ.get("AURELIA_BRAIN_KEY", ""), sees=True, context_tokens=32000)
    there = ollama_models()
    if name == "ollama" or (name == "auto" and there):
        chosen = model or _best(there or [], profile)
        sees = bool(re.search(SEES, chosen))
        return OpenBrain(system, tools, model=chosen, base_url=base_url or OLLAMA, sees=sees, context_tokens=profile.context_tokens)
    if name == "auto":
        return None
    raise BrainError("The brain is one of auto, claude, ollama, openai or none.")


def _best(there: list[str], profile: Profile) -> str:
    """The profile's own model if it is here, else the nearest smaller one that can use tools."""
    if any(name.startswith(profile.chat_model) for name in there):
        return profile.chat_model
    for wanted in ("qwen3:4b", "qwen3:1.7b", "qwen3", "llama3.2", "qwen2.5", "mistral"):
        found = next((name for name in there if name.startswith(wanted)), None)
        if found and not (profile.name == "lite" and re.search(r":(8|14|30|32|70)b", found)):
            return found
    return profile.chat_model
