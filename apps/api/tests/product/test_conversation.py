"""Local conversation tools with real manager runs and synthetic supplier data."""

import asyncio
import json
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import HTTPException

from samanvaya.product import sourcing, trade_policy
from samanvaya.product.conversation import Conversation
from samanvaya.product.ports import RequestContext
from samanvaya.product.store import store


BUYER = RequestContext("buyer", "desk", frozenset({"buyer", "supplier"}),
                       frozenset({"mine"}), frozenset({"former"}))
RICE = "Basmati Rice"


def day(offset):
    return (datetime.now(UTC).date() + timedelta(days=offset)).isoformat()


def rice(key="rice", workspace="desk", **changes):
    row = {
        "offer_id": key, "product_name": RICE, "supplier_id": "mill",
        "supplier_name": "River Mill", "unit": "KG", "quantity": "100",
        "profile_id": "general", "profile_version": 1, "attributes": {},
        "currency": "INR", "price_minor": 10000, "lead_days": 7,
        "published_at": datetime.now(UTC).isoformat(), "source_revision": "rice-v1",
        "observed_at": None, "expires_at": None, "evidence_ids": [],
        "evidence_revisions": {}, **changes,
    }
    store.put(workspace, "offers", key, row)
    return row


def request(**changes):
    return {"product": RICE, "quantity": "25", "deadline": day(10), "destination": "Pune", **changes}


@pytest.mark.parametrize("unit", ["kilograms", "Kilogram", "kg", "KG"])
def test_spoken_stock_unit_matches_listing(desk, unit):
    call, _ = desk
    rice()
    result = call(**request(unit=unit))
    assert result["offers"][0]["base_total"] == "2500.00"


@pytest.fixture
def desk(monkeypatch):
    monkeypatch.setenv("SAMANVAYA_LOCAL", "1")
    for name in ("K_SERVICE", "GOOGLE_CLOUD_PROJECT", "TEXT_MODEL"):
        monkeypatch.delenv(name, raising=False)
    store.reset()
    events = []

    async def emit(event):
        if event["type"] == "search_started":
            assert store.get("desk", "runs", event["run_id"])["status"] == "planned"
        events.append(event)

    conversation = Conversation(BUYER, emit)

    def call(name="search_offers", **args):
        return asyncio.run(conversation.call(name, args))

    yield call, events
    store.reset()


def test_live_product_is_already_extracted_but_each_search_rechecks_stock(desk, monkeypatch):
    from unittest.mock import AsyncMock
    from samanvaya.intelligence.service import VertexGemini

    model = AsyncMock()
    model.generate.return_value = "Rice"
    monkeypatch.setattr(VertexGemini, "configured", lambda: model)
    call, events = desk
    rice()
    rice("plain", product_name="Rice")
    result = call(**request(unit="kg", profile="general", currency="INR"))
    assert [row["product_name"] for row in result["offers"]] == [RICE]
    rice(quantity="10", source_revision="rice-v2")
    assert not call(quantity="30")["offers"]
    assert len([event for event in events if event["type"] == "search_started"]) == 2
    model.generate.assert_not_awaited()


