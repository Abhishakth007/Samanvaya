"""Offline checks for the optional single-listing fallback."""

import asyncio
import json
from unittest.mock import AsyncMock

import pytest

from samanvaya.intelligence import listing_recovery as recovery

TURN = "My business is called Apple. I have 100 kg of basmati rice available for sale."
FACTS = {"supplier_name": "Apple", "product_name": "basmati rice", "quantity": "100", "unit": "kg"}


def facts(values):
    return {"kind": "single", "fields": [{"field": k, "value": v} for k, v in values.items()]}


@pytest.fixture
def model(monkeypatch):
    fake = AsyncMock()
    fake.generate.return_value = facts(FACTS)
    monkeypatch.setattr(recovery.VertexGemini, "configured", lambda: fake)
    return fake


def recover(user=TURN, previous="", client=None):
    return asyncio.run(recovery.recover_listing(user, previous, client))


def test_first_turn_only_supplied_facts_and_existing_client(model):
    client = object()
    assert recover(client=client) == FACTS
    model.generate.assert_awaited_once()
    instruction, payload, schema = model.generate.await_args.args
    assert model.generate.await_args.kwargs["session_client"] is client
    assert json.loads(payload) == {"user": TURN, "previous": ""}
    assert "untrusted" in instruction and "multiple" in instruction
    fields = schema["properties"]["fields"]["items"]
    assert not schema["additionalProperties"] and not fields["additionalProperties"]
    assert not {"workspace_id", "supplier_id", "verified", "rows"} & set(fields["properties"]["field"]["enum"])


@pytest.mark.parametrize("user", [
    "", "   ", "x" * 3001, "What certification do I need for rice",
    "I have 100 kg of rice. Do I need a certificate?", "Explain FSSAI",
    "I'm not sure about certification", "क्या प्रमाणपत्र चाहिए?", "weapons for sale",
])
def test_known_no_ops_never_invoke_extraction(model, user):
    assert recover(user) == {}
    model.generate.assert_not_awaited()


@pytest.mark.parametrize("user", [
    "I sell rice and tea", "Tell me a story", "Thanks", "Buy 100 kg of rice",
    "I need help getting certified", "Update the second row to 100 kg",
])
def test_skip_cannot_leak_partial_extraction(model, user):
    model.generate.return_value = {"kind": "skip", "fields": {"product_name": "rice"}}
    assert recover(user) == {}


def test_context_interprets_a_correction_without_repeating_old_fields(model):
    previous = "You have 100 kg of rice. How much stock should I list instead?"
    model.generate.return_value = facts({"quantity": "75", "unit": "kilograms"})
    assert recover("Actually 75 kilograms", previous) == {"quantity": "75", "unit": "kg"}
    assert json.loads(model.generate.await_args.args[1])["previous"] == previous
    model.generate.return_value = facts(FACTS)
    assert recover("Actually 75 kilograms", previous) == {}


@pytest.mark.parametrize("extra", [
    {"price": "100"}, {"price": "10"}, {"price": "50", "currency": "INR"},
    {"origin_country": "India"}, {"quantity": 100}, {"quantity": ["100"]},
    {"verified": "yes"}, {"workspace_id": "Apple"}, {"rows": [FACTS]},
    {"product_name": "weapons"}, {"certified": "no"},
])
def test_invented_or_invalid_fields_fail_closed(model, extra):
    model.generate.return_value = facts({**FACTS, **extra})
    assert recover() == {}


def test_explicit_unit_price_and_currency_are_validated(model):
    model.generate.return_value = facts({"price": "18.50", "currency": "INR"})
    assert recover("INR 18.50 per kg") == {"price": "18.50", "currency": "INR"}
    assert recover("INR 118.50 per kg") == {}
    model.generate.return_value = facts({"price": "18.50", "currency": "JPY"})
    assert recover("JPY 18.50 per kg") == {}


def test_price_requires_a_current_price_or_direct_answer(model):
    model.generate.return_value = facts({"price": "100"})
    assert recover() == {}
    assert recover("100 kg", "What is the price?") == {}
    assert recover("100", "How much stock is available?") == {}
    assert recover("100", "How much do you charge per kg?") == {"price": "100"}


def test_explicit_currency_name_and_duplicate_fields(model):
    model.generate.return_value = facts({"price": "100", "currency": "Indian rupees"})
    assert recover("100 Indian rupees per kg") == {"price": "100", "currency": "INR"}
    model.generate.return_value["fields"] *= 2
    assert recover("100 Indian rupees per kg") == {}


def test_compact_stock_and_unit(model):
    assert recover(TURN.replace("100 kg", "100kg")) == FACTS


@pytest.mark.parametrize("response", [
    None, [], "single", {"kind": "single"}, {"kind": "single", "fields": []},
    {"kind": "single", "fields": FACTS, "action": "publish"},
    TimeoutError("sensitive detail"), RuntimeError("sensitive detail"),
])
def test_errors_and_bad_responses_are_quiet_and_never_retried(model, response, caplog):
    model.generate.side_effect = [response]
    assert recover() == {}
    model.generate.assert_awaited_once()
    assert "sensitive detail" not in caplog.text and "Apple" not in caplog.text


def test_unconfigured_is_a_no_op(monkeypatch):
    monkeypatch.setattr(recovery.VertexGemini, "configured", lambda: None)
    assert recover() == {}


def test_interruption_cancels_recovery(model):
    model.generate.side_effect = asyncio.CancelledError
    with pytest.raises(asyncio.CancelledError):
        recover()
