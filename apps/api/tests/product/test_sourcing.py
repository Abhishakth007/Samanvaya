"""HTTP contract checks against the local workspace and transaction store."""

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from io import BytesIO

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pypdf import PdfWriter

from samanvaya.main import create_app
from samanvaya.product import access, marketplace, sourcing, trade_policy
from samanvaya.product.ports import RequestContext
from samanvaya.product.store import store

BASE = "/api/v1/workspaces/local"
OFFER = "a" * 32
FILE = "b" * 32
AUTH = {"Authorization": "Bearer local"}


def brief(**changes):
    return {
        "profile_id": "general", "profile_version": 1, "product_query": "Steel cable",
        "quantity": "12.5", "unit": "m", "budget_minor": 1250, "currency": "INR",
        "deadline": (datetime.now(UTC).date() + timedelta(days=10)).isoformat(),
        "destination": "Pune", "required_evidence": [], **changes,
    }


def seed(**changes):
    now = datetime.now(UTC).isoformat()
    offer = {
        "offer_id": OFFER, "supplier_id": "mill", "supplier_name": "Cable Works",
        "product_name": "Steel cable", "profile_id": "general", "profile_version": 1,
        "source_revision": "rev1", "observed_at": now, "published_at": now, "expires_at": None,
        "quantity": "12.5", "unit": "m", "currency": "INR", "price_minor": 100,
        "attributes": {}, "lead_days": 2, "evidence_ids": [], "evidence_revisions": {},
        **changes,
    }
    store.put("local", "offers", offer["offer_id"], offer)
    return offer


def evidence(**changes):
    file = {
        "file_id": FILE, "supplier_id": "mill", "name": "Quality.pdf", "status": "published",
        "scope": "product", "reference": "Steel cable", "source_revision": "file1",
        "fields": {"document_type": "Quality", "product_name": "Steel cable"}, **changes,
    }
    store.put("local", "files", FILE, file)
    return file


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("SAMANVAYA_LOCAL", "1")
    monkeypatch.delenv("K_SERVICE", raising=False)
    monkeypatch.delenv("TEXT_MODEL", raising=False)
    monkeypatch.delenv("GOOGLE_CLOUD_PROJECT", raising=False)
    store.reset()
    app = create_app(tmp_path)
    with TestClient(app, headers=AUTH) as http:
        yield http
    store.reset()


def post(client, path, **body):
    response = client.post(BASE + path, json=body)
    assert response.status_code == 200, response.text
    return response.json()


def plan(client, **changes):
    req = post(client, "/requests", **brief(**changes))
    params = {"request_id": req["request_id"], "requirement_version": 1,
              "idempotency_key": req["request_id"]}
    run = post(client, "/runs", **params)
    assert run["status"] == "planned"
    assert post(client, "/runs", **params) == run
    return req, run["run_id"]


def search(client, **changes):
    req, rid = plan(client, **changes)
    result = post(client, f"/runs/{rid}/execute")
    assert result["request_id"] == req["request_id"]
    assert result["run_id"] == rid
    return result


def review(client, **changes):
    result = search(client, **changes)
    item = post(client, "/approvals", run_id=result["run_id"], offer_id=OFFER)
    assert item["offer"] == result["offers"][0]
    path = f"/approvals/{item['approval_id']}/confirm"
    data = {"approved": True, "payload_hash": item["payload_hash"], "idempotency_key": "approve"}
    return path, data, item


def replay(client, rid, after=0):
    response = client.get(f"{BASE}/runs/{rid}/events?after={after}")
    assert response.headers["content-type"].startswith("text/event-stream")
    return [json.loads(line[5:]) for line in response.text.splitlines() if line.startswith("data:")]