def test_rice_lookup_partial_search_followup_and_review(desk):
    call, events = desk
    rice()
    result = call("lookup_catalogue", product="basmati rice")
    assert result["status"] == "catalogue"
    assert result["offers"][0]["unit_price"] == "100.00"
    assert "base_total" not in result["offers"][0]
    assert events[-1]["type"] == "catalogue"
    assert events[-1]["offers"] == [{
        "supplier_name": "River Mill", "product_name": RICE, "unit": "KG",
        "quantity": "100", "price_minor": 10000, "currency": "INR",
        "lead_days": 7, "profile_id": "general", "evidence_count": 0,
        "source_revision": "rice-v1",
    }]
    assert "stock" in result["summary"].lower()
    assert call("review_offer", offer_number=1)["status"] == "invalid_offer"
    partial = call(quantity="12.5", budget="1250.00")
    assert partial["status"] == "needs_input"
    assert set(partial["missing"]) == {"destination", "deadline"}
    assert partial["offers"][0]["base_total"] == "1250.00"
    assert [e["type"] for e in events] == ["catalogue", "catalogue"]
    assert not store.list("desk", "requests")

    result = call(destination="Pune", deadline=day(10))
    started, completed = events[-2:]
    assert [started["type"], completed["type"]] == ["search_started", "search_result"]
    req = started["requirement"]
    assert req == completed["requirement"]
    assert (req["unit"], req["profile_id"], req["currency"]) == ("KG", "general", "INR")
    assert (req["quantity"], req["budget_minor"]) == ("12.5", 125000)
    rid = started["run_id"]
    assert completed["proposal"] == asyncio.run(sourcing.execute(rid, sourcing.Input(), BUYER))
    assert {"manager", "supplier", "evidence", "alternatives"} <= {
        event["agent"] for event in store.list("desk", f"runs/{rid}/events")
    }
    assert result["status"] == "completed"
    assert result["offers"][0]["base_total"] == "1250.00"
    assert "1250.00" in completed["summary"]
    assert {"tax", "freight", "delivery to destination", "stock observation time"} <= set(
        result["unresolved_fields"]
    )
    for number in (0, -1, True, "1", 2):
        assert call("review_offer", offer_number=number)["status"] == "invalid_offer"
    assert events[-1] == completed
    assert call("review_offer", offer_number=1)["status"] == "review_requested"
    assert events[-1] == {"type": "review_offer", "run_id": rid, "offer_id": "rice"}
    assert not store.list("desk", "approvals") and not store.list("desk", "drafts")


def test_followups_keep_buyer_constraints_and_replace_candidates(desk):
    call, events = desk
    rice()
    rice("cheaper", price_minor=9999)
    first = call(**request(budget="2500"))
    assert first["offers"][0]["base_total"] == "2499.75"
    original = events[-1]["requirement"]
    call("review_offer", offer_number=2)
    assert events[-1]["offer_id"] == "rice"
    for args, reason in [
        ({"quantity": "101"}, "partially"),
        ({"quantity": "26"}, "budget"),
        ({"quantity": "10", "deadline": day(2)}, "deadline"),
        ({"deadline": day(12), "required_evidence": ["Quality"]}, "evidence"),
    ]:
        result = call(**args)
        assert result["offers"] == [] and reason in result["summary"]
        assert call("review_offer", offer_number=1)["status"] == "invalid_offer"
    assert call(required_evidence=[])["match_count"] == 2
    assert events[-1]["requirement"]["request_id"] != original["request_id"]
    assert sourcing.current_request(original["request_id"], BUYER) == original


def test_quantity_first_previews_stock_then_rechecks_inferred_units_and_currency(desk):
    call, events = desk
    rice()
    partial = call(product=RICE, quantity="50", budget="5000")
    assert partial["status"] == "needs_input"
    assert set(partial["missing"]) == {"deadline", "destination"}
    assert "INR 5000.00" in events[-1]["summary"]
    assert not store.list("desk", "runs")
    rice(source_revision="new", unit="bag", currency="USD")
    changed = call(deadline=day(10), destination="Pune")
    assert set(changed["missing"]) == {"unit", "currency"}
    assert "base_total" not in changed["offers"][0]
    assert not store.list("desk", "runs")
    assert call(unit="bag", currency="USD")["status"] == "completed"


def test_preliminary_stock_shortfall_and_new_product_clear_previous_review(desk):
    call, events = desk
    rice()
    partial = call(product=RICE, quantity="101")
    assert partial["offers"][0]["sufficient_stock"] is False
    assert "less than" in events[-1]["summary"]
    assert call(**request())["status"] == "completed"
    rice("cable", product_name="Cable", unit="m", price_minor=50)
    preview = call("lookup_catalogue", product="Cable")
    assert "quantity" in preview["missing"]
    assert "Rice" not in json.dumps(preview)
    assert call("review_offer", offer_number=1)["status"] == "invalid_offer"


