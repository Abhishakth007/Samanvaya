"""Supplier intake and publication through the local store, without model calls."""

import asyncio

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from samanvaya.product import supplier, trade_policy
from samanvaya.product.ports import RequestContext
from samanvaya.product.store import store
from samanvaya.product.supplier_conversation import SupplierConversation, instructions

ROOT = "/api/v1/workspaces/local/catalogue"
GOODS = {
    "supplier_name": "West Mill", "product_name": "Packing paper", "unit": "kg",
    "quantity": "50", "currency": "INR",
}
ORIGIN = {"origin_city": "Pune", "origin_state": "Maharashtra", "origin_country": "India"}
ROUTES = {
    "interstate": "yes", "interstate_days": "3", "international": "yes",
    "export_countries": "Nepal, Bhutan", "international_days": "8",
}
VOICE = {**GOODS, "price": "12", "lead_days": "0"}
OFFER = {
    **GOODS, "supplier_id": "demo", "price_minor": 1200, "lead_days": 0,
    "profile_id": "general", "evidence_ids": [], "attributes": {"colour": "white"},
}


@pytest.fixture
def voice():
    events = []

    async def emit(event):
        events.append(event)

    ctx = RequestContext("local", "local", frozenset({"supplier"}), frozenset({"demo"}))
    session = SupplierConversation(ctx, emit)

    def call(**args):
        return asyncio.run(session.call("fill_listing", args))

    return call, events


def test_one_question_at_a_time_and_only_for_offered_routes(voice):
    call, events = voice
    prompt = instructions().lower()
    assert all(route + " delivery" in prompt for route in ("local", "interstate", "international"))
    assert call(**VOICE)["missing"] == [*ORIGIN, "interstate", "international"]
    assert call(**ORIGIN)["missing"] == ["interstate", "international"]
    assert call(interstate="YES")["missing"] == ["interstate_days", "international"]
    assert call(interstate_days=3)["missing"] == ["international"]
    assert call(international="yes")["missing"] == ["export_countries", "international_days"]
    assert call(export_countries="Nepal, Bhutan")["missing"] == ["international_days"]
    assert all(event["summary"].count("?") == 1 for event in events)
    ready = call(international_days="8")
    assert ready["status"] == "ready_for_review"
    assert ready["fields"] == {**VOICE, **ORIGIN, **ROUTES}
    assert call(interstate="no", international="no")["fields"] == {
        **VOICE, **ORIGIN, "interstate": "no", "international": "no",
    }
    assert call(international="yes")["missing"] == ["export_countries", "international_days"]
    assert call(export_countries="ALL", international_days=0)["fields"]["export_countries"] == "all"


def test_corrections_clear_obsolete_errors_and_reconfirm_declined_routes(voice):
    call, _ = voice
    call(**VOICE, **ORIGIN, **ROUTES)
    assert call(international_days="-2")["invalid"]
    assert call(international="no")["status"] == "ready_for_review"
    assert call(international_days="5")["missing"] == ["international"]
    assert call(international="yes")["missing"] == ["export_countries"]
    assert call(export_countries="Nepal")["status"] == "ready_for_review"
    conflict = call(interstate_days="4", interstate="no")
    assert conflict["missing"] == ["interstate"]
    assert "interstate_days" not in call(interstate="no")["fields"]


@pytest.fixture
def http(monkeypatch):
    monkeypatch.setenv("SAMANVAYA_LOCAL", "1")
    monkeypatch.delenv("K_SERVICE", raising=False)
    store.reset()
    app = FastAPI()
    app.include_router(supplier.router)
    with TestClient(app, headers={"Authorization": "Bearer local"}) as client:
        yield client
    store.reset()


def publish(http, draft):
    return http.post(f"{ROOT}/{draft['offer_id']}/publish", json={
        "draft_id": draft["draft_id"], "expected_revision": None,
    })


