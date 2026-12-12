"""Agent boundary tests. No credentials, network, persistent storage or wall-clock sleeps."""

import asyncio
import json
from datetime import UTC, datetime, timedelta
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from PIL import Image
from pypdf import PdfWriter

from samanvaya.intelligence.service import AgentServiceImpl
from samanvaya.product.ports import DocumentContent, EventDraft, RequestContext


BUYER = RequestContext("user", "workspace", frozenset({"buyer"}), frozenset())
SUPPLIER = RequestContext("seller", "workspace", frozenset({"supplier"}), frozenset({"mill"}))


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    for name in ("TEXT_MODEL", "MODEL_LOCATION", "GOOGLE_CLOUD_PROJECT"):
        monkeypatch.delenv(name, raising=False)


def requirement(**changes):
    return {
        "request_id": "request", "requirement_version": 4, "product_query": "Cotton tote",
        "profile_id": "textiles", "profile_version": 1, "quantity": "2.50", "unit": "kg",
        "budget_minor": 250, "currency": "INR", "destination": "private destination",
        "deadline": (datetime.now(UTC).date() + timedelta(days=3)).isoformat(),
        "required_evidence": [], **changes,
    }


def offer(key="one", **changes):
    now = datetime.now(UTC)
    return {
        "offer_id": key, "supplier_id": "mill", "supplier_name": "private supplier",
        "source_revision": key + "-revision", "profile_id": "textiles", "profile_version": 1,
        "quantity": "2.500", "unit": "kg", "price_minor": 100, "currency": "INR",
        "lead_days": 2, "attributes": {}, "product_name": "Cotton tote",
        "published_at": now.isoformat(), "observed_at": None, "expires_at": None,
        "evidence_ids": [], **changes,
    }


def evidence(**changes):
    return {
        "file_id": "doc", "supplier_id": "mill", "name": "private.pdf",
        "scope": "product", "reference": "Cotton tote", "status": "published",
        "source_revision": "v2", "fields": {"standard": "ISO 9001"}, **changes,
    }


class Gateway:
    def __init__(self, offers=(), files=None):
        self.offers = offers
        self.files = files or {}
        self.reads = []
        self.events = []

    async def search_offers(self, context, requirement):
        assert context is BUYER and requirement is self.req
        return self.offers

    async def read_evidence(self, context, file_id):
        assert context is BUYER
        self.reads.append(file_id)
        return self.files.get(file_id)

    async def emit_event(self, context, event):
        assert context is BUYER
        self.events.append(event)

    def run(self, **changes):
        self.req = requirement(**changes)
        return asyncio.run(AgentServiceImpl().run_sourcing(BUYER, self.req, self, run_id="run"))


def test_comparison_order_and_public_events():
    gateway = Gateway([
        offer("later", lead_days=3), offer("b"), offer("a"),
        offer("cheap", price_minor=99, lead_days=3),
        offer("foreign", workspace_id="other"), offer("draft", status="draft"),
    ])
    result = gateway.run()
    assert result["candidate_offer_ids"] == ["cheap", "a", "b", "later"]
    assert result["source_versions"] == {k: k + "-revision" for k in result["candidate_offer_ids"]}
    assert result["request_id"] == "request" and result["requirement_version"] == 4
    assert {"freight", "tax", "stock observation time"} <= set(result["unresolved_fields"])

    events = gateway.events
    assert [(e["type"], e["task_id"], e["payload"].get("recipient_task_id"))
            for e in events if e["type"].startswith("task.")] == [
        ("task.started", "manager", None),
        ("task.planned", "supplier", None),
        ("task.planned", "evidence", None),
        ("task.planned", "alternatives", None),
        ("task.started", "supplier", None),
        ("task.reported", "supplier", "evidence"),
        ("task.reported", "supplier", "manager"),
        ("task.completed", "supplier", None),
        ("task.started", "evidence", None),
        ("task.reported", "evidence", "alternatives"),
        ("task.reported", "evidence", "manager"),
        ("task.completed", "evidence", None),
        ("task.started", "alternatives", None),
        ("task.reported", "alternatives", "manager"),
        ("task.completed", "alternatives", None),
        ("task.completed", "manager", None),
    ]
    for event in events:
        assert event.keys() == EventDraft.__required_keys__
        assert event["task_id"] == event["agent"]
        assert event["run_id"] == "run" and event["requirement_version"] == 4
        assert event["parent_task_id"] == (None if event["agent"] == "manager" else "manager")
        assert 0 < len(event["payload"]["summary"]) <= 1000
        assert event["payload"].keys() <= {"summary", "source_ids", "tool_name", "call_id",
                                           "recipient_task_id", "error_code"}
    assert_tool_pairs(events, [("supplier", "search_offers")])
    for hidden in ("private", "foreign", "draft-revision"):
        assert hidden not in json.dumps(events)


