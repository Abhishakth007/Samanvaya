"""The supplier voice tool may only fill an unsaved form in the active workspace."""

import asyncio
import json
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import HTTPException
from google.genai import types

from samanvaya.product.ports import RequestContext
from samanvaya.product.store import store
from samanvaya.product.supplier_conversation import SupplierConversation, declaration, instructions

SUPPLIER = RequestContext("uid1", "workspace1", frozenset({"supplier"}), frozenset({"mill"}))
LOCAL = {
    "origin_city": "Karnal", "origin_state": "Haryana", "origin_country": "India",
    "interstate": "no", "international": "no",
}
LISTING = {
    "supplier_name": "River Mill", "product_name": "Basmati Rice", "quantity": "100",
    "unit": "KG", "price": "100.00", "currency": "INR", "lead_days": "7", **LOCAL,
}


def day(offset):
    return (datetime.now(UTC).date() + timedelta(days=offset)).isoformat()


@pytest.fixture
def draft(monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("Filling an unsaved listing must not access storage.")

    for method in ("get", "put", "list", "atomic", "upload", "download"):
        monkeypatch.setattr(store, method, unexpected)
    events = []

    async def emit(event):
        events.append(event)

    conversation = SupplierConversation(SUPPLIER, emit)

    def call(**args):
        return asyncio.run(conversation.call("fill_listing", args))

    return call, events


def test_only_incremental_listing_tool_is_declared():
    tool = declaration()
    assert isinstance(tool, types.Tool)
    function, = tool.function_declarations
    assert function.name == "fill_listing"
    assert not function.parameters.required
    props = function.parameters.properties
    assert set(props) == set(LISTING) | {
        "profile_id", "expires_on", "interstate_days", "international_days", "export_countries",
    }
    assert set(props["interstate"].enum) == set(props["international"].enum) == {"yes", "no"}
    assert all(prop.type == types.Type.STRING for prop in props.values())
    assert set(props["profile_id"].enum) == {"general", "food", "textiles"}
    prompt = instructions().lower()
    assert "workspace" in prompt and "fill_listing" in prompt and "review" in prompt


def test_snapshots_only_contain_stated_fields_and_corrections(draft):
    call, events = draft
    partial = call(product_name="Basmati Rice", quantity="100", unit="KG")
    assert partial["status"] == "needs_input"
    assert partial["missing"] == [
        "supplier_name", "price", "currency", "origin_city", "origin_state", "origin_country",
        "lead_days", "interstate", "international",
    ]
    assert events[0] == {
        "type": "supplier_draft", "fields": {"product_name": "Basmati Rice", "quantity": "100", "unit": "KG"},
        "missing": partial["missing"], "summary": partial["summary"],
    }
    ready = call(supplier_name=" River Mill ", price="100.00", currency="inr", lead_days="7", **LOCAL)
    assert ready["status"] == "ready_for_review"
    assert not ready["missing"] and not ready["invalid"]
    assert events[-1]["fields"] == LISTING
    assert "workspace" in ready["summary"].lower()
    assert "review" in ready["summary"].lower()
    expires = day(20)
    result = call(profile_id="General", quantity="80.5", price="98.75", expires_on=expires)
    assert result["fields"] == {
        **LISTING, "profile_id": "general", "quantity": "80.5", "price": "98.75",
        "expires_on": expires,
    }
    assert "expires_on" not in call(expires_on="")["fields"]
    assert events[0]["fields"]["quantity"] == "100"
    assert events[1]["fields"] == LISTING
    assert "workspace1" not in json.dumps(events) and "uid1" not in json.dumps(events)


@pytest.mark.parametrize("key,value", [
    ("supplier_name", "   "), ("product_name", "X" * 201), ("unit", "X" * 41),
    ("quantity", "-10"), ("quantity", "100 KG"), ("quantity", "0.1234567891"),
    ("price", "NaN"), ("price", "1e3"), ("price", "100.001"), ("price", "90071992547409.92"),
    ("currency", "rupees"), ("lead_days", "3.5"), ("lead_days", "36501"), ("lead_days", True),
    ("profile_id", "rice"), ("expires_on", "2030-02-29"), ("expires_on", day(-1)),
    ("expires_on", "20301201"),
])
def test_invalid_correction_is_retracted_until_fixed(draft, key, value):
    call, events = draft
    original = {**LISTING, "profile_id": "food", "expires_on": day(90)}
    call(**original)
    result = call(**{key: value})
    assert result["status"] == "needs_input" and key in result["invalid"]
    assert key not in events[-1]["fields"]
    assert (key in result["missing"]) == (key in LISTING)
    assert events[0]["fields"] == original
    assert call(**{key: original[key]})["status"] == "ready_for_review"


def test_price_before_currency_and_zero_values(draft):
    call, events = draft
    assert call(price="1.250")["fields"] == {"price": "1.250"}
    assert "price" in call(currency="JPY")["missing"]
    assert call(currency="KWD")["fields"] == {"price": "1.250", "currency": "KWD"}
    result = call(**{**LISTING, "lead_days": 0, "price": "0", "quantity": "0"})
    assert not result["missing"]
    assert all(isinstance(v, str) for v in events[-1]["fields"].values())


def test_role_tool_and_workspace_isolation(draft):
    call, events = draft
    buyer = RequestContext("uid2", "workspace1", frozenset({"buyer"}), frozenset())
    with pytest.raises(HTTPException) as exc:
        asyncio.run(SupplierConversation(buyer, events.append).call("fill_listing", LISTING))
    assert exc.value.status_code == 403
    other = RequestContext("uid1", "workspace2", SUPPLIER.roles, SUPPLIER.supplier_ids)

    async def emit(event):
        events.append(event)

    session = SupplierConversation(other, emit)
    for key in ("supplier_id", "workspace_id", "evidence_ids", "approved", "observed_at"):
        with pytest.raises(ValueError):
            call(**{key: "unexpected", "product_name": "Unauthorized"})
    for name in ("publish_offer", "search_offers", "review_offer", "lookup_catalogue"):
        with pytest.raises(ValueError):
            asyncio.run(session.call(name, {}))
    assert not events
    assert call(**LISTING)["fields"] == LISTING
    result = asyncio.run(session.call("fill_listing", {"unit": "mW"}))
    assert result["fields"] == {"unit": "mW"}
