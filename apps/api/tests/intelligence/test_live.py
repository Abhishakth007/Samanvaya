"""Exercise the actual WebSocket route and SDK message types without cloud I/O."""
import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest
from fastapi import FastAPI, HTTPException, WebSocketDisconnect
from fastapi.testclient import TestClient
from google.genai import types

from samanvaya.intelligence import live
from samanvaya.product.ports import RequestContext

PATH = "/ws/v1/live"
ORIGIN = "https://buyer.example"
HEADERS = {"origin": ORIGIN}
HELLO = {"wid": "work-1", "token": "test-token"}
PCM = b"\x01\x00" * 640


@pytest.fixture
def server(monkeypatch):
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "test-project")
    monkeypatch.setenv("LIVE_LOCATION", "test-location")
    monkeypatch.setenv("LIVE_MODEL", "test-model")
    monkeypatch.setenv("ALLOWED_ORIGINS", f"https://other.example, {ORIGIN}/")
    monkeypatch.setattr(live, "FLUSH_SECONDS", 0.05)
    state = SimpleNamespace(calls=[], sent=[], roles={"buyer"}, turns=[], closed=False)

    def authorize(wid, token):
        state.calls.append(("auth", wid, token))
        if token != HELLO["token"]:
            raise HTTPException(401, "private detail")
        if wid != HELLO["wid"]:
            raise HTTPException(403)
        return RequestContext("uid", wid, frozenset(state.roles), frozenset())

    def budget(ctx, kind):
        state.calls.append(("budget", ctx.workspace_id, kind))

    async def send_realtime_input(**kwargs):
        state.sent.append(kwargs)
        if kwargs.get("audio_stream_end"):
            state.end.set()

    async def receive():
        if state.turns:
            for content in state.turns.pop(0):
                yield types.LiveServerMessage(server_content=content)
        else:
            await state.end.wait()
            yield types.LiveServerMessage(server_content={
                "input_transcription": {"text": "boxes", "finished": True},
            })
            await asyncio.Future()

    @asynccontextmanager
    async def connect(*, model, config):
        state.calls.append(("connect", model))
        state.config = config
        state.end = asyncio.Event()
        try:
            yield SimpleNamespace(send_realtime_input=send_realtime_input, receive=receive)
        finally:
            state.closed = True

    @asynccontextmanager
    async def aio():
        yield SimpleNamespace(live=SimpleNamespace(connect=connect))

    def client(**kwargs):
        state.calls.append(("client", kwargs))
        return SimpleNamespace(aio=aio())

    monkeypatch.setattr(live, "authorize", authorize)
    monkeypatch.setattr(live, "budget", budget)
    monkeypatch.setattr(live.genai, "Client", client)
    app = FastAPI()
    app.include_router(live.router)
    with TestClient(app) as http:
        state.http = http
        yield state


def closed(ws, code):
    assert ws.receive() == {"type": "websocket.close", "code": code, "reason": ""}


def test_worklet_served_as_static_javascript(server):
    response = server.http.get("/api/v1/live/microphone.js")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/javascript")
    assert "registerProcessor('buyer-mic'" in response.text
    assert not server.calls


@pytest.mark.parametrize("origin", [None, "null", ORIGIN + ".invalid", "http://buyer.example"])
def test_origin_before_accept(server, origin):
    with pytest.raises(WebSocketDisconnect) as exc:
        with server.http.websocket_connect(PATH, headers={"origin": origin} if origin else {}):
            pytest.fail("Rejected origin was accepted")
    assert exc.value.code == 1008
    assert not server.calls


@pytest.mark.parametrize(("hello", "code"), [
    ({}, 4401),
    ({**HELLO, "token": ""}, 4401),
    ({**HELLO, "token": "wrong"}, 4401),
    ({**HELLO, "wid": "other"}, 4403),
    ({**HELLO, "roles": ["buyer"]}, 4401),
])
def test_requires_authenticated_workspace(server, hello, code):
    with server.http.websocket_connect(PATH, headers=HEADERS) as ws:
        ws.send_json(hello)
        closed(ws, code)
    assert all(call[0] == "auth" for call in server.calls)


def test_auth_deadline(server, monkeypatch):
    monkeypatch.setattr(live, "AUTH_SECONDS", 0.03)
    with server.http.websocket_connect(PATH, headers=HEADERS) as ws:
        closed(ws, 4408)
    assert not server.calls


