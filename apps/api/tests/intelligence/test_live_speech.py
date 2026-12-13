"""Parallel preparation cannot bypass the output guard or replay a stale turn."""
import asyncio
import io
import wave
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from samanvaya.intelligence import live_scope
from samanvaya.intelligence.live_scope import Decision, LiveScope
from samanvaya.intelligence.live_speech import _pcm, quick_reply

USER = "Who has Basmati rice in stock?"
ITEM = dict(supplier_name="Apple", product_name="Basmati Rice", marketplace=True, quantity="100",
            unit="KG", currency="INR", unit_price="100.00", lead_days=7)
RESULT = dict(status="catalogue", offers=[ITEM], match_count=1, missing=["quantity"])
RESPONSE = SimpleNamespace(id="abc", name="lookup_catalogue", response=RESULT)


def test_only_routine_lookups_use_the_exact_listing():
    text = quick_reply(USER, "lookup_catalogue", RESULT)
    assert "Apple lists 100 kg of Basmati Rice at 100 rupees per kg" in text
    assert "7-day" in text and "marketplace" in text
    assert quick_reply(USER, "lookup_catalogue", dict(RESULT, match_count=2)) is None
    assert quick_reply(USER, "lookup_catalogue", dict(RESULT, missing=["destination"])) is None
    assert quick_reply(USER, "search_offers", RESULT) is None
    assert quick_reply("चावल का stock है?", "lookup_catalogue", RESULT) is None
    assert quick_reply("Compare the suppliers", "lookup_catalogue", RESULT) is None
    assert quick_reply(USER, "lookup_catalogue", dict(RESULT, offers=[{}])) is None
    assert quick_reply(USER, "lookup_catalogue", dict(RESULT, offers=[], match_count=0)).startswith("I found no")


def test_missing_supplier_fields_use_only_fixed_questions():
    result = dict(status="needs_input", missing=["price"], fields={"product_name": "private"})
    assert quick_reply("I have rice", "fill_listing", result) == "What's your price per unit?"
    assert quick_reply("I have rice", "fill_listing", dict(result, invalid={"price": "error"})) is None
    assert quick_reply("I have rice", "fill_listing", dict(result, status="ready_for_review")) is None


@pytest.mark.parametrize("rate", [24000, 16000])
def test_tts_playback_is_only_raw_mono_24khz(rate):
    out = io.BytesIO()
    data = b"\x01\x00" * 400
    with wave.open(out, "wb") as stream:
        stream.setparams((1, 2, rate, 0, "NONE", ""))
        stream.writeframes(data)
    if rate == 24000:
        assert _pcm(out.getvalue()) == data
    else:
        with pytest.raises(ValueError):
            _pcm(out.getvalue())


@pytest.mark.parametrize("decision", [Decision.DENY, Decision.UNAVAILABLE, Decision.ALLOW])
def test_no_audio_or_caption_before_decision_and_no_duplicate(monkeypatch, decision):
    async def run():
        ws = AsyncMock()
        scope = LiveScope("buyer", ws.send_json)
        scope.hear(USER)
        ready, approve = asyncio.Event(), asyncio.Event()

        async def speech(text):
            ready.set()
            return b"prepared"

        async def check(side, previous, user, proposal, client):
            assert user == USER and proposal == {"reply": quick_reply(USER, RESPONSE.name, RESULT)}
            await approve.wait()
            return decision

        monkeypatch.setattr(live_scope, "check_scope", check)
        monkeypatch.setattr(live_scope, "synthesize", speech)
        scope.on_result(ws)(RESPONSE)
        await asyncio.wait_for(ready.wait(), 1)
        ws.send_bytes.assert_not_called()
        ws.send_json.assert_not_called()
        scope.buffer("Unchecked duplicate", b"native")
        approve.set()
        await scope.release(ws, True)
        ws.send_json.assert_awaited_once()
        event = ws.send_json.await_args.args[0]
        if decision is Decision.ALLOW:
            ws.send_bytes.assert_awaited_once_with(b"prepared")
            assert event["text"] == scope.previous and "Apple" in scope.previous
        else:
            assert event["redirect"] and "Apple" not in event["text"]
            ws.send_bytes.assert_not_called()
    asyncio.run(run())


def test_native_fallback_must_pass_a_fresh_check(monkeypatch):
    async def run():
        ws = AsyncMock()
        scope = LiveScope("buyer", ws.send_json)
        scope.hear(USER)
        checker = AsyncMock(side_effect=[Decision.ALLOW, Decision.DENY])
        monkeypatch.setattr(live_scope, "check_scope", checker)
        monkeypatch.setattr(live_scope, "synthesize", AsyncMock(return_value=None))
        scope.on_result(ws)(RESPONSE)
        scope.buffer("Ronaldo is a footballer", b"denied")
        await scope.release(ws, True)
        assert checker.await_count == 2
        assert checker.await_args.args[3]["reply"] == "Ronaldo is a footballer"
        ws.send_bytes.assert_not_called()
        assert ws.send_json.await_args.args[0]["redirect"]
    asyncio.run(run())


@pytest.mark.parametrize("cancel", [False, True])
def test_interrupt_discards_speech_and_late_tool_results(monkeypatch, cancel):
    async def run():
        ws = AsyncMock()
        scope = LiveScope("buyer", ws.send_json)
        scope.hear(USER)
        started = asyncio.Event()

        async def slow(text):
            started.set()
            await asyncio.Future()

        monkeypatch.setattr(live_scope, "check_scope", AsyncMock(return_value=Decision.ALLOW))
        monkeypatch.setattr(live_scope, "synthesize", slow)
        prepare = scope.on_result(ws)
        prepare(RESPONSE)
        task = scope.quick
        await asyncio.wait_for(started.wait(), 1)
        if cancel:
            scope.cancel_calls(["abc"])
        else:
            scope.hear("Now I need flour")
        await asyncio.gather(task, return_exceptions=True)
        prepare(RESPONSE)
        assert task.cancelled() and scope.quick is None
        ws.send_bytes.assert_not_called()
        ws.send_json.assert_not_called()
    asyncio.run(run())


def test_text_only_skips_synthesis_but_keeps_full_check(monkeypatch):
    async def run():
        ws = AsyncMock()
        scope = LiveScope("buyer", ws.send_json, audio_enabled=False)
        scope.hear(USER)
        check = AsyncMock(return_value=Decision.ALLOW)
        tts = AsyncMock()
        monkeypatch.setattr(live_scope, "check_scope", check)
        monkeypatch.setattr(live_scope, "synthesize", tts)
        scope.on_result(ws)(RESPONSE)
        await scope.quick
        check.assert_awaited_once()
        tts.assert_not_called()
        ws.send_bytes.assert_not_called()
        assert "Apple" in ws.send_json.await_args.args[0]["text"]
    asyncio.run(run())
