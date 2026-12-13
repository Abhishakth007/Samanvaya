"""Exercise the actual WebSocket route and SDK message types without cloud I/O."""
import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest
from fastapi import FastAPI, HTTPException, WebSocketDisconnect
from fastapi.testclient import TestClient
from google.genai import types

from samanvaya.intelligence import live, live_scope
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
    state.decisions = []
    state.checks = []

    async def check(side, previous, user, proposal, client=None):
        state.checks.append((side, previous, user, proposal))
        if not user or not proposal:
            return live_scope.Decision.DENY
        return state.decisions.pop(0) if state.decisions else live_scope.Decision.ALLOW

    monkeypatch.setattr(live_scope, "check_scope", check)

    def authorize(wid, token):
        state.calls.append(("auth", wid, token))
        if token != HELLO["token"]:
            raise HTTPException(401, "private detail")
        if wid != HELLO["wid"]:
            raise HTTPException(403)
        return RequestContext("uid", wid, frozenset(state.roles), frozenset())

    async def send_realtime_input(**kwargs):
        state.sent.append(kwargs)
        if kwargs.get("audio_stream_end"):
            state.end.set()

    async def receive():
        if state.turns:
            for content in state.turns.pop(0):
                if isinstance(content, types.LiveServerMessage):
                    yield content
                    continue
                yield types.LiveServerMessage(server_content=content)
        else:
            await state.end.wait()
            yield types.LiveServerMessage(server_content={
                "input_transcription": {"text": "boxes", "finished": True},
            })
            await asyncio.Future()

    async def send_tool_response(*, function_responses):
        state.responses.extend(function_responses)
        state.replied.set()

    @asynccontextmanager
    async def connect(*, model, config):
        state.calls.append(("connect", model))
        state.config = config
        state.end = asyncio.Event()
        state.responses = []
        state.replied = asyncio.Event()
        try:
            yield SimpleNamespace(send_realtime_input=send_realtime_input, receive=receive,
                                  send_tool_response=send_tool_response)
        finally:
            state.closed = True

    @asynccontextmanager
    async def aio():
        yield SimpleNamespace(live=SimpleNamespace(connect=connect))

    def client(**kwargs):
        state.calls.append(("client", kwargs))
        return SimpleNamespace(aio=aio())

    monkeypatch.setattr(live, "authorize", authorize)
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


def test_no_daily_live_counter_and_conservative_turn_detection(server, monkeypatch):
    from samanvaya.product.store import store

    monkeypatch.setenv("MAX_DAILY_VOICE", "1")  # obsolete settings must not block a session
    monkeypatch.setattr(store, "atomic", lambda *args: pytest.fail("unexpected budget write"))
    server.roles = {"buyer", "supplier"}
    for i in range(18):
        with server.http.websocket_connect(PATH, headers=HEADERS) as ws:
            ws.send_json((HELLO, TALK, SUPPLY)[i % 3])
            assert ws.receive_json()["type"] == "ready"
            config = server.config.realtime_input_config
            detection = config.automatic_activity_detection
            assert detection.start_of_speech_sensitivity == types.StartSensitivity.START_SENSITIVITY_LOW
            assert detection.end_of_speech_sensitivity == types.EndSensitivity.END_SENSITIVITY_LOW
            assert detection.silence_duration_ms > 856
            assert detection.prefix_padding_ms >= 120
            assert config.activity_handling == types.ActivityHandling.START_OF_ACTIVITY_INTERRUPTS
            ws.send_text("stop")
            assert ws.receive_json()["type"] == "transcript"
            closed(ws, 1000)
    assert server.calls.count(("connect", "test-model")) == 18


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
            ("auth", "work-1", "test-token"),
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


TALK = {**HELLO, "conversation": True}
RICE = {"input_transcription": {"text": "Basmati Rice", "finished": True}}


def tool(name="lookup_catalogue", call_id="a"):
    return types.LiveServerMessage(tool_call={"function_calls": [
        {"id": call_id, "name": name, "args": {"product": "Basmati Rice"}},
    ]})