def test_catalogue_fences_and_freshness(desk):
    call, events = desk
    rice()
    for index, patch in enumerate([
        {"workspace": "elsewhere"}, {"workspace_id": "elsewhere"}, {"status": "draft"},
        {"product_name": "Rice flour"}, {"product_name": "Non-Basmati rice"},
        {"source_revision": ""}, {"published_at": day(2)}, {"observed_at": day(1)},
        {"expires_at": day(-1)}, {"expires_at": "bad"}, {"quantity": "0"},
        {"profile_version": 2},
    ]):
        rice(str(index), supplier_name="Hidden", profile_id="food", **patch)
    result = call("lookup_catalogue", product=RICE)
    assert result["match_count"] == 1 and "Hidden" not in json.dumps([events, result])
    rice(expires_at=day(-1))
    result = call(quantity="12")
    assert not result["offers"]
    assert {"unit", "profile", "currency"} <= set(result["missing"])
    assert not store.list("desk", "requests")


def test_own_supply_cannot_infer_terms_appear_in_results_or_be_reviewed(desk):
    call, events = desk
    rice("own", supplier_id="mine", supplier_name="My own shop", price_minor=10, unit="bag")
    rice("former", supplier_id="former", profile_id="food")
    rice("publisher", published_by=BUYER.uid)
    rice("drafter", drafted_by=BUYER.uid)
    preview = call("lookup_catalogue", product=RICE)
    assert preview["offers"] == []
    assert {"unit", "currency", "profile"} <= set(preview["missing"])
    rice()
    rice("cheapest", supplier_id="mine", supplier_name="My own shop", price_minor=1)
    assert call(quantity="100")["match_count"] == 1
    result = call(destination="Pune", deadline=day(10))
    assert result["match_count"] == 1
    assert events[-1]["requirement"]["unit"] == "KG"
    assert events[-1]["proposal"]["candidate_offer_ids"] == ["rice"]
    assert "My own shop" not in json.dumps([events, result])
    call("review_offer", offer_number=1)
    assert events[-1]["offer_id"] == "rice"


def test_inference_considers_all_matches_even_beyond_model_limit(desk):
    call, events = desk
    for i in range(18):
        rice(f"rice{i}")
    rice("other", profile_id="food", currency="USD", unit="bag")
    result = call(**request())
    assert set(result["missing"]) == {"profile", "currency", "unit"}
    assert result["match_count"] == 19 and len(result["offers"]) <= 5
    assert all("base_total" not in row for row in result["offers"])
    assert not store.list("desk", "runs")
    result = call(profile="General", unit="kg")
    assert result["match_count"] == 18
    assert len(events[-1]["proposal"]["offers"]) == 18
    assert len(result["offers"]) <= 5


def test_explicit_fields_narrow_previews_and_complete_requests_use_manager_only(desk, monkeypatch):
    call, events = desk
    rice("bags", profile_id="food", unit="bag", currency="USD", supplier_name="Bag seller")
    rice()
    partial = call(product=RICE, quantity="100", unit="kg")
    assert partial["match_count"] == 1
    assert partial["offers"][0]["base_total"] == "10000.00"
    assert "Bag seller" not in json.dumps([partial, events])
    monkeypatch.setattr("samanvaya.product.supplier.catalogue", lambda ctx: pytest.fail("extra scan"))
    result = call(destination="Pune", deadline=day(10), profile="general", currency="inr")
    assert result["offers"][0]["base_total"] == "10000.00"
    assert events[-1]["proposal"]["candidate_offer_ids"] == ["rice"]


