"""Supplier voice tools may only fill unsaved drafts in the active workspace."""

import asyncio
import json
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import HTTPException
from google.genai import types

from samanvaya.product import trade_policy
from samanvaya.product.certification import checked_certifications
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
    "certified": "no",
}


def day(offset):
    return (datetime.now(UTC).date() + timedelta(days=offset)).isoformat()


@pytest.fixture
def session(monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("Filling an unsaved listing must not access storage.")

    for method in ("get", "put", "list", "atomic", "upload", "download"):
        monkeypatch.setattr(store, method, unexpected)
    events = []

    async def emit(event):
        events.append(event)

    return SupplierConversation(SUPPLIER, emit), events


@pytest.fixture
def draft(session):
    conversation, events = session

    def call(**args):
        return asyncio.run(conversation.call("fill_listing", args))

    return call, events


def test_supplier_tools_only_prepare_drafts_or_give_guidance():
    tool = declaration()
    assert isinstance(tool, types.Tool)
    function, batch, help_tool = tool.function_declarations
    assert help_tool.name == "explain_certification"
    assert function.name == "fill_listing"
    assert not function.parameters.required
    props = function.parameters.properties
    assert set(props) == set(LISTING) | {
        "profile_id", "expires_on", "interstate_days", "international_days", "export_countries",
        "certifications", "upload_ready",
    }
    for key in ("interstate", "international", "certified", "upload_ready"):
        assert set(props[key].enum) == {"yes", "no"}
    assert all(prop.type == types.Type.STRING for prop in props.values())
    assert set(props["profile_id"].enum) == {"general", "food", "textiles"}
    assert batch.name == "fill_listings"
    assert batch.parameters.required == ["rows"] and set(batch.parameters.properties) == {"rows"}
    rows = batch.parameters.properties["rows"]
    assert rows.type == types.Type.ARRAY and (rows.min_items, rows.max_items) == (2, 12)
    assert rows.items == function.parameters
    prompt = instructions().lower()
    assert "workspace" in prompt and "fill_listing" in prompt and "review" in prompt
    assert "fill_listings" in prompt and "full rows" in prompt and "shared facts" in prompt
    assert "unverified" in prompt and "human review" in prompt and "upload_ready" in prompt
    assert "first turn" in prompt and "before speaking" in prompt and "one fill tool" in prompt
    assert "latest language" in prompt and "recaps unless requested" in prompt
    assert "explain_certification" in prompt and "never guess requirements" in prompt


def test_first_turn_groups_only_unanswered_details_and_keeps_corrections(draft):
    call, events = draft
    first = {"supplier_name": "Apple", "product_name": "Basmati Rice", "quantity": "100", "unit": "kg"}
    answer = call(**first)
    assert events[0]["fields"] == first
    assert answer["missing"][:2] == ["price", "currency"]
    assert "price" in answer["summary"] and "currency" in answer["summary"]
    assert all(value not in answer["summary"] for value in first.values())
    price = call(price="42", quantity="90", origin_city="Karnal")
    assert price["fields"]["quantity"] == "90"
    assert "currency" in price["summary"] and "price" not in price["summary"]
    origin = call(currency="INR")
    assert "state" in origin["summary"] and "country" in origin["summary"]
    assert "city" not in origin["summary"]
    delivery = call(origin_state="Haryana", origin_country="India", lead_days="1",
                    interstate="no", international="yes")
    assert delivery["missing"] == ["export_countries", "international_days"]
    assert "countries" in delivery["summary"] and "how long" in delivery["summary"]
    assert all(event["summary"].count("?") == 1 for event in events)


def test_unchanged_fill_returns_next_question_without_reapplying_the_form(draft):
    call, events = draft
    first = call(supplier_name="Orchid", product_name="Paper")
    assert "stock" in first["summary"] and "unit" in first["summary"]
    assert call(product_name=" Paper ") == call() == first
    assert len(events) == 1
    assert call(unit="box")["missing"][0] == "quantity"
    assert "unit" not in events[-1]["summary"]
    assert call(unit="piece")["fields"]["unit"] == "piece"
    assert len(events) == 3


def test_batch_shared_question_and_duplicate_snapshot(session):
    conversation, events = session
    rows = [{"product_name": name} for name in ("Paper", "Tape")]
    first = asyncio.run(conversation.call("fill_listings", {"rows": rows}))
    assert first["summary"].count("?") == 1 and "each product" in first["summary"]
    assert asyncio.run(conversation.call("fill_listings", {"rows": rows})) == first
    assert len(events) == 1
    rows[0]["supplier_name"] = "Orchid"
    changed = asyncio.run(conversation.call("fill_listings", {"rows": rows}))
    assert "Row 1" in changed["summary"] and "each product" not in changed["summary"]
    assert len(events) == 2 and "supplier_name" not in events[0]["rows"][0]["fields"]


@pytest.mark.parametrize(("args", "sources"), [
    ({}, []),
    ({"country": "Canada", "category": "rice"}, []),
    ({"country": "India", "category": "rice", "exporting": "yes"}, ["foscos", "apeda", "nsws"]),
    ({"country": "India", "category": "food"}, ["foscos", "nsws"]),
    ({"country": "India", "category": "other_goods"}, ["bis", "nsws"]),
    ({"country": "India", "category": "services"}, ["nsws"]),
])
def test_certification_help_never_changes_the_listing(session, args, sources):
    conversation, events = session
    before = asyncio.run(conversation.call("fill_listing", LISTING))
    events.clear()
    result = asyncio.run(conversation.call("explain_certification", args))
    assert result["sources"] == sources
    assert "authority" in result["summary"] and "unknown" in result["summary"]
    assert [e["type"] for e in events] == ["activity", "activity", "certification_help", "activity", "activity"]
    assert events[2]["sources"] == sources
    assert asyncio.run(conversation.call("fill_listing", {})) == before


def test_no_guidance_for_prohibited_trade_or_untrusted_link(session):
    conversation, events = session
    with pytest.raises(ValueError):
        asyncio.run(conversation.call("explain_certification", {"url": "https://example.com"}))
    assert asyncio.run(conversation.call("explain_certification", {"product": "I sell humans"}))["error"]
    assert all(e["type"] == "activity" for e in events)


def test_batch_keeps_valid_and_problem_drafts_in_order_without_sharing_facts(session):
    conversation, events = session
    incomplete = {"product_name": "Paper bags", "unit": "piece", "quantity": 40}
    invalid = {**LISTING, "product_name": "Packing paper", "price": "1.25", "currency": "JPY",
               "certified": "yes", "certifications": "ISO 9001"}
    result = asyncio.run(conversation.call("fill_listings", {"rows": [LISTING, incomplete, invalid]}))
    assert result["status"] == "needs_input"
    assert events == [{"type": "supplier_batch", "rows": result["rows"], "summary": result["summary"]}]
    assert "1 of 3" in result["summary"] and "Row 2" in result["summary"]
    assert result["summary"].count("?") == 1
    ready, partial, problem = result["rows"]
    assert ready["fields"] == LISTING and not ready["missing"] and not ready.get("invalid")
    assert partial["fields"] == {**incomplete, "quantity": "40"}
    assert partial["missing"][0] == "supplier_name" and "price" in partial["missing"]
    assert problem["invalid"] == ["price"] and "price" not in problem["fields"]
    assert problem["missing"] == ["price", "upload_ready"]
    assert all(set(row) <= {"fields", "summary", "missing", "invalid"} for row in result["rows"])
    assert "workspace1" not in json.dumps(events) and "uid1" not in json.dumps(events)


def test_batch_corrections_replace_full_snapshots_without_reusing_previous_values(session, draft):
    conversation, events = session
    single, _ = draft
    single(**LISTING)
    first = {"product_name": "Tea", "price": "12"}
    second = {**LISTING, "product_name": "Coffee", "profile_id": "invalid"}
    batch = asyncio.run(conversation.call("fill_listings", {"rows": [first, second]}))
    assert batch["rows"][0]["fields"] == first
    assert batch["rows"][1]["invalid"] == ["profile_id"] and not batch["rows"][1]["missing"]
    assert "0 of 2" in batch["summary"]
    fixed = [{**LISTING, **first}, {**second, "profile_id": "food"}]
    ready = asyncio.run(conversation.call("fill_listings", {"rows": fixed}))
    assert ready["status"] == "ready_for_review"
    assert [row["fields"] for row in ready["rows"]] == fixed
    assert "Nothing has been published" in ready["summary"]
    changed = [{"product_name": "Tea"}, fixed[1]]
    update = asyncio.run(conversation.call("fill_listings", {"rows": changed}))
    assert update["rows"][0]["fields"] == changed[0] and "price" in update["rows"][0]["missing"]
    assert events[1]["rows"] == batch["rows"] and events[2]["rows"] == ready["rows"]
    assert single(product_name="Sugar")["fields"] == {"product_name": "Sugar"}


def test_batch_asks_only_about_the_unanswered_certification_and_preserves_review(session):
    conversation, events = session
    first = {**LISTING, "certified": "yes", "certifications": "ISO 9001", "upload_ready": "no"}
    second = {**LISTING, "product_name": "Tea"}
    del second["certified"]
    result = asyncio.run(conversation.call("fill_listings", {"rows": [first, second]}))
    assert result["status"] == "ready_for_review" and "unverified" in result["summary"]
    assert "row 2" in result["summary"] and result["summary"].count("?") == 1
    assert "certified" not in events[0]["rows"][1]["fields"]


def test_batch_declines_ignore_empty_follow_ups_without_repeating_questions(session):
    conversation, events = session
    first = {**LISTING, "certifications": "", "export_countries": ""}
    second = {**LISTING, "product_name": "Tea", "international_days": " ", "interstate_days": "",
              "upload_ready": "no", "certifications": "  ", "export_countries": ""}
    result = asyncio.run(conversation.call("fill_listings", {"rows": [first, second]}))
    assert result["status"] == "ready_for_review" and "?" not in result["summary"]
    assert [row["fields"] for row in events[0]["rows"]] == [LISTING, {**LISTING, "product_name": "Tea"}]
    for row in result["rows"]:
        assert not row["missing"] and not row["invalid"] and "?" not in row["summary"]


def test_single_decline_clears_previous_answers_even_with_placeholders(draft):
    call, events = draft
    call(**{**LISTING, "certified": "yes", "certifications": "ISO 9001", "upload_ready": "yes",
            "international": "yes", "export_countries": "Nepal", "international_days": "4"})
    result = call(certifications="", export_countries=" ", international_days="", upload_ready="",
                  certified=" No ", international="NO")
    assert result["status"] == "ready_for_review" and not result["invalid"]
    assert events[-1]["fields"] == LISTING and not result["missing"]
    assert call(certifications="", export_countries="")["fields"] == LISTING


def test_blank_follow_ups_still_need_answers_after_yes_and_real_conflicts_are_kept(draft):
    call, _ = draft
    result = call(**{**LISTING, "international": "yes", "export_countries": "",
                     "international_days": 0, "certified": "yes", "certifications": "", "upload_ready": "no"})
    assert result["missing"] == ["export_countries", "certifications"] and not result["invalid"]
    assert result["fields"]["international_days"] == "0" and result["fields"]["upload_ready"] == "no"
    conflict = call(international="no", export_countries="Nepal", international_days="",
                    certified="no", certifications="", upload_ready="yes")
    assert conflict["missing"] == ["international", "certified"] and not conflict["invalid"]


def test_twelve_rows_can_share_explicit_facts_and_have_distinct_delivery_answers(session):
    conversation, events = session
    rows = [{**LISTING, "product_name": f"Paper {i}"} for i in range(12)]
    rows[11].update(international="yes", export_countries="Nepal")
    result = asyncio.run(conversation.call("fill_listings", {"rows": rows}))
    assert result["rows"][-1]["missing"] == ["international_days"]
    assert "Row 12" in result["summary"] and "international" in result["summary"]
    assert len(events) == 1 and len(events[0]["rows"]) == 12


@pytest.mark.parametrize("args", [
    {}, {"rows": "tea"}, {"rows": []}, {"rows": [LISTING]}, {"rows": [LISTING] * 13},
    {"rows": [LISTING, None]}, {"rows": [LISTING, {}]}, {"rows": [LISTING, {"fields": LISTING}]},
    {"rows": [LISTING, {"product_name": ["Tea"]}]}, {"rows": [LISTING, {"price": {"value": 1}}]},
    {"rows": [LISTING, LISTING], "supplier_name": "Shared"},
    *({"rows": [LISTING, {key: "injected"}]} for key in
      ("workspace_id", "supplier_id", "evidence_ids", "verified", "approved", "publish")),
])
def test_reject_malformed_batch_before_emitting_any_draft(session, args):
    conversation, events = session
    with pytest.raises(ValueError):
        asyncio.run(conversation.call("fill_listings", args))
    assert not events


def test_batch_requires_supplier_and_refuses_whole_turn_without_echo_or_mutation(session, draft):
    conversation, events = session
    call, _ = draft
    buyer = RequestContext("uid2", "workspace1", frozenset({"buyer"}), frozenset())
    args = {"rows": [LISTING, {"product_name": "Paper", "certifications": "weapons"}]}
    with pytest.raises(HTTPException) as exc:
        asyncio.run(SupplierConversation(buyer, events.append).call("fill_listings", args))
    assert exc.value.status_code == 403 and not events
    call(product_name="Tea")
    result = asyncio.run(conversation.call("fill_listings", args))
    assert result["status"] == "refused" and result["error"] == trade_policy.REFUSAL
    assert not result.get("rows")
    assert events[1:] == [{"type": "notice", "message": trade_policy.REFUSAL}]
    assert call()["fields"] == {"product_name": "Tea"}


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
    ready = call(supplier_name=" River Mill ", price="100.00", currency="inr", lead_days="7",
                 certified="no", **LOCAL)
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


@pytest.mark.parametrize("willing", ["yes", "no"])
def test_certification_follows_delivery_and_asks_one_question_at_a_time(draft, willing):
    call, events = draft
    initial = {k: v for k, v in LISTING.items() if k not in {"international", "certified"}}
    delivery = call(**initial)
    assert delivery["missing"] == ["international"]
    assert "certific" not in delivery["summary"].lower()
    question = call(international="no")
    assert "certifications" in question["summary"] and "certified" not in question["fields"]
    names = call(certified="YES")
    assert names["missing"] == ["certifications", "upload_ready"]
    assert "Which" in names["summary"] and "upload" not in names["summary"]
    upload = call(certifications=" ISO 9001,ISO 14001 ")
    assert upload["missing"] == ["upload_ready"] and "willing" in upload["summary"]
    assert all(event["summary"].count("?") == 1 for event in events)
    ready = call(upload_ready=willing.upper())
    claim = {"certified": "yes", "certifications": "ISO 9001, ISO 14001", "upload_ready": willing}
    assert ready["fields"] == events[-1]["fields"] == {**LISTING, **checked_certifications(claim)}
    assert ready["status"] == "ready_for_review" and not ready["missing"]
    assert "unverified" in ready["summary"] and "?" not in ready["summary"]
    assert ("Upload certificate" in ready["summary"]) == (willing == "yes")
    assert call(certified="no")["fields"] == LISTING
    assert call(certified="yes")["missing"] == ["certifications", "upload_ready"]


def test_conflicting_answers_require_confirmation_and_decline_clears_errors(draft):
    call, events = draft
    result = call(certifications="ISO 9001", **LISTING)
    assert result["missing"] == ["certified"] and "certified" not in result["fields"]
    assert call(certified="yes")["missing"] == ["upload_ready"]
    assert call(upload_ready="no")["status"] == "ready_for_review"
    correction = call(certifications="ISO 9001,,", upload_ready=True)
    assert set(correction["invalid"]) == {"certifications", "upload_ready"}
    assert not {"certifications", "upload_ready"} & events[-1]["fields"].keys()
    declined = call(certified="no")
    assert declined["fields"] == LISTING and not declined["invalid"]
    assert declined["status"] == "ready_for_review" and "upload" not in declined["summary"]
    assert call(upload_ready="yes")["missing"] == ["certified"]


@pytest.mark.parametrize("key,value", [
    ("supplier_name", "   "), ("product_name", "X" * 201), ("unit", "X" * 41),
    ("quantity", "-10"), ("quantity", "100 KG"), ("quantity", "0.1234567891"),
    ("price", "NaN"), ("price", "1e3"), ("price", "100.001"), ("price", "90071992547409.92"),
    ("currency", "rupees"), ("lead_days", "3.5"), ("lead_days", "36501"), ("lead_days", True),
    ("profile_id", "rice"), ("expires_on", "2030-02-29"), ("expires_on", day(-1)),
    ("expires_on", "20301201"), ("certified", "verified"),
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
    for key in ("supplier_id", "workspace_id", "evidence_ids", "approved", "observed_at",
                "certification_verified", "certificate_check", "scan_status"):
        with pytest.raises(ValueError):
            call(**{key: "unexpected", "product_name": "Unauthorized"})
    for name in ("publish_offer", "search_offers", "review_offer", "lookup_catalogue"):
        with pytest.raises(ValueError):
            asyncio.run(session.call(name, {}))
    assert not events
    assert call(**LISTING)["fields"] == LISTING
    result = asyncio.run(session.call("fill_listing", {"unit": "mW"}))
    assert result["fields"] == {"unit": "mW"}