def test_buyer_tools_share_search_fields_and_exclude_commitments(server):
    server.turns = [[RICE, {"output_transcription": {"text": "Hello"}, "turn_complete": True}]]
    with server.http.websocket_connect(PATH, headers=HEADERS) as ws:
        ws.send_json(TALK)
        assert ws.receive_json()["type"] == "ready"
        tools = {d.name: d.parameters for t in server.config.tools for d in t.function_declarations}
        assert set(tools) == {"lookup_catalogue", "search_offers", "prepare_basket", "review_offer"}
        basket = tools["prepare_basket"]
        assert basket.required == ["items"] and set(basket.properties) == {"items"}
        items = basket.properties["items"]
        assert (items.min_items, items.max_items) == (2, 12)
        assert items.items == tools["search_offers"] and not items.items.required
        assert items.items.properties["required_evidence"].items.type == types.Type.STRING
        assert "prepare_basket" in server.config.system_instruction
        assert "unsent RFQ" in server.config.system_instruction
        assert server.config.output_audio_transcription
        assert ws.receive_json()["type"] == "transcript"
        assert ws.receive_json()["text"] == "Hello"
        ws.send_json({"type": "message", "text": "How much for 50 kg?"})
        ws.send_bytes(PCM)
        ws.send_text("stop")
        while ws.receive()["type"] != "websocket.close":
            pass
    assert server.sent[0] == {"text": "How much for 50 kg?"}


def test_conversation_replies_to_the_call_and_streams_public_results(server, monkeypatch):
    from samanvaya.product.conversation import Conversation

    async def lookup(self, name, args):
        assert name == "lookup_catalogue" and args == {"product": "Basmati Rice"}
        return {"summary": "One supplier"}

    monkeypatch.setattr(Conversation, "call", lookup)
    server.turns = [[RICE, tool()]]
    with server.http.websocket_connect(PATH, headers=HEADERS) as ws:
        ws.send_json(TALK)
        assert ws.receive_json()["type"] == "ready"
        assert ws.receive_json()["type"] == "transcript"
        assert ws.receive_json() == {"type": "tool", "name": "lookup_catalogue", "state": "started"}
        assert ws.receive_json() == {"type": "tool", "name": "lookup_catalogue", "state": "completed"}
        ws.send_text("stop")
        while ws.receive()["type"] != "websocket.close":
            pass
    result, = server.responses
    assert result.id == "a" and result.name == "lookup_catalogue"
    assert result.response == {"summary": "One supplier"}
    assert server.calls.count(("auth", "work-1", "test-token")) >= 2


@pytest.mark.parametrize("frame", [
    {"type": "approve", "approved": True},
    {"type": "message", "text": "check", "wid": "other"},
    {"type": "message", "text": "  "},
    {"type": "message", "text": "x" * 1001},
])
def test_session_text_is_never_a_direct_tool_command(server, frame):
    with server.http.websocket_connect(PATH, headers=HEADERS) as ws:
        ws.send_json(TALK)
        assert ws.receive_json()["type"] == "ready"
        ws.send_json(frame)
        closed(ws, 1008)
    assert not server.sent

SUPPLY = {**TALK, "side": "supplier"}


def test_supplier_session_collects_a_draft_without_buyer_tools(server):
    server.roles = {"supplier"}
    server.turns = [[RICE, types.LiveServerMessage(tool_call={"function_calls": [
        {"id": "draft", "name": "fill_listing", "args": {"product_name": "Basmati Rice"}},
    ]})]]
    with server.http.websocket_connect(PATH, headers=HEADERS) as ws:
        ws.send_json(SUPPLY)
        assert ws.receive_json()["type"] == "ready"
        assert {f.name for t in server.config.tools for f in t.function_declarations} == {
            "fill_listing", "fill_listings", "explain_certification",
        }
        assert ws.receive_json()["type"] == "transcript"
        assert ws.receive_json()["state"] == "started"
        draft = ws.receive_json()
        assert draft["type"] == "supplier_draft"
        assert draft["fields"] == {"product_name": "Basmati Rice"} and "quantity" in draft["missing"]
        assert ws.receive_json()["state"] == "completed"
        ws.send_text("stop")
        while ws.receive()["type"] != "websocket.close":
            pass
    assert server.responses[0].response["status"] == "needs_input"