@pytest.mark.parametrize("currency,price,quantity,budget,total", [
    ("INR", 123, "0.125", "0.16", "0.15375"),
    ("JPY", 100, "2", "200", "200"),
    ("KWD", 1250, "2", "2.500", "2.500"),
    ("INR", 9007199254740991, "0.999999999999999999999999999999",
     "90071992547409.91", "90071992547409.90999999999999990992800745259009"),
])
def test_exact_amounts(desk, currency, price, quantity, budget, total):
    call, events = desk
    rice(currency=currency, price_minor=price)
    result = call(**request(quantity=quantity, budget=budget))
    assert result["offers"][0]["base_total"] == total
    assert total in events[-1]["summary"]


@pytest.mark.parametrize("field,value", [
    ("budget", "0.001"), ("budget", "1e3"), ("budget", "90071992547409.92"),
    ("quantity", "0"), ("quantity", "1e3"), ("deadline", day(-1)),
    ("deadline", "next week"), ("profile", "invented"), ("currency", "rupees"),
    ("required_evidence", [""]),
])
def test_invalid_inputs_never_start_a_run(desk, field, value):
    call, events = desk
    rice()
    result = call(**request(**{field: value}))
    assert field in result["invalid"]
    assert not store.list("desk", "requests") and events[-1]["type"] == "catalogue"


def test_only_covered_reviewed_linked_evidence_is_disclosed(desk):
    call, events = desk
    rice(evidence_ids=["doc"], evidence_revisions={"doc": "v1"})
    doc = {
        "supplier_id": "mill", "file_id": "doc", "source_revision": "v1",
        "name": "private-name.pdf", "status": "published", "scope": "product",
        "reference": RICE, "published_at": datetime.now(UTC).isoformat(),
        "fields": {"document_type": "Quality", "issuer": "Test Lab", "notes": "private-notes",
                   "certificate type": "ISO 9001"},
    }
    store.put("desk", "files", "doc", doc)
    store.put("desk", "files", "other", {**doc, "file_id": "other", "fields": {"issuer": "private"}})
    for result in [call("lookup_catalogue", product=RICE), call(**request(required_evidence=["Quality"]))]:
        assert "private" not in json.dumps(result)
        facts = result["offers"][0]["evidence"][0]
        assert facts["fields"] == {"document_type": "Quality", "issuer": "Test Lab"}
        assert facts["additional_labels"] == ["iso 9001"]
        assert facts["source_revision"] == "v1"
        assert "authenticity" in result["summary"].lower()
    for patch in [
        {"source_revision": "v2"}, {"supplier_id": "other"}, {"workspace_id": "other"},
        {"reference": "Tea"}, {"status": "uploaded"}, {"expires_at": day(-1)},
    ]:
        store.put("desk", "files", "doc", {**doc, **patch})
        result = call("lookup_catalogue", product=RICE)
        assert "Test Lab" not in json.dumps(result)
        assert events[-1]["offers"][0]["evidence_count"] == 0


def test_buyer_only_and_no_model_control_of_context(desk):
    call, events = desk
    rice()
    supplier = RequestContext("mill", "desk", frozenset({"supplier"}), frozenset({"mill"}))
    with pytest.raises(HTTPException) as exc:
        asyncio.run(Conversation(supplier, events.append).call("lookup_catalogue", {"product": RICE}))
    assert exc.value.status_code == 403
    with pytest.raises(ValueError):
        call(**request(workspace_id="elsewhere"))
    assert not events and not store.list("desk", "requests")


