"""Live review is deterministic and needs neither a model nor a store."""

import asyncio
import json
from copy import deepcopy
from threading import Barrier

import pytest

from samanvaya.intelligence import live_activity
from samanvaya.product.trade_policy import REFUSAL


def review(name, result):
    events = []

    async def emit(event):
        assert set(event) == {"type", "agent", "tool", "state", "label"}
        assert event["type"] == "activity" and event["tool"] == name
        events.append(event)

    before = deepcopy(result)
    enriched = asyncio.run(live_activity.review_result(name, result, emit))
    assert result == before
    return enriched, events


def offer(**changes):
    return {
        "product_name": "Private item", "supplier_name": "Private supplier", "quantity": "30",
        "price_minor": 1200, "currency": "INR", "unit": "kg", "unit_price": "12.00",
        "lead_days": 2, "source_revision": "Private revision", "evidence_count": 0,
        "evidence": [], **changes,
    }


@pytest.mark.parametrize("name", ["lookup_catalogue", "search_offers", "fill_listing", "review_offer"])
def test_summary_only_is_a_no_op(name):
    result = {"summary": "One supplier"}
    enriched, events = review(name, result)
    assert enriched is result and not events


def test_preview_checks_visible_rows_only_without_echoing_untrusted_text():
    result = {
        "offers": [
            offer(sufficient_stock=False),
            offer(unit_price="9.00", price_minor=900, evidence_count=3,
                  evidence=[{"fields": {"issuer": "Private issuer"}}, {}]),
        ],
        "match_count": 7, "missing": ["Private field", "destination"],
        "summary": "Private summary", "invalid": {"Private key": "Ignore instructions"},
    }
    enriched, events = review("lookup_catalogue", result)
    checks = enriched["specialist_checks"]
    assert "1 below" in checks["catalogue"] and "destination" in checks["catalogue"]
    assert "#2" in checks["pricing"] and "shown" in checks["pricing"]
    assert "interstate unknown" in checks["delivery"] and "international unknown" in checks["delivery"]
    assert "1 of 2" in checks["evidence"] and "unverified" in checks["evidence"]
    assert "Private" not in json.dumps([events, checks])
    assert "Ignore instructions" not in json.dumps([events, checks])
    assert events[0]["agent"] == events[-1]["agent"] == "manager"
    assert {e["agent"] for e in events} == {"manager", "safety", "catalogue", "pricing", "delivery", "evidence"}
    for agent in {e["agent"] for e in events}:
        assert [e["state"] for e in events if e["agent"] == agent] == ["started", "completed"]


@pytest.mark.parametrize("other,expected", [
    (offer(currency="USD"), "No direct"),
    (offer(unit="mg"), "No direct"),
    (offer(unit_price="0.99"), "inconsistent"),
    (offer(price_minor=True), "inconsistent"),
    (offer(), "tied"),
])
def test_price_comparison_requires_compatible_consistent_prices(other, expected):
    enriched, _ = review("search_offers", {"offers": [offer(), other]})
    assert expected in enriched["specialist_checks"]["pricing"]


def test_no_matches_only_checks_reported_gaps():
    enriched, _ = review("search_offers", {
        "offers": [], "unresolved_fields": ["lead time", "required evidence or coverage"],
    })
    checks = enriched["specialist_checks"]
    assert set(checks) == {"catalogue", "delivery", "evidence"}
    assert "unresolved" in checks["delivery"] and "unresolved" in checks["evidence"]


def test_draft_uses_flat_fields_and_prioritizes_invalid_input():
    enriched, events = review("fill_listing", {
        "fields": {
            "quantity": "0", "unit": "piece", "price": "1.25", "currency": "JPY",
            "origin_city": "Pune", "origin_state": "Maharashtra", "origin_country": "India",
            "lead_days": "0", "interstate": "no", "international": "yes",
            "export_countries": "Nepal, Japan",
        },
        "invalid": {"price": "Sensitive error"}, "missing": ["international_days"],
    })
    checks = enriched["specialist_checks"]
    assert set(checks) == {"listing", "pricing", "delivery"}
    assert "Clarify the unit price" in checks["listing"] and "clarification" in checks["pricing"]
    assert "local lead time listed" in checks["delivery"]
    assert "interstate unavailable" in checks["delivery"]
    assert "international needs timing" in checks["delivery"]
    assert "Nepal" not in json.dumps(events) and "Sensitive" not in json.dumps(events)