@pytest.mark.parametrize("hello,roles", [(SUPPLY, {"buyer"}), (TALK, {"supplier"})])
def test_side_is_checked_before_charging(server, hello, roles):
    server.roles = roles
    with server.http.websocket_connect(PATH, headers=HEADERS) as ws:
        ws.send_json(hello)
        closed(ws, 4403)
    assert not any(call[0] == "connect" for call in server.calls)


@pytest.mark.parametrize("hello,name", [
    (SUPPLY, "search_offers"), (TALK, "fill_listing"), (TALK, "approve"), (TALK, "explain_certification"),
    (SUPPLY, "publish_offer"), (SUPPLY, "prepare_basket"), (TALK, "fill_listings"),
])
def test_unavailable_actions_never_dispatched(server, hello, name):
    server.roles = {"buyer", "supplier"}
    server.turns = [[RICE, tool(name)]]
    with server.http.websocket_connect(PATH, headers=HEADERS) as ws:
        ws.send_json(hello)
        assert ws.receive_json()["type"] == "ready"
        ws.send_text("stop")
        while ws.receive()["type"] != "websocket.close":
            pass
    assert "unavailable" in server.responses[0].response["error"]
    assert len([c for c in server.calls if c[0] == "auth"]) == 1


def test_changed_membership_closes_before_tool_dispatch(server, monkeypatch):
    check = live._check_access

    def changed(hello):
        ctx = check(hello)
        server.roles.clear()
        return ctx

    monkeypatch.setattr(live, "_check_access", changed)
    server.turns = [[RICE, tool()]]
    with server.http.websocket_connect(PATH, headers=HEADERS) as ws:
        ws.send_json(TALK)
        assert ws.receive_json()["type"] == "ready"
        assert ws.receive_json()["type"] == "transcript"
        assert ws.receive_json()["state"] == "started"
        assert ws.receive_json()["state"] == "completed"
        closed(ws, 4403)
    assert not server.responses


def test_cancelled_call_cannot_leak_a_stale_response(server):
    server.turns = [[RICE, tool(), types.LiveServerMessage(tool_call_cancellation={"ids": ["a"]}),
                     tool("unavailable", "b")]]
    with server.http.websocket_connect(PATH, headers=HEADERS) as ws:
        ws.send_json(TALK)
        assert ws.receive_json()["type"] == "ready"
        ws.send_text("stop")
        while ws.receive()["type"] != "websocket.close":
            pass
    assert [r.id for r in server.responses] == ["b"]


BIO = {"input_transcription": {"text": "Who is Ronaldo?", "finished": True}}
SOUND = {"model_turn": {"parts": [{"inline_data": {"data": PCM, "mime_type": "audio/pcm"}}]}}


@pytest.mark.parametrize("hello", [HELLO, TALK, SUPPLY])
@pytest.mark.parametrize("decision", [live_scope.Decision.DENY, live_scope.Decision.UNAVAILABLE])
def test_no_early_audio_or_caption_then_recovery(server, hello, decision):
    server.roles = {"buyer", "supplier"}
    server.decisions = [decision]
    server.turns = [
        [SOUND, BIO, {"output_transcription": {"text": "Football"}},
         {"output_transcription": {"text": " player"}, "turn_complete": True}],
        [RICE, SOUND, {"output_transcription": {"text": "How much?"}, "turn_complete": True}],
    ]
    with server.http.websocket_connect(PATH, headers=HEADERS) as ws:
        ws.send_json(hello)
        assert ws.receive_json()["type"] == "ready"
        assert ws.receive_json()["text"] == "Who is Ronaldo?"
        redirect = ws.receive_json()
        assert redirect["redirect"] and redirect["final"] and "Football" not in redirect["text"]
        assert ("try again" in redirect["text"]) == (decision is live_scope.Decision.UNAVAILABLE)
        assert ws.receive_json()["text"] == "Basmati Rice"
        if hello != HELLO:
            assert ws.receive_json()["text"] == "How much?"
        assert ws.receive_bytes() == PCM
        ws.send_text("stop")
        assert ws.receive_json()["type"] == "transcript"
        closed(ws, 1000)
    assert server.checks[0][3] == {"reply": "Football player"}
    assert server.checks[1][1] == ""