def test_basket_snapshots_replace_in_order_without_search_or_approval(desk, monkeypatch):
    call, events = desk
    monkeypatch.setattr("samanvaya.product.supplier.catalogue",
                        lambda *a, **kw: pytest.fail("basket read the catalogue"))
    full = request(unit="kilograms", profile="Food", currency="inr", budget="100.50",
                   required_evidence=[" ISO 9001 "])
    first = call("prepare_basket", items=[full, {"product": " Cable ", "unit": "MW"}])
    assert first["status"] == "ready_for_review"
    assert "unsent" in first["summary"] and "approval" in first["summary"]
    expected = [{**full, "unit": "kg", "profile": "food", "currency": "INR",
                 "required_evidence": ["ISO 9001"]}, {"product": "Cable", "unit": "MW"}]
    assert first["items"] == expected
    assert events == [{"type": "buyer_batch", "items": expected, "summary": first["summary"]}]
    updated = [{"product": "Cable", "quantity": "25"}, {"product": RICE, "budget": "50"}]
    assert call("prepare_basket", items=updated)["items"] == updated
    assert events[0]["items"] == expected and events[1]["items"] == updated
    assert call("review_offer", offer_number=1)["status"] == "invalid_offer"
    assert [event["type"] for event in events] == ["buyer_batch", "buyer_batch"]
    for collection in ("requests", "runs", "drafts", "approvals"):
        assert not store.list("desk", collection)


def test_basket_preserves_verification_requirement_per_item(desk):
    call, events = desk
    sentinel = "Issuer-verified certificate"
    items = [
        {"product": RICE, "required_evidence": ["ISO 9001", sentinel]},
        {"product": "Tea", "required_evidence": ["verified ISO 22000"]},
        {"product": "Paper", "required_evidence": ["ISO 9001"]},
    ]
    result = call("prepare_basket", items=items)
    assert result["items"] == [
        items[0], {"product": "Tea", "required_evidence": ["verified ISO 22000", sentinel]}, items[2],
    ]
    assert "unavailable" in result["summary"]
    assert events[0]["items"] == result["items"]
    assert items[1]["required_evidence"] == ["verified ISO 22000"]
    assert call("prepare_basket", items=result["items"])["items"] == result["items"]


@pytest.mark.parametrize("bad", [
    {"product": "kids"}, {"unit": "kids"}, {"destination": "kids"},
    {"required_evidence": ["Quality", "kids"]},
])
def test_basket_trade_check_blocks_entire_snapshot_and_clears_old_selection(desk, bad):
    call, events = desk
    rice()
    assert call(**request())["status"] == "completed"
    before = len(events)
    result = call("prepare_basket", items=[{"product": RICE}, {"product": "Cable", **bad}])
    assert result["status"] == "refused" and result["items"] == []
    assert events[before:] == [{"type": "notice", "message": trade_policy.REFUSAL}]
    assert call("review_offer", offer_number=1)["status"] == "invalid_offer"
    assert "product" in call(quantity="2")["missing"]
    assert len(store.list("desk", "runs")) == 1


def test_basket_drops_previous_single_search_and_allows_fresh_single_search(desk):
    call, events = desk
    rice()
    assert call(**request())["status"] == "completed"
    items = [{"product": f"Paper {n}"} for n in range(12)]
    assert call("prepare_basket", items=items)["items"] == items
    assert call("review_offer", offer_number=1)["status"] == "invalid_offer"
    assert "product" in call(quantity="1")["missing"]
    assert events[-1]["type"] == "buyer_batch"
    assert call(**request())["status"] == "completed"


@pytest.mark.parametrize("args", [
    {}, {"items": "tea"}, {"items": []}, {"items": [request()]}, {"items": [request()] * 13},
    {"items": [request()] * 2, "workspace_id": "elsewhere"},
    *({"items": [request(), bad]} for bad in (
        None, {}, [], {"product": ["Tea"]}, {"offer_id": "mine"}, {"quantity": 1},
        {"approved": True}, {"supplier_id": "mill"}, {"workspace_id": "elsewhere"},
        {"product": "x" * 501}, {"destination": "A\nB"}, {"required_evidence": "ISO"},
        {"required_evidence": [{"label": "ISO"}]}, {"required_evidence": [""] * 21},
        {"required_evidence": ["x" * 161]}, {"required_evidence": []},
    )),
])
def test_basket_rejects_malformed_snapshots(desk, args):
    call, events = desk
    with pytest.raises(ValueError):
        call("prepare_basket", **args)
    assert not events and not store.list("desk", "requests")