def test_execute_once_and_resume_public_events(client, monkeypatch):
    seed()
    calls = []
    monkeypatch.setattr(sourcing, "budget", lambda ctx, kind: calls.append(kind))
    result = search(client)
    rid = result["run_id"]
    assert result["candidate_offer_ids"] == [OFFER]
    assert result["offers"][0]["source_revision"] == "rev1"
    assert post(client, f"/runs/{rid}/execute") == result
    assert calls.count("text") == 1 and "write" in calls
    events = replay(client, rid)
    assert events[0]["type"] == "run.created"
    assert events[-1]["type"] == "run.completed"
    assert "tool.completed" in {e["type"] for e in events}
    assert len({e["event_id"] for e in events}) == len(events)
    for seq, event in enumerate(events, 1):
        assert event["seq"] == seq and event["workspace_id"] == "local"
        assert event["run_id"] == rid and event["requirement_version"] == event["v"] == 1
        assert set(event["payload"]) <= {
            "summary", "tool_name", "call_id", "recipient_task_id", "source_ids", "error_code",
        }
        assert event == store.get("local", f"runs/{rid}/events", str(seq))
    assert replay(client, rid, 2) == events[2:]
    assert replay(client, rid, len(events)) == []


def test_confirmation_is_explicit_concurrent_and_idempotent(client):
    seed()
    path, data, item = review(client)
    assert client.get(BASE + "/drafts").json() == []
    for invalid in [False, "true", 1]:
        assert client.post(BASE + path, json={**data, "approved": invalid}).status_code == 422
    assert client.post(BASE + path, json={**data, "payload_hash": "0" * 64}).status_code == 409
    with ThreadPoolExecutor(max_workers=3) as pool:
        drafts = list(pool.map(lambda _: post(client, path, **data), range(3)))
    assert drafts[0] == drafts[1] == drafts[2]
    assert drafts[0]["offer"] == item["offer"] and not drafts[0]["stale"]
    assert client.post(BASE + path, json={**data, "idempotency_key": "other"}).status_code == 409
    assert client.get(BASE + "/drafts").json() == [drafts[0]]
    seed(quantity="3", source_revision="rev2")
    assert client.get(BASE + "/drafts").json() == [{**drafts[0], "stale": True}]
    assert post(client, path, **data)["draft_id"] == drafts[0]["draft_id"]


def test_superseded_request_fences_runs_and_pending_approvals(client):
    seed()
    path, data, item = review(client)
    req = item["requirement"]
    rid = req["request_id"]
    new_run = post(client, "/runs", request_id=rid, requirement_version=1, idempotency_key="later")
    edit = brief(expected_version=1, quantity="10")
    url = BASE + "/requests/" + rid
    assert client.patch(url, json=edit).json()["requirement_version"] == 2
    assert client.patch(url, json=edit).status_code == 409
    assert client.post(BASE + "/runs", json={
        "request_id": rid, "requirement_version": 2, "idempotency_key": "later",
    }).status_code == 409
    assert client.post(BASE + f"/runs/{new_run['run_id']}/execute", json={}).status_code == 409
    assert replay(client, new_run["run_id"])[-1]["type"] == "run.failed"
    assert client.post(BASE + path, json=data).status_code == 409
    assert store.list("local", "drafts") == []


@pytest.mark.parametrize("change", ["offer", "evidence", "unpublished", "supplier", "expiry"])
def test_confirm_checks_all_current_sources(client, change):
    evidence()
    seed(evidence_ids=[FILE], evidence_revisions={FILE: "file1"})
    path, data, _ = review(client)
    if change == "offer":
        seed(source_revision="rev2")
    elif change == "evidence":
        evidence(source_revision="file2")
    elif change == "unpublished":
        evidence(status="uploaded")
    elif change == "supplier":
        evidence(supplier_id="other")
    else:
        evidence(fields={"expiry_date": "2000-01-01"})
    assert client.post(BASE + path, json=data).status_code == 409
    assert store.list("local", "drafts") == []
    rid = store.list("local", "runs")[0]["run_id"]
    assert replay(client, rid)[-1]["type"] == "approval.invalidated"


