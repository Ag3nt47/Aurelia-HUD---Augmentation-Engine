"""The connections to models, against stand-in servers. Nothing here leaves the test."""

import json
import threading

import pytest

httpx = pytest.importorskip("httpx")

from aurelia.mind.brain import BrainError, ClaudeBrain, OpenBrain, Result, choose_brain
from aurelia.mind.tools import definitions
from aurelia.sense.profile import PROFILES


def server(answers, seen):
    def handle(request):
        seen.append((str(request.url), json.loads(request.content)))
        status, body = answers.pop(0)
        return httpx.Response(status, content=body)
    return httpx.Client(transport=httpx.MockTransport(handle))


def say(brain, words="hello", jpeg=None, stop=None):
    heard = []
    brain.say(words, jpeg)
    return brain.think(lambda piece, kind: heard.append((kind, piece)), stop or threading.Event()), heard


def test_ollama_gets_the_size_of_the_conversation_and_keeps_tools_in_order():
    first = [{"message": {"content": "<think>hm</think>Look"}}, {"message": {"content": "ing. ", "tool_calls": [
        {"function": {"name": "look", "arguments": {"window": "notes"}}}, {"function": {"name": "recall", "arguments": {}}}]}}, {"done": True, "done_reason": "stop"}]
    second = [{"message": {"content": "It is Friday."}, "done": True, "done_reason": "stop"}]
    seen = []
    client = server([(200, "\n".join(map(json.dumps, first))), (200, json.dumps(second[0]))], seen)
    brain = OpenBrain("system", definitions(("look", "recall")), model="qwen3:4b", context_tokens=8192, sees=True, client=client)
    reply, heard = say(brain, "what is this?", b"\xff\xd8picture")
    assert reply.why == "tools" and [(c.name, c.args) for c in reply.calls] == [("look", {"window": "notes"}), ("recall", {})]
    assert "".join(piece for kind, piece in heard if kind == "say") == "Looking. "
    brain.answer([Result(reply.calls[0].id, "a window"), Result(reply.calls[1].id, "nothing", failed=True)])
    assert brain.think(lambda *a: None, threading.Event()).text == "It is Friday."
    url, body = seen[1]
    assert url == "http://127.0.0.1:11434/api/chat" and body["options"]["num_ctx"] == 8192 and body["think"] is False
    assert [m["role"] for m in body["messages"]] == ["system", "user", "assistant", "tool", "tool"]
    assert body["messages"][1]["images"] and body["messages"][2]["tool_calls"][0]["function"]["arguments"] == {"window": "notes"}


def test_other_servers_send_a_call_in_pieces():
    lines = [{"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "c1", "function": {"name": "look", "arguments": '{"win'}}]}}]},
             {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": 'dow": "x"}'}}]}, "finish_reason": "tool_calls"}]}]
    seen = []
    brain = OpenBrain("s", [], model="m", base_url="http://127.0.0.1:8080/v1", client=server([(200, "".join(f"data: {json.dumps(x)}\n\n" for x in lines) + "data: [DONE]\n\n")], seen))
    reply, _ = say(brain)
    assert reply.calls[0].args == {"window": "x"} and seen[0][0].endswith("/v1/chat/completions")


def test_a_call_that_was_cut_off_is_never_run():
    line = {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "c", "function": {"name": "run_command", "arguments": '{"command": "rm'}}]}, "finish_reason": "length"}]}
    reply, _ = say(OpenBrain("s", [], model="m", base_url="http://localhost:8080/v1", client=server([(200, f"data: {json.dumps(line)}\n\n")], [])))
    assert reply.calls[0].broken


def test_a_missing_model_says_what_to_do():
    with pytest.raises(BrainError, match="ollama pull qwen3:4b"):
        say(OpenBrain("s", [], model="qwen3:4b", client=server([(404, "{}")], [])))


def test_a_model_elsewhere_needs_https():
    with pytest.raises(BrainError):
        OpenBrain("s", [], model="m", base_url="http://models.example/v1")


def test_an_old_conversation_is_trimmed_to_fit():
    brain = OpenBrain("s", [], model="m", context_tokens=4096, client=server([], []))
    for number in range(200):
        brain.say(f"message {number} " + "x" * 400)
    kept = brain._fitting()
    assert kept[0]["role"] == "system" and "message 199" in kept[-1]["content"] and len(json.dumps(kept)) < 4096 * 4


def test_nothing_goes_to_claude_unless_it_is_chosen(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "not-a-real-key")
    monkeypatch.setattr("aurelia.mind.brain.ollama_models", lambda *a, **k: None)
    assert choose_brain("auto", "s", [], PROFILES["balanced"]) is None
    assert choose_brain("none", "s", [], PROFILES["balanced"]) is None


def events(blocks, reason):
    out = [{"type": "message_start", "message": {"id": "m", "type": "message", "role": "assistant", "model": "x", "content": [], "stop_reason": None, "stop_sequence": None,
                                                 "usage": {"input_tokens": 1, "output_tokens": 1}}}]
    for index, (start, deltas) in enumerate(blocks):
        out.append({"type": "content_block_start", "index": index, "content_block": start})
        out += [{"type": "content_block_delta", "index": index, "delta": delta} for delta in deltas]
        out.append({"type": "content_block_stop", "index": index})
    out += [{"type": "message_delta", "delta": {"stop_reason": reason, "stop_sequence": None}, "usage": {"output_tokens": 5}}, {"type": "message_stop"}]
    return "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in out)