@pytest.mark.parametrize("bad", [
    {"quantity": "0"}, {"currency": "rupees"}, {"budget": "1e4"}, {"deadline": day(-2)},
    {"budget": "9007199254740992"}, {"budget": "", "currency": "USD"},
    {"budget": "1.20", "currency": "JPY"}, {"profile": "unknown"}, {"unit": "x" * 41},
    {"required_evidence": [""]}, {"destination": "x" * 301},
])
def test_basket_does_not_silently_drop_invalid_constraints(desk, bad):
    call, events = desk
    result = call("prepare_basket", items=[request(), {"product": "Tea", **bad}])
    assert result["status"] == "needs_input" and result["invalid"]
    assert "item 2" in result["summary"]
    assert not events and not store.list("desk", "requests")


def test_basket_requires_buyer_role(desk):
    _, events = desk
    ctx = RequestContext("mill", "desk", frozenset({"supplier"}), frozenset({"mill"}))
    with pytest.raises(HTTPException) as exc:
        asyncio.run(Conversation(ctx, events.append).call("prepare_basket", {"items": [request()] * 2}))
    assert exc.value.status_code == 403 and not events


def test_route_preview_questions_followups_and_safe_fields(desk):
    call, events = desk
    attrs = {"origin_city": "Surat", "origin_state": "Gujarat", "origin_country": "India",
             "interstate": "yes", "interstate_days": "4", "international": "no"}
    rice(attributes={**attrs, "email": "private@example.test"})
    preview = call("lookup_catalogue", product=RICE)
    assert "country" in preview["summary"] and preview["offers"][0]["attributes"] == attrs
    assert "private" not in json.dumps([preview, events])
    assert not call(destination="Dubai, UAE")["offers"]
    partial = call(destination="Pune, Maharashtra, India")
    assert "4 days" in partial["summary"] and "arrive" in partial["summary"]
    assert events[-1]["offers"][0]["delivery_route"] == "interstate"
    full = call(quantity="10", deadline=day(5))
    assert full["offers"][0]["delivery_days"] == 4
    assert full["offers"][0]["attributes"] == attrs
    assert "private" not in json.dumps([full, events])
    assert not call(deadline=day(2))["offers"]


ROUTES = {"origin_city": "Surat", "origin_state": "Gujarat", "origin_country": "India",
          "interstate": "yes", "interstate_days": "5", "international": "yes",
          "international_days": "12", "export_countries": "UAE"}


@pytest.mark.parametrize(("destination", "route", "days"), [
    ("Pune", "interstate", 5), ("Dubai, UAE", "international", 12),
    ("Surat", "local", 2), ("Unknown town", "unknown", None),
])
def test_only_destination_estimate_reaches_model_but_ui_keeps_full_route_data(
    desk, destination, route, days,
):
    from samanvaya.intelligence.live_activity import review_result

    call, events = desk
    rice(product_name="1121 Basmati Rice", supplier_name="Apple", quantity="800",
         attributes=ROUTES, lead_days=2)
    preview = call(product="1121 Basmati Rice", quantity="500", unit="kg", destination=destination)
    full = call(deadline=day(21))
    assert full["status"] == "completed"
    for ui in (events[0]["offers"][0], events[-1]["proposal"]["offers"][0]):
        assert ui["lead_days"] == 2 and ui["attributes"] == ROUTES
        assert ui["delivery_route"] == route and ui["delivery_days"] == days

    async def emit(event):
        pass

    for response in (preview, full):
        result = asyncio.run(review_result("search_offers", response, emit))
        row, = result["offers"]
        assert row["supplier_name"] == "Apple" and row["base_total"] == "50000.00"
        assert row["delivery_days"] == days and row["delivery_route"] == route
        if route == "local":
            assert row["lead_days"] == 2
        else:
            assert "lead_days" not in row
        times = {k: v for k, v in row["attributes"].items() if k.endswith("_days")}
        assert times == ({f"{route}_days": str(days)} if route in ("interstate", "international") else {})
        assert "inconsistent" not in result["specialist_checks"]["delivery"]
        if days is not None:
            assert f"{days} days" in result["summary"]
        else:
            assert "unconfirmed" in result["summary"]