def test_approval_expires_in_five_minutes(client, monkeypatch):
    seed()
    now = datetime.now(UTC)
    path, data, item = review(client)
    expires = datetime.fromisoformat(item["expires_at"])
    assert now + timedelta(minutes=5) <= expires <= datetime.now(UTC) + timedelta(minutes=5)
    monkeypatch.setattr(sourcing, "_now", lambda: expires)
    assert client.post(BASE + path, json=data).status_code == 410
    assert store.list("local", "drafts") == []


def test_request_validation(client):
    for invalid in (
        {"profile_version": 2}, {"quantity": 2}, {"quantity": "0"}, {"quantity": "1e3"},
        {"quantity": "-1"}, {"budget_minor": True}, {"budget_minor": -1}, {"unit": " "},
        {"currency": "rupees"}, {"deadline": "yesterday"}, {"deadline": "2000-01-01"},
        {"workspace_id": "other"}, {"required_evidence": [""]},
    ):
        assert client.post(BASE + "/requests", json=brief(**invalid)).status_code == 422
    assert store.list("local", "requests") == []


def test_only_own_buyer_records_are_accessible(client):
    seed()
    path, data, item = review(client)
    post(client, path, **data)
    run = store.list("local", "runs")[0]
    rid = run["run_id"]
    assert client.get(BASE + "/drafts", headers={"Authorization": ""}).status_code == 401
    assert client.get("/api/v1/workspaces/other/drafts").status_code == 403
    for role in ("supplier", "admin"):
        ctx = RequestContext("local", "local", frozenset({role}), frozenset({"demo"}))
        client.app.dependency_overrides[sourcing.context] = lambda: ctx
        assert client.get(BASE + "/drafts").status_code == 403
        assert client.get(f"{BASE}/runs/{rid}/events").status_code == 403
        assert client.post(BASE + path, json=data).status_code == 403
        assert client.post(BASE + "/requests", json=brief()).status_code == 403
    other = RequestContext("different", "local", frozenset({"buyer"}), frozenset())
    client.app.dependency_overrides[sourcing.context] = lambda: other
    assert client.get(BASE + "/drafts").json() == []
    assert client.get(f"{BASE}/runs/{rid}/events").status_code == 404
    assert client.post(f"{BASE}/runs/{rid}/execute", json={}).status_code == 404
    assert client.post(BASE + path, json=data).status_code == 404
    url = BASE + "/requests/" + item["requirement"]["request_id"]
    assert client.patch(url, json=brief(expected_version=1)).status_code == 404


def test_catalogue_evidence_and_workspaces(client):
    evidence()
    seed(evidence_ids=[FILE], evidence_revisions={FILE: "file1"})
    seed(offer_id="draft", published_at=None)
    seed(offer_id="foreign", workspace_id="elsewhere")
    seed(offer_id="wrong-profile", profile_id="food")
    seed(offer_id="over-budget", price_minor=101)
    seed(offer_id="insufficient", quantity="12.499999999")
    seed(offer_id="expired", expires_at="2000-01-01")
    seed(offer_id="unlinked")
    result = search(client, required_evidence=["Quality"])
    assert result["candidate_offer_ids"] == [OFFER]
    assert result["source_versions"] == {FILE: "file1", OFFER: "rev1"}
    events = replay(client, result["run_id"])
    reports = {(e["task_id"], e["payload"]["recipient_task_id"]): e
               for e in events if e["type"] == "task.reported"}
    matches = reports["supplier", "evidence"]
    eligible = reports["evidence", "alternatives"]
    assert matches["source_versions"] == {OFFER: "rev1", "unlinked": "rev1"}
    assert set(matches["payload"]["source_ids"]) == {OFFER, "unlinked"}
    assert eligible["source_versions"] == {OFFER: "rev1"}
    assert eligible["payload"]["source_ids"] == [OFFER]
    assert reports["supplier", "manager"]["source_versions"] == matches["source_versions"]
    assert reports["evidence", "manager"]["source_versions"] == {FILE: "file1"}
    assert reports["alternatives", "manager"]["source_versions"] == eligible["source_versions"]
    assert search(client, required_evidence=["Qual"])["offers"] == []
    assert client.post(BASE + "/approvals", json={
        "run_id": result["run_id"], "offer_id": "over-budget",
    }).status_code == 404
    evidence(source_revision="file2")
    assert client.post(BASE + "/approvals", json={
        "run_id": result["run_id"], "offer_id": OFFER,
    }).status_code == 409
    assert search(client, required_evidence=["Quality"])["offers"] == []


