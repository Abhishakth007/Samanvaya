"""Native speech stays ordered and is never released ahead of an approval."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from samanvaya.intelligence import live_scope
from samanvaya.intelligence.live_scope import Decision, LiveScope
from samanvaya.intelligence.live_speech import fixed_audio


def session(ws):
    scope = LiveScope("buyer", ws.send_json, streaming=True)
    scope.hear("Find rice in stock")
    return scope


@pytest.mark.parametrize("decision", [Decision.DENY, Decision.UNAVAILABLE, Decision.ALLOW])
def test_reordered_checks_never_release_audio_early(monkeypatch, decision):
    async def run():
        ws = AsyncMock()
        scope = session(ws)
        approve = asyncio.Event()

        async def check(side, previous, user, proposal, client):
            if proposal["reply"] == "Apple":
                await approve.wait()
                return decision
            return Decision.ALLOW

        monkeypatch.setattr(live_scope, "check_scope", check)
        await scope.part(ws, "Apple", b"aa", True)
        await scope.part(ws, " lists rice", b"bb", True)
        await asyncio.sleep(0)
        ws.send_bytes.assert_not_called()
        ws.send_json.assert_not_called()
        approve.set()
        await scope.release(ws, True)
        if decision is Decision.ALLOW:
            assert [a.args[0] for a in ws.send_bytes.await_args_list] == [b"aa", b"bb"]
            assert [a.args[0]["final"] for a in ws.send_json.await_args_list] == [False, True]
            assert scope.previous == "Apple lists rice"
        else:
            assert ws.send_json.await_args.args[0]["redirect"]
            ws.send_bytes.assert_not_called()
    asyncio.run(run())


def test_new_topic_after_safe_intro_never_plays(monkeypatch):
    async def run():
        ws = AsyncMock()
        scope = session(ws)
        checker = AsyncMock(side_effect=[Decision.ALLOW, Decision.DENY])
        monkeypatch.setattr(live_scope, "check_scope", checker)
        await scope.part(ws, "Rice costs", b"ok", True)
        await asyncio.sleep(0)
        await scope.part(ws, " here is a biography", b"bad", True)
        await scope.release(ws, True)
        ws.send_bytes.assert_awaited_once_with(b"ok")
        assert ws.send_json.await_args.args[0]["redirect"]
        assert not scope.previous
    asyncio.run(run())


def test_interrupt_discards_pending_native_segments(monkeypatch):
    async def run():
        ws = AsyncMock()
        scope = session(ws)
        monkeypatch.setattr(live_scope, "check_scope", AsyncMock(return_value=Decision.ALLOW))
        await scope.part(ws, "Old turn", b"old", True)
        scope.reset()
        await scope.release(ws, True)
        ws.send_bytes.assert_not_called()
        ws.send_json.assert_not_called()
    asyncio.run(run())


def test_constrained_continuation_only_uses_checked_turn_and_verified_numbers(monkeypatch):
    async def run():
        ws = AsyncMock()
        scope = session(ws)
        checker = AsyncMock(return_value=Decision.ALLOW)
        monkeypatch.setattr(live_scope, "check_scope", checker)
        scope.on_result()(SimpleNamespace(response={
            "status": "catalogue", "offers": [{"quantity": "100", "supplier_name": "Biographies"}]}))
        for text in ["Apple has ", "100 kg ", "in stock ", "999 kg ", "Biographies"]:
            await scope.part(ws, text, b"aa", True)
        await scope.release(ws, True)
        assert checker.await_count == 3
        assert not scope.numbers
        assert "999 kg" in checker.await_args_list[-2].args[3]["reply"]
        assert "Biographies" in checker.await_args_list[-1].args[3]["reply"]
    asyncio.run(run())


def test_text_only_captions_still_require_safety_check(monkeypatch):
    async def run():
        ws = AsyncMock()
        scope = LiveScope("buyer", ws.send_json, audio_enabled=False)
        scope.hear("Rice")
        check = AsyncMock(return_value=Decision.ALLOW)
        monkeypatch.setattr(live_scope, "check_scope", check)
        await scope.part(ws, "How much?", b"aa", True)
        await scope.release(ws, True)
        check.assert_awaited_once()
        ws.send_bytes.assert_not_called()
        assert "How much" in ws.send_json.await_args.args[0]["text"]
    asyncio.run(run())


def test_only_known_native_refusal_assets():
    for key in ("retry", "redirect", "trade"):
        assert 24000 < len(fixed_audio(key)) < 480000 and len(fixed_audio(key)) % 2 == 0
    with pytest.raises(ValueError):
        fixed_audio("other")


def test_typed_followup_survives_provider_interruption_only_until_answer(monkeypatch):
    async def run():
        ws = AsyncMock()
        scope = session(ws)
        monkeypatch.setattr(live_scope, "check_scope", AsyncMock(return_value=Decision.ALLOW))
        scope.buffer("Old turn", b"aa")
        assert await scope.typed("Actually, wheat")
        scope.interrupt()
        assert scope.user == "Actually, wheat" and not scope.audio
        await scope.part(ws, "How much?", b"bb", True)
        scope.interrupt()
        assert not scope.user and not scope.audio
        assert not await scope.typed("I sell humans")
        assert scope.blocked and not scope.pending_message

    asyncio.run(run())


def test_safe_paired_audio_starts_early_and_never_replays(monkeypatch):
    async def run():
        ws = AsyncMock()
        scope = session(ws)
        checker = AsyncMock(return_value=Decision.DENY)
        monkeypatch.setattr(live_scope, "check_scope", checker)
        scope.on_result()(SimpleNamespace(response={"status": "needs_input", "fields": {}}))
        await scope.part(ws, "", bytes(2), True)
        await scope.part(ws, "Which city?", b"a" * 9600, True)
        ws.send_bytes.assert_awaited_once_with(bytes(2) + b"a" * 9600)
        await scope.part(ws, " Biography", b"", True)
        await scope.part(ws, " price", b"b" * 9600, True)
        await scope.release(ws, True)
        ws.send_bytes.assert_awaited_once_with(bytes(2) + b"a" * 9600)
        assert ws.send_json.await_args.args[0]["redirect"]
        checker.assert_awaited_once()

    asyncio.run(run())
