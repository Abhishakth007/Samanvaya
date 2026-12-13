"""Check recovery when native speech asks for more details without emitting a tool."""
import asyncio
from unittest.mock import AsyncMock

import pytest
from fastapi import WebSocketException

from samanvaya.intelligence import listing_recovery, live_scope
from samanvaya.intelligence.live_scope import Decision, LiveScope
from samanvaya.intelligence.live_tools import LiveTools
from samanvaya.product.ports import RequestContext

SUPPLIER = RequestContext("caller", "shop", frozenset({"supplier"}), frozenset({"store"}))
ARGS = {"supplier_name": "Apple", "product_name": "Basmati rice", "quantity": "100", "unit": "kg"}


@pytest.mark.parametrize("verdict", [Decision.ALLOW, Decision.DENY, Decision.UNAVAILABLE])
def test_only_checked_suggestions_reach_the_form(monkeypatch, verdict):
    async def run():
        extract = AsyncMock(return_value=ARGS)
        check = AsyncMock(return_value=verdict)
        monkeypatch.setattr(listing_recovery, "recover_listing", extract)
        monkeypatch.setattr(live_scope, "check_scope", check)
        emit = AsyncMock()
        scope = LiveScope("supplier", emit, streaming=True)
        tools = LiveTools(SUPPLIER, lambda: SUPPLIER, emit, side="supplier")
        scope.hear("My store is Apple, I have 100 kg Basmati rice")
        scope.start_recovery()
        scope.start_recovery()
        await tools.recover(await scope.recovery)
        extract.assert_awaited_once()
        assert check.await_args.args[3] == {"tools": [{"name": "fill_listing", "args": ARGS}]}
        if verdict == Decision.ALLOW:
            updates = [ev.args[0] for ev in emit.await_args_list]
            assert [ev["fields"] for ev in updates if ev["type"] == "supplier_draft"] == [ARGS]
            assert any(ev.get("agent") == "manager" and ev["state"] == "completed" for ev in updates)
            assert tools.count == 1
        else:
            emit.assert_not_called()

    asyncio.run(run())


def test_never_recover_a_buyer_interrupted_or_already_handled_turn(monkeypatch):
    async def run():
        extract = AsyncMock(return_value=ARGS)
        monkeypatch.setattr(listing_recovery, "recover_listing", extract)
        for side, called in [("buyer", False), ("supplier", True), ("supplier", False)]:
            scope = LiveScope(side, AsyncMock(), streaming=True)
            scope.hear("100 kg Basmati rice")
            scope.saw_tool = called
            scope.start_recovery()
            if side == "buyer" or called:
                assert scope.recovery is None
            else:
                assert scope.recovery is not None
                scope.interrupt()
                assert scope.recovery is None
            await asyncio.sleep(0)
        extract.assert_not_called()

    asyncio.run(run())


def test_no_recovery_into_a_batch_or_after_access_change():
    async def run():
        emit = AsyncMock()
        tools = LiveTools(SUPPLIER, lambda: None, emit, side="supplier")
        tools.batch_active = True
        await tools.recover(ARGS)
        emit.assert_not_called()
        tools.batch_active = False
        with pytest.raises(WebSocketException):
            await tools.recover(ARGS)
        assert all(call.args[0]["type"] != "supplier_draft" for call in emit.await_args_list)

    asyncio.run(run())