def test_supplier_cannot_connect(server):
    server.roles = {"supplier", "admin"}
    with server.http.websocket_connect(PATH, headers=HEADERS) as ws:
        ws.send_json(HELLO)
        closed(ws, 4403)
    assert [call[0] for call in server.calls] == ["auth"]


def test_limit_prevents_connection(server, monkeypatch):
    def over_limit(ctx, kind):
        raise HTTPException(429)

    monkeypatch.setattr(live, "budget", over_limit)
    with server.http.websocket_connect(PATH, headers=HEADERS) as ws:
        ws.send_json(HELLO)
        closed(ws, 4429)
    assert [call[0] for call in server.calls] == ["auth"]


def test_unconfigured(server, monkeypatch):
    monkeypatch.delenv("LIVE_MODEL")
    with server.http.websocket_connect(PATH, headers=HEADERS) as ws:
        ws.send_json(HELLO)
        closed(ws, 1013)
    assert not server.calls


def test_live_turns_interrupt_and_stop(server):
    audio = {"inline_data": {"data": PCM, "mime_type": "audio/pcm;rate=24000"}}
    server.turns = [
        [{"input_transcription": {"text": "500 "}},
         {"model_turn": {"parts": [{"text": "private"}, {**audio, "thought": True}, audio]},
          "output_transcription": {"text": "assistant"}, "turn_complete": True}],
        [{"interrupted": True, "model_turn": {"parts": [audio]}}],
    ]
    with server.http.websocket_connect(PATH, headers=HEADERS) as ws:
        ws.send_json(HELLO)
        assert ws.receive_json() == {"type": "ready", "seconds": live.SESSION_SECONDS}
        assert server.calls == [
            ("auth", "work-1", "test-token"), ("budget", "work-1", "voice"),
            ("client", {"vertexai": True, "project": "test-project", "location": "test-location"}),
            ("connect", "test-model"),
        ]
        assert server.config.response_modalities == [types.Modality.AUDIO]
        assert server.config.input_audio_transcription is not None
        assert not server.config.tools
        ws.send_bytes(PCM)
        assert ws.receive_json() == {"type": "transcript", "text": "500 ", "final": False}
        assert ws.receive_bytes() == PCM
        assert ws.receive_json() == {"type": "interrupted"}
        ws.send_text("stop")
        assert ws.receive_json() == {"type": "transcript", "text": "boxes", "final": True}
        closed(ws, 1000)
    assert server.sent == [
        {"audio": types.Blob(data=PCM, mime_type="audio/pcm;rate=16000")},
        {"audio_stream_end": True},
    ]
    assert server.closed


@pytest.mark.parametrize("frame", [b"", PCM + b"x", PCM * 3, '{"approved":true}'])
def test_invalid_stream_input_never_reaches_model(server, frame):
    with server.http.websocket_connect(PATH, headers=HEADERS) as ws:
        ws.send_json(HELLO)
        assert ws.receive_json()["type"] == "ready"
        (ws.send_text if isinstance(frame, str) else ws.send_bytes)(frame)
        closed(ws, 1008)
    assert not server.sent
    assert server.closed


def test_session_deadline_closes_provider(server, monkeypatch):
    monkeypatch.setattr(live, "SESSION_SECONDS", 0.05)
    with server.http.websocket_connect(PATH, headers=HEADERS) as ws:
        ws.send_json(HELLO)
        assert ws.receive_json()["type"] == "ready"
        closed(ws, 4408)
    assert server.closed


def test_provider_failure_has_no_private_details(server, monkeypatch):
    def fail(**kwargs):
        raise RuntimeError("private provider information")

    monkeypatch.setattr(live.genai, "Client", fail)
    with server.http.websocket_connect(PATH, headers=HEADERS) as ws:
        ws.send_json(HELLO)
        closed(ws, 1013)


def test_audio_burst_is_bounded(server):
    with server.http.websocket_connect(PATH, headers=HEADERS) as ws:
        ws.send_json(HELLO)
        assert ws.receive_json()["type"] == "ready"
        for _ in range(20):
            ws.send_bytes(bytes(3200))
        closed(ws, 4429)
    assert server.closed


def test_disconnect_cancels_receive(server):
    with server.http.websocket_connect(PATH, headers=HEADERS) as ws:
        ws.send_json(HELLO)
        assert ws.receive_json()["type"] == "ready"
        ws.close()
    assert server.closed