def test_duplicate_execute_joins_active_run_and_live_events(client, monkeypatch):
    seed()
    req, rid = plan(client)
    service = sourcing.AgentServiceImpl.run_sourcing
    calls = []

    async def delayed(self, ctx, requirement, gateway, *, run_id):
        calls.append(run_id)
        await asyncio.sleep(0.1)
        return await service(self, ctx, requirement, gateway, run_id=run_id)

    monkeypatch.setattr(sourcing.AgentServiceImpl, "run_sourcing", delayed)
    with ThreadPoolExecutor(max_workers=3) as pool:
        listener = pool.submit(replay, client, rid)
        requests = [pool.submit(post, client, f"/runs/{rid}/execute") for _ in range(2)]
        a, b = [future.result(timeout=5) for future in requests]
        assert a == b and a["request_id"] == req["request_id"]
        assert listener.result(timeout=5) == replay(client, rid)
    assert calls == [rid]


def test_changed_during_execution_never_completes(client, monkeypatch):
    seed()
    _, rid = plan(client)
    service = sourcing.AgentServiceImpl.run_sourcing

    async def changed(self, ctx, requirement, gateway, *, run_id):
        proposal = await service(self, ctx, requirement, gateway, run_id=run_id)
        seed(source_revision="rev2")
        return proposal

    monkeypatch.setattr(sourcing.AgentServiceImpl, "run_sourcing", changed)
    assert client.post(f"{BASE}/runs/{rid}/execute", json={}).status_code == 409
    assert replay(client, rid)[-1]["type"] == "run.failed"
    assert "result" not in store.get("local", "runs", rid)


def test_agent_cannot_override_context_or_price_constraints(client, monkeypatch):
    seed(price_minor=101)
    _, rid = plan(client)

    async def propose(self, ctx, requirement, gateway, *, run_id):
        foreign = RequestContext(ctx.uid, "foreign", ctx.roles, ctx.supplier_ids)
        with pytest.raises(HTTPException) as denied:
            await gateway.search_offers(foreign, requirement)
        assert denied.value.status_code == 403
        rows = await gateway.search_offers(ctx, requirement)
        rows[0]["price_minor"] = 1
        return {
            "request_id": requirement["request_id"], "requirement_version": 1,
            "candidate_offer_ids": [OFFER], "source_versions": {OFFER: "rev1"},
            "public_summary": "Within budget", "unresolved_fields": [],
        }

    monkeypatch.setattr(sourcing.AgentServiceImpl, "run_sourcing", propose)
    assert client.post(f"{BASE}/runs/{rid}/execute", json={}).status_code == 409
    assert store.get("local", "runs", rid)["status"] == "failed"
    assert client.post(BASE + "/approvals", json={"run_id": rid, "offer_id": OFFER}).status_code == 409


def test_failed_evidence_read_leaves_alternatives_planned(client, monkeypatch):
    seed(evidence_ids=[FILE], evidence_revisions={FILE: "file1"})
    _, rid = plan(client)

    async def unavailable(self, context, file_id):
        raise RuntimeError("private record")

    monkeypatch.setattr(sourcing.SourcingGateway, "read_evidence", unavailable)
    response = client.post(f"{BASE}/runs/{rid}/execute", json={})
    assert response.status_code == 503
    events = replay(client, rid)
    assert [e["type"] for e in events if e["agent"] == "alternatives"] == ["task.planned"]
    assert [e["payload"]["recipient_task_id"] for e in events if e["type"] == "task.reported"] == [
        "evidence", "manager",
    ]
    assert [(e["type"], e["agent"]) for e in events[-3:]] == [
        ("tool.started", "evidence"), ("task.failed", "evidence"), ("run.failed", "manager"),
    ]
    assert events[-3]["payload"]["tool_name"] == "read_evidence"
    assert "private record" not in response.text + str(events)