def assert_tool_pairs(events, expected):
    tools = [e for e in events if e["type"].startswith("tool.")]
    assert [(e["agent"], e["payload"]["tool_name"], e["type"]) for e in tools] == [
        (agent, name, kind) for agent, name in expected for kind in ("tool.started", "tool.completed")
    ]
    ids = [e["payload"]["call_id"] for e in tools]
    assert all(ids) and ids[::2] == ids[1::2] and len(set(ids)) == len(expected)


def test_empty_results_reach_dependents_without_evidence_tool():
    gateway = Gateway([offer(quantity="0", evidence_ids=["doc"])])
    assert gateway.run()["candidate_offer_ids"] == []
    handoffs = [e for e in gateway.events if e["payload"].get("recipient_task_id")
                in {"evidence", "alternatives"}]
    assert [e["agent"] for e in handoffs] == ["supplier", "evidence"]
    assert all(not e["source_versions"] and not e["payload"].get("source_ids") for e in handoffs)
    assert not gateway.reads
    assert_tool_pairs(gateway.events, [("supplier", "search_offers")])


@pytest.mark.parametrize("change", [
    {"quantity": "2.499999999"}, {"currency": "USD"}, {"unit": "g"}, {"price_minor": 101},
    {"product_name": "Cotton towel"}, {"product_name": "Noncotton tote"}, {"profile_id": "food"},
    {"lead_days": None}, {"lead_days": 4}, {"profile_version": 2}, {"source_revision": ""},
    {"expires_at": "2020-02-01T01:00:00Z"}, {"expires_at": "unknown"},
    {"observed_at": "2099-01-01T00:00:00Z"}, {"published_at": None},
])
def test_excludes_ineligible_offers_before_document_access(change):
    gateway = Gateway([offer(evidence_ids=["doc"], **change)])
    result = gateway.run()
    assert result["candidate_offer_ids"] == [] and not result["source_versions"]
    assert not gateway.reads


def test_partial_stock_is_reported_but_never_becomes_a_candidate():
    message = "One offer could only partially fulfil the requested quantity and is not eligible."
    gateway = Gateway([offer("partial", quantity="2.499"), offer("full")])
    result = gateway.run()
    assert result["candidate_offer_ids"] == ["full"]
    assert result["source_versions"] == {"full": "full-revision"}
    assert message in result["public_summary"]
    assert any(
        event["agent"] == "alternatives"
        and event["type"] == "task.reported"
        and message in event["payload"]["summary"]
        for event in gateway.events
    )

    partial_only = Gateway([offer("partial", quantity="2.499")]).run()
    assert partial_only["candidate_offer_ids"] == []
    assert partial_only["public_summary"].startswith("No eligible offers. " + message)


def test_missing_or_old_observation_time_does_not_invent_a_freshness_limit():
    old = (datetime.now(UTC) - timedelta(days=3650)).isoformat()
    result = Gateway([offer("missing"), offer("old", observed_at=old)]).run()
    assert result["candidate_offer_ids"] == ["missing", "old"]
    assert "stock observation time" in result["unresolved_fields"]


def test_units_require_an_exact_case_insensitive_match():
    assert Gateway([offer(unit="KG")]).run(unit="kg")["candidate_offer_ids"] == ["one"]
    assert not Gateway([offer(unit="kilogram")]).run(unit="kg")["candidate_offer_ids"]


def test_total_budget_checks_base_items_and_leaves_landed_cost_unknown():
    within = Gateway([offer()]).run(budget_minor=250)
    assert within["candidate_offer_ids"] == ["one"]
    assert {"freight", "tax", "delivery to destination"} <= set(within["unresolved_fields"])
    assert "Confirm freight, taxes and delivery" in within["public_summary"]
    assert not Gateway([offer()]).run(budget_minor=249)["candidate_offer_ids"]


def test_exact_decimal_and_no_implied_conversion():
    gateway = Gateway([offer(quantity="3", price_minor=100)])
    assert not gateway.run(quantity="2.5000000000000000000000000001")["candidate_offer_ids"]
    assert gateway.run(quantity="3", budget_minor=None)["candidate_offer_ids"] == ["one"]
    assert not gateway.run(budget_minor=0)["candidate_offer_ids"]