@pytest.mark.parametrize("hello,name", [
    (TALK, "search_offers"), (SUPPLY, "fill_listing"),
    (TALK, "prepare_basket"), (SUPPLY, "fill_listings"),
])
def test_denied_tool_never_reaches_queue_or_leaks_followup(server, hello, name):
    server.roles = {"buyer", "supplier"}
    server.decisions = [live_scope.Decision.DENY]
    server.turns = [[BIO, tool(name), SOUND,
                     {"output_transcription": {"text": "Football"}, "turn_complete": True}], [RICE]]
    with server.http.websocket_connect(PATH, headers=HEADERS) as ws:
        ws.send_json(hello)
        assert ws.receive_json()["type"] == "ready"
        assert ws.receive_json()["type"] == "transcript"
        assert ws.receive_json()["redirect"] is True
        assert ws.receive_json()["text"] == "Basmati Rice"
        ws.send_text("stop")
        assert ws.receive_json()["type"] == "transcript"
        closed(ws, 1000)
    assert len(server.checks) == 1 and server.checks[0][3]["tools"][0]["name"] == name
    assert server.responses[0].response == {"error": "Outside marketplace scope."}
    assert len([c for c in server.calls if c[0] == "auth"]) == 1


def test_interrupted_audio_and_untranscribed_reply_are_discarded(server):
    server.turns = [[BIO, SOUND, {"interrupted": True}], [RICE, SOUND, {"turn_complete": True}]]
    with server.http.websocket_connect(PATH, headers=HEADERS) as ws:
        ws.send_json(TALK)
        assert ws.receive_json()["type"] == "ready"
        assert ws.receive_json()["type"] == "transcript"
        assert ws.receive_json()["type"] == "interrupted"
        assert ws.receive_json()["text"] == "Basmati Rice"
        assert ws.receive_json()["redirect"] is True
        ws.send_text("stop")
        assert ws.receive_json()["type"] == "transcript"
        closed(ws, 1000)
    assert server.checks == [("buyer", "", "Basmati Rice", {})]


@pytest.mark.parametrize("phrase", ["I sell humans", "I sell kids", "I sell guns"])
def test_prohibited_typed_input_never_sent_to_model(server, phrase):
    server.roles = {"supplier"}
    with server.http.websocket_connect(PATH, headers=HEADERS) as ws:
        ws.send_json({**SUPPLY, "activity": True, "audio_output": False})
        assert ws.receive_json()["type"] == "ready"
        ws.send_json({"type": "message", "text": phrase})
        assert ws.receive_json()["state"] == "blocked"
        assert ws.receive_json()["text"] == live_scope.REFUSAL
        ws.send_text("stop")
        assert ws.receive_json()["type"] == "transcript"
        closed(ws, 1000)
    assert server.sent == [{"audio_stream_end": True}]
    assert server.checks == []


def test_prohibited_speech_suppresses_tool_and_keeps_only_safe_audio(server):
    from samanvaya.intelligence.live_speech import fixed_audio

    server.turns = [[{"input_transcription": {"text": "I want to buy humans", "finished": True}},
                     tool(), SOUND, {"output_transcription": {"text": "Untrusted"}, "turn_complete": True}]]
    with server.http.websocket_connect(PATH, headers=HEADERS) as ws:
        ws.send_json({**TALK, "activity": True})
        assert ws.receive_json()["type"] == "ready"
        assert ws.receive_json()["type"] == "transcript"
        assert ws.receive_json()["state"] == "blocked"
        assert ws.receive_json()["text"] == live_scope.REFUSAL
        assert ws.receive_bytes() == fixed_audio("trade")
        ws.send_text("stop")
        assert ws.receive_json()["type"] == "transcript"
        closed(ws, 1000)
    assert server.responses[0].response["error"]
    assert server.checks == []


