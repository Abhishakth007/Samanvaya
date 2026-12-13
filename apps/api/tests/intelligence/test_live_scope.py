import asyncio
from unittest.mock import AsyncMock

import pytest
from fastapi import WebSocketException

from samanvaya.intelligence.live_scope import Decision, LiveScope, VertexGemini, check_scope


@pytest.mark.parametrize("result, expected", [
    ({"decision": "ALLOW"}, Decision.ALLOW),
    ({"decision": "DENY"}, Decision.DENY),
    ({"decision": "ALLOW", "extra": True}, Decision.UNAVAILABLE),
    ("ALLOW", Decision.UNAVAILABLE),
    (None, Decision.UNAVAILABLE),
    (TimeoutError("private content"), Decision.UNAVAILABLE),
])
def test_exact_decision_required(monkeypatch, result, expected, caplog):
    model = AsyncMock()
    model.generate.side_effect = [result, result]
    monkeypatch.setattr(VertexGemini, "configured", lambda: model)
    assert asyncio.run(check_scope("buyer", "", "private content", {"reply": "test"})) is expected
    assert "private content" not in caplog.text
    assert model.generate.await_count == (2 if isinstance(result, TimeoutError) else 1)


def test_transient_timeout_retries_once_before_releasing(monkeypatch):
    model = AsyncMock()
    model.generate.side_effect = [TimeoutError(), {"decision": "ALLOW"}]
    monkeypatch.setattr(VertexGemini, "configured", lambda: model)
    assert asyncio.run(check_scope("buyer", "", "Rice", {"reply": "How much?"})) is Decision.ALLOW
    assert model.generate.await_count == 2


def test_missing_config_and_incomplete_turns_never_permit(monkeypatch):
    monkeypatch.delenv("TEXT_MODEL", raising=False)
    assert asyncio.run(check_scope("buyer", "", "rice", {"reply": "ok"})) is Decision.UNAVAILABLE
    assert asyncio.run(check_scope("buyer", "rice", "", {"reply": "ok"})) is Decision.DENY
    assert asyncio.run(check_scope("buyer", "", "rice", {})) is Decision.DENY


def test_session_buffers_bounded():
    scope = LiveScope("buyer", AsyncMock())
    with pytest.raises(WebSocketException):
        scope.hear("x" * 3001)
    with pytest.raises(WebSocketException):
        scope.buffer(pcm=bytes(1_440_001))
    with pytest.raises(WebSocketException):
        scope.buffer(text="x" * 4001)


def test_typed_interruption_invalidates_inflight_decision(monkeypatch):
    ws = AsyncMock()
    scope = LiveScope("supplier", ws.send_json)
    scope.hear("Rice")
    scope.buffer("How much?", b"audio")

    async def check(*args):
        scope.hear("Actually, wheat")
        return Decision.ALLOW

    monkeypatch.setattr("samanvaya.intelligence.live_scope.check_scope", check)
    asyncio.run(scope.release(ws, True))
    ws.send_json.assert_not_called()
    ws.send_bytes.assert_not_called()
    assert scope.user == "Actually, wheat" and not scope.audio