def test_evidence_uses_real_links_scope_and_revision_once():
    gateway = Gateway([offer("a", evidence_ids=["doc"]), offer("b", evidence_ids=["doc"]),
                       offer("c", supplier_id="other", evidence_ids=["doc"])],
                      {"doc": evidence()})
    result = gateway.run(required_evidence=["iso 9001"])
    assert gateway.reads == ["doc"]
    assert_tool_pairs(gateway.events, [("supplier", "search_offers"), ("evidence", "read_evidence")])
    assert result["candidate_offer_ids"] == ["a", "b"]
    assert result["source_versions"] == {"doc": "v2", "a": "a-revision", "b": "b-revision"}
    assert "private.pdf" not in json.dumps(gateway.events)
    assert "evidence authenticity" in result["unresolved_fields"]


@pytest.mark.parametrize("change", [
    {"status": "uploaded"}, {"supplier_id": "other"}, {"workspace_id": "other"},
    {"file_id": "unlinked"}, {"source_revision": "v3"}, {"reference": "another product"},
    {"scope": "batch", "reference": "B2"}, {"fields": {"standard": "ISO 90011"}},
    {"fields": {"standard": "ISO 9001", "expires_on": "2000-01-01"}},
    {"fields": {"standard": "ISO 9001", "expiry_date": "illegible"}},
])
def test_reject_unusable_or_changed_evidence(change):
    gateway = Gateway([offer(evidence_ids=["doc"], evidence_revisions={"doc": "v2"})],
                      {"doc": evidence(**change)})
    result = gateway.run(required_evidence=["ISO 9001"])
    assert not result["candidate_offer_ids"] and "evidence" in result["public_summary"]


def test_every_required_label_must_match():
    doc = evidence(scope="batch", reference="B2", name="Inspection.pdf")
    gateway = Gateway([offer(evidence_ids=["doc"], attributes={"batch": "B2"})], {"doc": doc})
    # A filename is not a reviewed certificate type.
    assert not gateway.run(required_evidence=["inspection", "ISO 9001"])["candidate_offer_ids"]
    doc["fields"]["document_type"] = "Inspection"
    assert gateway.run(required_evidence=["inspection", "ISO 9001"])["candidate_offer_ids"]
    assert not gateway.run(required_evidence=["ISO 9001", "ISO 900"])["candidate_offer_ids"]
    assert not Gateway([offer()]).run(required_evidence=["Organic"])["candidate_offer_ids"]


def test_gateway_failure_does_not_leak_private_details():
    gateway = Gateway()
    gateway.search_offers = AsyncMock(side_effect=RuntimeError("private record"))
    with pytest.raises(RuntimeError):
        gateway.run()
    assert [(e["type"], e["agent"]) for e in gateway.events] == [
        ("task.started", "manager"),
        ("task.planned", "supplier"), ("task.planned", "evidence"), ("task.planned", "alternatives"),
        ("task.started", "supplier"), ("tool.started", "supplier"), ("task.failed", "supplier"),
    ]
    assert "private" not in json.dumps(gateway.events)


@pytest.fixture
def vertex(monkeypatch):
    from google import genai

    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "test-project")
    monkeypatch.setenv("MODEL_LOCATION", "test-region")
    monkeypatch.setenv("TEXT_MODEL", "test-model")
    client = MagicMock()
    monkeypatch.setattr(genai, "Client", client)
    generate = AsyncMock()
    client.return_value.aio.__aenter__.return_value.models.generate_content = generate
    return client, generate


def test_vertex_interprets_only_buyer_wording(vertex):
    client, generate = vertex
    generate.return_value = SimpleNamespace(text=json.dumps("cotton tote"))
    query = "Can you help me buy cotton tote please?"
    gateway = Gateway([offer(), offer("over", price_minor=200)])
    assert gateway.run(product_query=query)["candidate_offer_ids"] == ["one"]
    assert [(e["type"], e["agent"]) for e in gateway.events[:7]] == [
        ("task.started", "manager"),
        ("task.planned", "supplier"), ("task.planned", "evidence"), ("task.planned", "alternatives"),
        ("tool.started", "manager"), ("tool.completed", "manager"), ("task.started", "supplier"),
    ]
    assert_tool_pairs(gateway.events, [("manager", "interpret_query"), ("supplier", "search_offers")])
    args = client.call_args.kwargs
    assert args["project"] == "test-project" and args["location"] == "test-region"
    assert args["vertexai"] and args["http_options"].timeout == 8000
    assert args["http_options"].retry_options.attempts == 1
    assert generate.await_count == 1 and generate.call_args.kwargs["contents"] == query
    assert generate.call_args.kwargs["model"] == "test-model"
    assert query not in json.dumps(gateway.events)
    client.return_value.aio.__aexit__.assert_awaited_once()


@pytest.mark.parametrize("response", ['"tote"', '{"offer_id":"fake"}', "not json", None])
def test_model_cannot_remove_specs_and_failure_falls_back(vertex, response):
    _, generate = vertex
    if response is None:
        generate.side_effect = TimeoutError("private provider timeout")
    else:
        generate.return_value = SimpleNamespace(text=response)
    gateway = Gateway([offer(), offer("wrong", product_name="Plastic tote")])
    assert gateway.run()["candidate_offer_ids"] == ["one"]
    assert "private" not in json.dumps(gateway.events)