@pytest.mark.parametrize("problem,status", [("budget", 429), ("service", 503), ("timeout", 503)])
def test_execution_failure_is_durable_and_private(client, monkeypatch, problem, status):
    _, rid = plan(client)

    def budget(ctx, kind):
        if problem == "budget":
            raise HTTPException(429, "Limit reached.")

    async def unavailable(*args, **kwargs):
        if problem == "timeout":
            raise TimeoutError
        raise RuntimeError("private error text")

    monkeypatch.setattr(sourcing, "budget", budget)
    monkeypatch.setattr(sourcing.AgentServiceImpl, "run_sourcing", unavailable)
    response = client.post(f"{BASE}/runs/{rid}/execute", json={})
    assert response.status_code == status
    events = replay(client, rid)
    assert events[-1]["type"] == "run.failed"
    assert "private error text" not in response.text + str(events)
    assert store.get("local", "runs", rid)["status"] == "failed"
    assert client.post(f"{BASE}/runs/{rid}/execute", json={}).status_code == 409


def test_self_supply_is_never_returned_or_approved(client):
    seed(supplier_id="demo")
    assert search(client)["offers"] == []
    seed(published_by="local")
    assert search(client)["offers"] == []
    seed()
    path, data, _ = review(client)
    seed(drafted_by="local")
    assert client.post(BASE + path, json=data).status_code == 409
    assert client.get(BASE + "/drafts").json() == []


def test_published_supplier_records_through_draft_history(client, monkeypatch):
    monkeypatch.setattr("samanvaya.product.malware.require_clean", lambda data: None)
    pdf = PdfWriter()
    pdf.add_blank_page(width=200, height=200)
    data = BytesIO()
    pdf.write(data)
    uploaded = client.post(
        BASE + "/files",
        files={"file": ("Quality.pdf", data.getvalue(), "application/pdf")},
        data={"supplier_id": "demo", "scope": "product", "reference": "Steel cable"},
    ).json()
    fid = uploaded["file_id"]

    def publish_evidence():
        draft = post(client, "/extractions", file_id=fid, profile_version=1, manual=True)
        return post(client, f"/extractions/{draft['extraction_id']}/publish",
                    fields={"document_type": "Quality"}, reviewed=True,
                    expected_revision=draft["source_revision"])

    file = publish_evidence()
    offer = post(client, "/catalogue", supplier_id="demo", supplier_name="Cable Works",
                 product_name="Steel cable", quantity="12.5", unit="m", price_minor=100,
                 currency="INR", profile_id="general", attributes={}, lead_days=2, evidence_ids=[fid])
    oid = offer["offer_id"]
    published = post(client, f"/catalogue/{oid}/publish", draft_id=offer["draft_id"],
                     expected_revision=None)
    assert "published_by" not in published and "drafted_by" not in published
    assert search(client, required_evidence=["Quality"])["offers"] == []
    member = {"uid": "separatebuyer", "role": "buyer"}
    assert client.put(BASE + "/members", json=member).status_code == 200
    client.app.dependency_overrides[access.principal] = lambda: member
    result = search(client, required_evidence=["Quality"])
    assert result["offers"] == [published]
    assert result["source_versions"][fid] == file["source_revision"]
    item = post(client, "/approvals", run_id=result["run_id"], offer_id=oid)
    draft = post(client, f"/approvals/{item['approval_id']}/confirm",
                 approved=True, payload_hash=item["payload_hash"], idempotency_key="save")
    assert client.get(BASE + "/drafts").json() == [draft]
    client.app.dependency_overrides.clear()
    assert publish_evidence()["source_revision"] != file["source_revision"]
    client.app.dependency_overrides[access.principal] = lambda: member
    assert client.get(BASE + "/drafts").json() == [{**draft, "stale": True}]
    assert client.get(BASE + "/catalogue").json() == [published]