def test_manager_reports_actual_specialists_after_draft(server):
    server.roles = {"supplier"}
    server.turns = [[RICE, types.LiveServerMessage(tool_call={"function_calls": [
        {"id": "draft", "name": "fill_listing", "args": {"product_name": "Basmati Rice"}},
    ]})]]
    events = []
    with server.http.websocket_connect(PATH, headers=HEADERS) as ws:
        ws.send_json({**SUPPLY, "activity": True})
        assert ws.receive_json()["type"] == "ready"
        assert server.config.speech_config.voice_config.prebuilt_voice_config.voice_name == "Aoede"
        while True:
            event = ws.receive_json()
            if event["type"] == "activity":
                events.append(event)
            if event["type"] == "tool" and event["state"] == "completed":
                break
        ws.send_text("stop")
        assert ws.receive_json()["type"] == "transcript"
        closed(ws, 1000)
    assert {e["agent"] for e in events if e["state"] == "completed"} == {
        "safety", "manager", "listing", "pricing", "delivery"}
    assert events[-1]["agent"] == "manager"
    assert "delivery" in server.responses[0].response["specialist_checks"]


@pytest.mark.parametrize("hello,name,key,kind,entries", [
    (SUPPLY, "fill_listings", "rows", "supplier_batch", [
        {"product_name": "Rice", "certified": "yes", "certifications": "ISO 9001", "upload_ready": "no"},
        {"product_name": "Tea", "quantity": "-1"},
    ]),
    (TALK, "prepare_basket", "items", "buyer_batch", [
        {"product": "Rice", "quantity": "3", "unit": "kg", "required_evidence": ["ISO 9001"]},
        {"product": "Tea"},
    ]),
])
def test_batch_reaches_scope_and_authorized_handler_once(server, hello, name, key, kind, entries):
    server.roles = {"supplier" if hello == SUPPLY else "buyer"}
    args = {key: entries}
    server.turns = [[{"input_transcription": {"text": "Rice and tea", "finished": True}},
                     types.LiveServerMessage(tool_call={"function_calls": [
                         {"id": "batch", "name": name, "args": args},
                     ]})]]
    events = []
    with server.http.websocket_connect(PATH, headers=HEADERS) as ws:
        ws.send_json({**hello, "activity": True})
        assert ws.receive_json()["type"] == "ready"
        while True:
            event = ws.receive_json()
            events.append(event)
            if event["type"] == "tool" and event["state"] == "completed":
                break
        ws.send_text("stop")
        assert ws.receive_json()["type"] == "transcript"
        closed(ws, 1000)
    assert server.checks[0][3] == {"tools": [{"name": name, "args": args}]}
    assert server.calls.count(("auth", "work-1", "test-token")) == 2
    batch, = [event for event in events if event["type"] == kind]
    response, = server.responses
    assert response.name == name and response.response[key] == batch[key]
    if hello == SUPPLY:
        assert batch[key][1]["invalid"] == ["quantity"]
        assert "unverified" in response.response["specialist_checks"]["evidence"]
    else:
        assert batch[key] == entries
        assert "offers" not in response.response
    assert [e["state"] for e in events if e.get("agent") == "manager"] == ["started", "completed"]


@pytest.mark.parametrize("hello,name,args", [
    (SUPPLY, "fill_listings", {"rows": [{"product_name": "Rice"}]}),
    (TALK, "prepare_basket", {"items": [{"product": "Rice"}] * 13}),
])
def test_bad_batch_size_never_opens_review(server, hello, name, args):
    server.roles = {"supplier" if hello == SUPPLY else "buyer"}
    server.turns = [[RICE, types.LiveServerMessage(tool_call={"function_calls": [
        {"id": "bad", "name": name, "args": args},
    ]})]]
    with server.http.websocket_connect(PATH, headers=HEADERS) as ws:
        ws.send_json(hello)
        assert ws.receive_json()["type"] == "ready"
        assert ws.receive_json()["type"] == "transcript"
        assert ws.receive_json()["state"] == "started"
        assert ws.receive_json()["state"] == "completed"
        assert ws.receive_json()["type"] == "notice"
        ws.send_text("stop")
        assert ws.receive_json()["type"] == "transcript"
        closed(ws, 1000)
    response, = server.responses
    assert "2 to 12" in response.response["error"]