def test_faster_offer_delta_uses_route_and_updated_quantity(desk):
    call, events = desk
    rice(attributes=ROUTES, lead_days=2, price_minor=8000, quantity="800")
    rice("other", attributes={**ROUTES, "interstate_days": "3"}, lead_days=6,
         price_minor=8100, quantity="800")
    first = call(**request(quantity="500", budget="41000"))
    assert first["comparison_among_shown"] == {
        "lowest_base_total_offers": [1], "shortest_estimate_offers": [2],
        "tradeoff": {"compared_to_offer": 1, "offer": 2, "estimated_days_saved": 2,
                     "extra_base_cost": "500.00", "currency": "INR"},
    }
    changed = call(quantity="12.5")
    assert changed["comparison_among_shown"]["tradeoff"]["extra_base_cost"] == "12.50"
    assert changed["constraints"] == request(quantity="12.5", budget="41000")
    assert first["constraints"]["quantity"] == "500"
    assert call(budget="1000")["match_count"] == 1
    assert call("review_offer", offer_number=2)["status"] == "invalid_offer"


def test_search_product_correction_rebinds_profile_and_requires_new_quantity(desk):
    call, events = desk
    rice(profile_id="food")
    rice("cord", product_name="Cord", unit="m")
    assert call(**request(profile="food", unit="kg", budget="2500"))["status"] == "completed"
    change = call(product="Cord")
    assert change["missing"] == ["quantity"]
    assert "base_total" not in change["offers"][0]
    assert "profile" not in change["constraints"] and "quantity" not in change["constraints"]
    assert call("review_offer", offer_number=1)["status"] == "invalid_offer"
    assert call(quantity="5")["status"] == "completed"
    req = events[-1]["requirement"]
    assert (req["profile_id"], req["quantity"], req["unit"]) == ("general", "5", "m")
    assert req["budget_minor"] == 250000 and req["destination"] == "Pune"


def test_explicit_unit_change_does_not_reuse_old_amount(desk):
    call, _ = desk
    rice()
    rice("other", unit="bag")
    assert call(**request(unit="kg"))["status"] == "completed"
    assert "quantity" in call(unit="bag")["missing"]
    assert call(quantity="1")["offers"][0]["base_total"] == "100.00"


@pytest.mark.parametrize(("key", "bad", "correct"), [
    ("quantity", 50, "50"), ("profile", None, "general"),
])
def test_malformed_correction_cannot_restore_old_constraint_on_next_turn(desk, key, bad, correct):
    call, _ = desk
    rice()
    assert call(**request(profile="general", currency="INR", unit="kg"))["status"] == "completed"
    assert key in call(**{key: bad})["invalid"]
    assert key in call(destination="Delhi")["invalid"]
    assert len(store.list("desk", "runs")) == 1
    assert call(**{key: correct})["status"] == "completed"


@pytest.mark.parametrize("tool", ["lookup_catalogue", "search_offers"])
def test_trade_refusal_clears_review_and_does_not_start_another_run(desk, tool):
    call, events = desk
    rice()
    rice("bad", product_name="Basmati Rice weapons")
    assert call(**request())["match_count"] == 1
    refused = call(tool, product="kids")
    assert refused["status"] == "refused" and refused["summary"] == trade_policy.REFUSAL
    assert call("review_offer", offer_number=1)["status"] == "invalid_offer"
    assert "product" in call(quantity="2")["missing"]
    assert len(store.list("desk", "requests")) == 1
    assert events[-1] == {"type": "notice", "message": trade_policy.REFUSAL}