@pytest.mark.parametrize("query, name, attributes", [
    ("Cotton 80% polyester 20%", "Cotton 20% polyester 80%", {}),
    ("80% cotton 20% polyester", "20% cotton 80% polyester", {}),
    ("Aluminium tube diameter 10 mm", "Aluminium tube", {"diameter": "5 mm", "length": "10 mm"}),
    ("Aluminium tube diameter 10 mm", "Aluminium tube", {"diameter": "5 mm", "length": "10 m"}),
    ("Mat width 2 cm thickness 50 mm", "Mat", {"width": "50 cm", "thickness": "2 mm"}),
    ("Plate 10 mm x 2 mm", "Plate 2 mm x 10 mm", {}),
    ("Storage -20 °C", "Storage +20 °C", {}),
    ("Waterproof foam", "Foam", {"description": "Indoor only, not waterproof"}),
    ("Sugar free biscuits", "Biscuits with sugar and free sample", {}),
    ("Organic rice", "Rice", {"certification": "confirmed non-organic"}),
    ("Rice flour", "Rice flour substitute", {}),
    ("Cable 10 mW", "Cable 10 MW", {}),
    ("Cable 10mW", "Cable 10MW", {}),
    ("Cable 10 mW", "Cable 10 MW 2 mW", {}),
    ("Mat 50 cm width", "Mat", {"width": "25 cm", "length": "50 cm"}),
    ("Cotton 80% polyester 20%", "Fabric 20% cotton 80% polyester", {}),
    ("20% cotton", "Fabric 80% cotton 20% polyester", {}),
    ("Waterproof foam", "Waterproof foam", {"description": "not waterproof"}),
])
def test_constraints_bind_at_search_and_recheck(client, query, name, attributes):
    row = seed(product_name=name, attributes=attributes)
    assert search(client, product_query=query)["candidate_offer_ids"] == []
    with pytest.raises(HTTPException) as stale:
        sourcing._check_terms(brief(product_query=query), row, datetime.now(UTC))
    assert stale.value.status_code == 409


@pytest.mark.parametrize("requested, stated", [("mg", "Mg"), ("mW", "MW"), ("mL", "ML")])
def test_unit_prefix_case_is_significant(client, requested, stated):
    row = seed(unit=stated)
    assert search(client, unit=requested)["candidate_offer_ids"] == []
    with pytest.raises(HTTPException):
        sourcing._check_terms(brief(unit=requested), row, datetime.now(UTC))


def test_matching_composition_and_dimensions_can_still_be_reviewed(client):
    seed(product_name="Cotton fabric", attributes={
        "composition": "80% cotton 20% polyester", "width": "50 cm", "thickness": "2 mm",
    })
    review(client, product_query="Cotton 80% polyester 20% fabric width 50 cm thickness 2 mm")


def test_later_cheapest_offer_participates_in_ranking(client):
    for index in range(200):
        seed(offer_id=f"item{index}")
    seed(price_minor=1)
    assert search(client)["candidate_offer_ids"][0] == OFFER



def test_read_back_latest_owned_request_after_uncertain_edit(client):
    req, _ = plan(client)
    path = f"{BASE}/requests/{req['request_id']}"
    patch = {**brief(destination="Kochi"), "expected_version": 1}
    edited = client.patch(path, json=patch)
    assert edited.status_code == 200
    current = client.get(path)
    assert current.status_code == 200
    assert current.json() == edited.json()
    assert current.json()["requirement_version"] == 2
    store.put("local", "requests", req["request_id"], {"uid": "other", "requirement": req})
    assert client.get(path).status_code == 404


ROUTES = {
    "origin_city": "Surat", "origin_state": "Gujarat", "origin_country": "India",
    "interstate": "yes", "interstate_days": "5", "international": "yes",
    "export_countries": "Nepal, UAE", "international_days": "9",
}