@pytest.mark.parametrize("key,value", [
    ("origin_city", "Pune\nMumbai"), ("origin_country", "unknown"), ("origin_state", "4"),
    ("interstate", "sometimes"), ("international", True), ("interstate_days", "3.5"),
    ("international_days", "36501"), ("export_countries", "Nepal,,Bhutan"),
    ("export_countries", "all, Nepal"),
])
def test_invalid_corrections_are_retracted_and_rejected_on_save(voice, http, key, value):
    call, _ = voice
    call(**VOICE, **ORIGIN, **ROUTES)
    correction = call(**{key: value})
    assert key in correction["missing"] and key in correction["invalid"]
    assert correction["summary"].count("?") == 1
    assert key not in correction["fields"]
    attributes = {**ORIGIN, **ROUTES, key: value}
    assert http.post(ROOT, json={**OFFER, "attributes": attributes}).status_code == 422
    assert not store.list("local", "offer_drafts")


@pytest.mark.parametrize("attributes", [
    {"interstate": "yes"}, {"interstate_days": "7"},
    {"international": "yes", "international_days": "5"},
    {"international": "no", "export_countries": "all"},
])
def test_missing_or_contradictory_route_details_block_save_and_publish(http, attributes):
    assert http.post(ROOT, json={**OFFER, "attributes": attributes}).status_code == 422
    draft = http.post(ROOT, json=OFFER).json()
    stored = store.get("local", "offer_drafts", draft["draft_id"])
    stored["offer"]["attributes"] = attributes
    store.put("local", "offer_drafts", draft["draft_id"], stored)
    assert publish(http, draft).status_code == 422
    assert not store.list("local", "offers")


@pytest.mark.parametrize("delivery", [{}, ORIGIN, {**ORIGIN, **ROUTES}])
def test_flat_attributes_round_trip_without_assuming_coverage(http, delivery):
    attrs = {**OFFER["attributes"], **delivery}
    draft = http.post(ROOT, json={**OFFER, "attributes": attrs}).json()
    assert draft["attributes"] == attrs
    published = publish(http, draft).json()
    assert published["attributes"] == attrs and published["lead_days"] == 0
    assert http.get(ROOT).json() == [published]


@pytest.mark.parametrize("name", ["humans", "kids", "weapons"])
def test_refused_turn_does_not_modify_or_echo_draft(voice, http, name):
    call, events = voice
    call(product_name="Kids shoes")
    result = call(product_name=name, quantity="500")
    assert result["status"] == "refused" and result["error"] == trade_policy.REFUSAL
    assert events[-1] == {"type": "notice", "message": trade_policy.REFUSAL}
    assert call()["fields"] == {"product_name": "Kids shoes"}
    for change in ({"product_name": name}, {"attributes": {"description": name}}):
        response = http.post(ROOT, json={**OFFER, **change})
        assert response.status_code == 422 and response.json()["detail"] == trade_policy.REFUSAL
    assert not store.list("local", "offer_drafts")


def test_recheck_stored_draft_and_visibility_before_exposure(http):
    draft = http.post(ROOT, json=OFFER).json()
    stored = store.get("local", "offer_drafts", draft["draft_id"])
    stored["offer"]["product_name"] = "humans"
    store.put("local", "offer_drafts", draft["draft_id"], stored)
    response = publish(http, draft)
    assert response.status_code == 422 and response.json()["detail"] == trade_policy.REFUSAL
    assert not store.list("local", "offers")
    row = publish(http, http.post(ROOT, json=OFFER).json()).json()
    row["product_name"] = "weapons"
    store.put("local", "offers", row["offer_id"], row)
    assert http.get(ROOT).json() == []
    url = f"{ROOT}/{row['offer_id']}/marketplace"
    response = http.put(url, json={"listed": True, "expected_revision": row["source_revision"]})
    assert response.status_code == 422 and response.json()["detail"] == trade_policy.REFUSAL
    assert not store.list("_marketplace", "listings")
    # Even an unsafe historical listing can still be withdrawn.
    store.put("local", "offers", row["offer_id"], {**row, "marketplace": True})
    withdrawn = http.put(url, json={"listed": False, "expected_revision": row["source_revision"]})
    assert withdrawn.status_code == 200 and not withdrawn.json()["marketplace"]
