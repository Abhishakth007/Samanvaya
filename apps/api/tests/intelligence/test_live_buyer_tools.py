"""Buyer Live instructions and per-message execution, without model or store access."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from google.genai import types

from samanvaya.intelligence.live_tools import LiveTools, declaration, instructions
from samanvaya.product.evidence_policy import VERIFIED_CERTIFICATE
from samanvaya.product.ports import RequestContext


def test_buyer_brief_uses_real_tools_and_preserves_decision_boundaries():
    brief = " ".join(instructions().split())
    tools = {tool.name for tool in declaration().function_declarations}
    assert all(name in brief for name in tools)
    assert VERIFIED_CERTIFICATE in brief and "required_evidence" in brief
    assert "Issuer verification is unavailable" in brief
    assert "delivery_days only when delivery_status is estimated" in brief
    assert "lead_days is local only" in brief
    assert "separate buyer approval" in brief and "unsent RFQ" in brief
    assert "review only" in brief and "offer_number" in brief


def call(identifier, name="search_offers", **args):
    return types.FunctionCall(id=identifier, name=name, args=args)


def run_messages(messages, results):
    async def run():
        ctx = RequestContext("buyer", "workspace", frozenset({"buyer"}), frozenset())
        emit, recheck = AsyncMock(), Mock(return_value=ctx)
        tools = LiveTools(ctx, recheck, emit)
        tools.conversation.call = AsyncMock(side_effect=results)
        delivered = []
        done = asyncio.Event()

        async def send(*, function_responses):
            delivered.extend(function_responses)
            if tools.queue.empty():
                done.set()

        for calls in messages:
            tools.enqueue(calls)
        task = asyncio.create_task(tools.run(SimpleNamespace(send_tool_response=send)))
        try:
            await asyncio.wait_for(done.wait(), timeout=3)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        assert not tools.pending
        assert tools.conversation.call.await_count == recheck.call_count == len(results)
        return delivered, [event.args[0] for event in emit.await_args_list]

    return asyncio.run(run())


def test_identical_buyer_calls_share_one_visible_check_but_reply_to_both_ids():
    replies, events = run_messages([[
        call("a", product="Tea", quantity="20"),
        call("b", quantity="20", product="Tea"),
    ]], [{"status": "needs_input", "offers": [], "missing": ["destination"]}])
    assert [reply.id for reply in replies] == ["a", "b"]
    assert replies[0].response == replies[1].response
    assert "catalogue" in replies[0].response["specialist_checks"]
    assert [event["state"] for event in events if event["type"] == "tool"] == ["started", "completed"]
    assert [event["state"] for event in events if event.get("agent") == "manager"] == [
        "started", "completed",
    ]


def test_corrections_and_later_refreshes_always_recheck_even_with_identical_arguments():
    replies, _ = run_messages([
        [call("a", quantity="20"), call("b", quantity="80"), call("c", quantity="20")],
        [call("d", quantity="20")],
    ], [{"summary": text} for text in ("first", "changed", "reverted", "fresh")])
    assert [r.response["summary"] for r in replies] == ["first", "changed", "reverted", "fresh"]


def test_review_duplicate_does_not_reopen_and_boolean_cannot_reuse_integer_selection():
    replies, _ = run_messages([[
        call("a", "review_offer", offer_number=1),
        call("b", "review_offer", offer_number=1),
        call("c", "review_offer", offer_number=True),
    ]], [{"status": "review_requested"}, {"status": "invalid_offer"}])
    assert [r.response["status"] for r in replies] == [
        "review_requested", "review_requested", "invalid_offer",
    ]