@pytest.mark.parametrize("destination,route,days", [
    ("Surat", "local", 2), ("Ahmedabad, Gujarat, India", "local", 2),
    ("Pune", "interstate", 5), ("Pune, Maharashtra, INDIA", "interstate", 5),
    ("Dubai, United Arab Emirates", "international", 9),
    ("Kathmandu, Nepal", "international", 9),
    ("India", "unknown", None), ("Unknown city", "unknown", None),
])
def test_supplier_delivery_estimate_is_bound_to_destination(client, destination, route, days):
    seed(attributes=ROUTES)
    _, _, snapshot = review(client, destination=destination)
    row = snapshot["offer"]
    assert row["lead_days"] == 2 and row["attributes"] == ROUTES
    assert (row["delivery_route"], row["delivery_days"]) == (route, days)
    assert row["delivery_status"] == ("estimated" if days is not None else "unconfirmed")


def test_deadline_and_ranking_use_route_days_and_recheck_at_approval(client):
    seed(attributes=ROUTES, lead_days=1)
    path, data, _ = review(client)
    seed(offer_id="faster", attributes={**ROUTES, "interstate_days": "3"}, lead_days=15)
    assert search(client)["candidate_offer_ids"] == ["faster", OFFER]
    deadline = (datetime.now(UTC).date() + timedelta(days=4)).isoformat()
    assert search(client, deadline=deadline)["candidate_offer_ids"] == ["faster"]
    seed(attributes={**ROUTES, "interstate": "no"}, lead_days=1)
    assert client.post(BASE + path, json=data).status_code == 409
    assert search(client)["candidate_offer_ids"] == ["faster"]
    assert not store.list("local", "drafts")


def test_marketplace_delivery_and_withdrawal_rechecked_without_private_facts(client):
    remote = seed(status="draft", marketplace=True, listed_by="seller",
                  attributes={**ROUTES, "contact": "private", "batch": "hidden"})
    store.atomic("other", lambda tx: marketplace.sync(tx, {**remote, "status": "published"}))
    assert not search(client, destination="London, UK")["offers"]
    result = search(client, destination="Dubai, UAE")
    row, = result["offers"]
    assert row["marketplace"] and row["attributes"] == ROUTES and row["delivery_days"] == 9
    assert "private" not in json.dumps(result)
    store.atomic("other", lambda tx: marketplace.sync(tx, {
        **remote, "status": "published", "attributes": {**ROUTES, "international": "no"},
    }))
    assert client.post(BASE + "/approvals", json={
        "run_id": result["run_id"], "offer_id": row["offer_id"],
    }).status_code == 409


def test_unknown_and_all_country_coverage_are_distinct_from_product_claims(client):
    seed(attributes={**ROUTES, "export_countries": "all"})
    assert search(client, destination="London, UK")["offers"][0]["delivery_days"] == 9
    assert not search(client, product_query="Steel cable Gujarat")["offers"]
    seed(attributes={**ROUTES, "international_days": "soon"})
    result = search(client, destination="Dubai, UAE")
    assert result["offers"][0]["delivery_days"] is None
    assert "unconfirmed" in result["public_summary"]
    seed()
    assert "unconfirmed" in search(client)["public_summary"]


@pytest.mark.parametrize("product", ["humans", "kids", "weapons"])
def test_prohibited_requests_rejected_on_create_and_edit(client, product):
    body = brief(product_query=product)
    response = client.post(BASE + "/requests", json=body)
    assert response.status_code == 422 and response.json()["error"]["message"] == trade_policy.REFUSAL
    assert not store.list("local", "requests")
    req, _ = plan(client)
    path = BASE + "/requests/" + req["request_id"]
    assert client.patch(path, json={**body, "expected_version": 1}).status_code == 422
    assert client.get(path).json() == req


def test_historical_prohibited_offers_and_drafts_are_inaccessible(client, monkeypatch):
    seed(product_name="Steel cable weapons")
    assert not search(client)["offers"]
    seed(attributes={"description": "weapons"})
    assert not search(client)["offers"]
    seed()
    path, data, _ = review(client)
    post(client, path, **data)
    monkeypatch.setattr(trade_policy, "prohibited_trade", lambda name: name == "Steel cable")
    assert client.get(BASE + "/drafts").json() == []
    assert client.post(BASE + path, json=data).status_code == 422