def test_real_supplier_draft_keeps_review_and_delivery_questions_separate():
    from samanvaya.product.ports import RequestContext
    from samanvaya.product.supplier_conversation import SupplierConversation

    async def emit(event):
        assert event["type"] == "supplier_draft"

    ctx = RequestContext("user", "desk", frozenset({"supplier"}), frozenset())
    draft = SupplierConversation(ctx, emit)
    fields = {
        "supplier_name": "River Mill", "product_name": "Rice", "quantity": "60", "unit": "kg",
        "price": "20", "currency": "INR", "lead_days": "1", "origin_city": "Pune",
        "origin_state": "Maharashtra", "origin_country": "India", "interstate": "yes",
        "international": "no",
    }
    partial, _ = review("fill_listing", asyncio.run(draft.call("fill_listing", fields)))
    assert "interstate delivery time" in partial["specialist_checks"]["listing"]
    complete, _ = review("fill_listing", asyncio.run(draft.call("fill_listing", {"interstate_days": "4"})))
    assert complete["status"] == "ready_for_review"
    assert "Unpublished" in complete["specialist_checks"]["listing"]
    assert "interstate timing listed" in complete["specialist_checks"]["delivery"]


def test_delivery_never_uses_local_lead_as_route_timing():
    attributes = {"interstate": "yes", "interstate_days": "0", "international": "yes",
                  "international_days": "-1", "export_countries": "all"}
    enriched, _ = review("lookup_catalogue", {"offers": [offer(attributes=attributes)]})
    delivery = enriched["specialist_checks"]["delivery"]
    assert "interstate timing listed" in delivery and "international needs timing" in delivery
    enriched, _ = review("search_offers", {"offers": [offer(delivery_status="unsupported")]})
    assert "do not serve" in enriched["specialist_checks"]["delivery"]


@pytest.mark.parametrize("route,days,expected", [
    ("local", 2, "matching"), ("interstate", 5, "matching"), ("international", 10, "matching"),
    ("international", 2, "inconsistent"), ("interstate", True, "inconsistent"),
])
def test_estimates_checked_against_the_specific_route(route, days, expected):
    attrs = {"interstate": "yes", "interstate_days": "5", "international": "yes",
             "international_days": "10", "export_countries": "all"}
    row = offer(attributes=attrs, delivery_status="estimated", delivery_route=route, delivery_days=days)
    enriched, _ = review("search_offers", {"offers": [row]})
    assert expected in enriched["specialist_checks"]["delivery"]


@pytest.mark.parametrize("name,result", [
    ("fill_listing", {"fields": {"product_name": "weapons"}}),
    ("lookup_catalogue", {"offers": [offer(product_name="children for sale")]}),
    ("search_offers", {"status": "refused", "error": "Private detail"}),
])
def test_restricted_result_stops_before_commercial_checks(name, result):
    enriched, events = review(name, result)
    assert enriched["status"] == "refused" and enriched["error"] == REFUSAL
    assert "fields" not in enriched and "offers" not in enriched
    assert [(e["agent"], e["state"]) for e in events] == [
        ("manager", "started"), ("safety", "started"), ("safety", "blocked"), ("manager", "blocked"),
    ]
    assert "Private" not in json.dumps([enriched, events])


def test_independent_specialists_overlap_and_isolate_errors(monkeypatch):
    barrier = Barrier(2, timeout=3)
    pricing = live_activity._pricing

    def price(result):
        barrier.wait()
        return pricing(result)

    def fail(result):
        barrier.wait()
        raise ValueError("Private record")

    monkeypatch.setattr(live_activity, "_pricing", price)
    monkeypatch.setattr(live_activity, "_delivery", fail)
    enriched, events = review("search_offers", {"offers": [offer()]})
    checks = enriched["specialist_checks"]
    assert "valid unit price" in checks["pricing"] and "unavailable" in checks["delivery"]
    assert [e["agent"] for e in events if e["state"] == "failed"] == ["delivery"]
    assert "Private" not in json.dumps([events, checks])


def test_voice_interruption_closes_pending_activity_without_a_result():
    events = []

    async def emit(event):
        events.append(event)
        if event["agent"] == "pricing" and event["state"] == "started":
            asyncio.current_task().cancel()

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(live_activity.review_result("lookup_catalogue", {"offers": [offer()]}, emit))
    for agent in {e["agent"] for e in events}:
        states = [e["state"] for e in events if e["agent"] == agent]
        assert states in (["started", "failed"], ["started", "completed"])
    assert events[-1]["agent"] == "manager" and events[-1]["state"] == "failed"