def claude(answers, seen):
    anthropic = pytest.importorskip("anthropic")

    def handle(request):
        seen.append((dict(request.headers), json.loads(request.content)))
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=answers.pop(0))
    try:
        client = anthropic.Anthropic(api_key="test", http_client=httpx.Client(transport=httpx.MockTransport(handle)), max_retries=0)
    except TypeError:  # newer releases bring their own copy of the library
        inner = pytest.importorskip("httpx2")
        client = anthropic.Anthropic(api_key="test", max_retries=0, http_client=inner.Client(transport=inner.MockTransport(
            lambda request: (seen.append((dict(request.headers), json.loads(request.content))), inner.Response(200, headers={"content-type": "text/event-stream"}, content=answers.pop(0)))[1])))
    return ClaudeBrain("system", definitions(("look",)), client=client)


def test_claude_streams_words_then_calls_and_history_only_grows():
    seen = []
    brain = claude([
        events([({"type": "thinking", "thinking": "", "signature": ""}, [{"type": "thinking_delta", "thinking": "Checking the notes"}, {"type": "signature_delta", "signature": "sig"}]),
                ({"type": "text", "text": ""}, [{"type": "text_delta", "text": "One moment."}]),
                ({"type": "tool_use", "id": "t1", "name": "look", "input": {}}, [{"type": "input_json_delta", "partial_json": '{"window": "notes"}'}])], "tool_use"),
        events([({"type": "text", "text": ""}, [{"type": "text_delta", "text": "Friday."}])], "end_turn")], seen)
    reply, heard = say(brain, "when?", b"\xff\xd8x")
    assert reply.why == "tools" and reply.calls[0].args == {"window": "notes"}
    assert ("note", "Checking the notes") in heard and ("say", "One moment.") in heard
    before = json.dumps(seen[0][1]["messages"])
    brain.answer([Result("t1", "a window", b"\xff\xd8y")])
    assert brain.think(lambda *a: None, threading.Event()).text == "Friday."
    body = seen[1][1]
    assert json.dumps(body["messages"][:1]) == before  # append-only
    assert body["messages"][1]["content"][0]["signature"] == "sig"  # Claude's own thinking goes back as it came
    assert body["fallbacks"] == "default" and body["output_config"] == {"effort": "medium"} and body["thinking"]["type"] == "adaptive"
    assert body["messages"][2]["content"][0]["content"][0]["type"] == "image"


def test_claude_refusing_runs_nothing():
    brain = claude([events([({"type": "tool_use", "id": "t1", "name": "look", "input": {}}, [{"type": "input_json_delta", "partial_json": "{}"}])], "refusal")], [])
    reply, _ = say(brain)
    assert reply.why == "refused" and reply.calls == []


def test_claude_cut_off_mid_call_runs_nothing():
    brain = claude([events([({"type": "tool_use", "id": "t1", "name": "look", "input": {}}, [{"type": "input_json_delta", "partial_json": '{"window": "a'}])], "max_tokens")], [])
    reply, _ = say(brain)
    assert reply.why == "again" or all(call.broken for call in reply.calls)


def test_stopping_drops_the_half_reply():
    stop = threading.Event()
    stop.set()
    brain = claude([events([({"type": "text", "text": ""}, [{"type": "text_delta", "text": "Hello"}])], "end_turn")], [])
    reply, _ = say(brain, stop=stop)
    assert reply.why == "stopped" and len(brain.messages) == 1


def test_ollama_is_made_ready_once_and_put_away():
    seen = []
    brain = OpenBrain("system", definitions(("look",)), model="qwen3:4b", context_tokens=8192, client=server([(200, "{}"), (200, "{}")], seen))
    brain.release()  # it holds nothing yet
    assert seen == []
    brain.warm()
    brain.warm()
    assert len(seen) == 1
    body = seen[0][1]
    # The same beginning and size as a real question, or Ollama would start over for that.
    assert body["messages"][0] == {"role": "system", "content": "system"} and body["tools"] and body["options"] == {"num_ctx": 8192, "num_predict": 1}
    assert brain.messages == []
    brain.release()
    assert seen[1][1]["keep_alive"] == 0 and seen[1][1]["messages"] == []


def test_no_other_server_is_warmed_or_put_away():
    seen = []
    brain = OpenBrain("s", [], model="m", base_url="http://127.0.0.1:8080/v1", client=server([], seen))
    brain.warm()
    brain.release()
    assert seen == []


def test_another_conversation_for_work_in_the_background_only_with_a_model_on_this_computer():
    here = OpenBrain("the talk", [], model="small", base_url="http://127.0.0.1:11434/v1", context_tokens=8192)
    aside = here.aside("prepare")
    assert (aside.model, aside.context_tokens, aside._system["content"], bool(aside._tools)) == ("small", 8192, "prepare", False) and aside._ollama and aside.messages is not here.messages
    assert OpenBrain("the talk", [], model="big", base_url="https://models.example/v1", key="k").aside("prepare") is None
