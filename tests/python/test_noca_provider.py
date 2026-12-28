import asyncio

from aurelia.providers import noca
from aurelia.spatial.schema import accept


def test_reply_becomes_read_only_wire_scene():
    request = {"operation": "result", "target": "smoke-main", "task_id": "t1"}
    reply = {"ok": True, "operation": "result", "data": {"untrusted": True, "noca": {"answer": "done"}}}
    scene = noca.scene_for(request, reply)

    assert accept(scene).message.storyline_id.startswith("noca-")
    assert scene["windows"][0]["component"] == "steps"
    assert "untrusted" in scene["hypothesis"].lower()
    assert "answer" in scene["windows"][0]["payload"]["steps"][0]["output"]


def test_publish_uses_noca_identity_and_reports_wire_refusal(monkeypatch):
    sent = []

    async def fake_send(messages, *, client_id, wait):
        sent.extend(messages)
        assert client_id == "nvidia-noca"
        assert wait == 0.25
        return [{"type": "ERROR", "code": "unknown_storyline", "message": "not shown"}]

    from aurelia.spatial import emit

    monkeypatch.setattr(emit, "send", fake_send)
    request = {"operation": "health"}
    reply = {"ok": True, "operation": "health", "data": {"version": "0.0.2", "supported": True}}
    result = asyncio.run(noca.publish_to_hud(request, reply))

    assert result == {"shown": False, "error": "not shown"}
    assert sent[0]["storyline_id"].startswith("noca-")