def extract(doc, version=1):
    gateway = SimpleNamespace(read_document=AsyncMock(return_value=doc))
    draft = asyncio.run(AgentServiceImpl().extract_document(SUPPLIER, "file", version, gateway))
    gateway.read_document.assert_awaited_once_with(SUPPLIER, "file")
    return draft


def test_extraction_requires_configuration_and_supported_profile():
    with pytest.raises(ValueError):
        extract(None, version=2)
    with pytest.raises(RuntimeError, match="manually"):
        extract(None)


@pytest.mark.parametrize("media_type", ["application/pdf", "image/jpeg", "image/png"])
def test_document_suggestions_are_source_bound_and_reviewable(vertex, media_type):
    _, generate = vertex
    data = BytesIO()
    if media_type == "application/pdf":
        pdf = PdfWriter()
        pdf.add_blank_page(100, 100)
        pdf.add_blank_page(100, 100)
        pdf.write(data)
        last = 2
    else:
        Image.new("RGB", (2, 2)).save(data, media_type.split("/")[1])
        last = 1
    doc = DocumentContent("file", media_type, data.getvalue(), "source")
    generate.return_value = SimpleNamespace(text=json.dumps([
        {"field": "issuer", "value": "Example", "page": last, "uncertain": False},
        {"field": "issuer", "value": "Example", "page": 1, "uncertain": False},
        {"field": "standard", "value": "ABC", "page": 1, "uncertain": True},
        {"field": "batch", "value": "A", "page": 1, "uncertain": False},
        {"field": "batch", "value": "B", "page": last, "uncertain": False},
        {"field": "quantity", "value": "4", "page": last + 1, "uncertain": False},
        {"field": "covered_product", "value": "Example", "page": True, "uncertain": False},
        {"field": "status", "value": "published", "page": 1, "uncertain": False},
        {"field": "source_revision", "value": "fake", "page": 1, "uncertain": False},
    ]))
    assert extract(doc) == {
        "file_id": "file", "source_revision": "source", "profile_version": 1,
        "suggested_fields": {"issuer": "Example", "standard": "ABC"},
        "page_references": {"issuer": list(range(1, last + 1)), "standard": [1]},
        "uncertain_fields": ["batch", "covered_product", "quantity", "standard"],
    }
    args = generate.call_args.kwargs
    assert args["contents"].inline_data.data == doc.content
    assert args["contents"].inline_data.mime_type == media_type
    assert args["config"].response_mime_type == "application/json"
    assert args["config"].max_output_tokens == 4096 and not args["config"].tools


def test_document_rejected_before_model_access(vertex):
    _, generate = vertex
    for doc in (DocumentContent("different", "image/png", b"image", "rev"),
                DocumentContent("file", "text/plain", b"unsupported", "rev"),
                DocumentContent("file", "image/png", bytes(5 * 1024 * 1024 + 1), "rev")):
        with pytest.raises(ValueError):
            extract(doc)
    generate.assert_not_awaited()


def test_positive_attributes_and_negated_claims():
    gateway = Gateway([
        offer("yes", attributes={"Organic": "Yes", "weight": "7.5 GSM"}),
        offer("no", attributes={"Organic": "No", "weight": "7.5 GSM"}),
        offer("negated", product_name="Non-organic cotton tote 7.5 GSM"),
        offer("wrong", attributes={"Organic": "Yes", "weight": "75 GSM"}),
    ])
    result = gateway.run(product_query="Please find organic cotton tote with 7.5 GSM")
    assert result["candidate_offer_ids"] == ["yes"]


def test_parallel_runs_do_not_share_context_or_evidence():
    service = AgentServiceImpl()

    async def run(workspace):
        ctx = RequestContext("buyer", workspace, frozenset({"buyer"}), frozenset())
        gateway = SimpleNamespace(
            search_offers=AsyncMock(return_value=[offer(evidence_ids=["doc"])]),
            read_evidence=AsyncMock(return_value=evidence(source_revision=workspace)),
            emit_event=AsyncMock(),
        )
        result = await service.run_sourcing(ctx, requirement(), gateway, run_id=workspace)
        gateway.read_evidence.assert_awaited_once_with(ctx, "doc")
        for call in gateway.emit_event.await_args_list:
            assert call.args[0] is ctx and call.args[1]["run_id"] == workspace
        return result["source_versions"]["doc"]

    async def both():
        return await asyncio.gather(run("alpha"), run("beta"))

    assert asyncio.run(both()) == ["alpha", "beta"]
