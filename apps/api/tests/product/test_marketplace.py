"""Cross-workspace discovery via the real HTTP, voice, manager and review paths."""

import asyncio
import json
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import firebase_admin
import pytest
from fastapi.testclient import TestClient
from firebase_admin import auth

from samanvaya.main import create_app
from samanvaya.product import access, sourcing
from samanvaya.product.conversation import Conversation
from samanvaya.product.store import local_mode, store


RICE = "Basmati Rice"
SELLER = "seller-account"
BUYER = "buyer-account"
FILE = "c" * 32
PRIVATE = {
    "contact": "private-contact@example.test", "phone": "555-0100",
    "grade": "SecretGrade", "batch": "warehouse-private",
}
DISCOVERY = "/catalogue?sourcing=true"


def stamp(days=0):
    return (datetime.now(UTC) + timedelta(days=days)).isoformat()


@dataclass(frozen=True)
class Desk:
    client: TestClient
    uid: str
    wid: str
    supplier_id: str = "primary"

    def request(self, method, path, body=None, *, status=200):
        headers = {"Authorization": f"Bearer {self.uid}"} if self.uid else {}
        url = f"/api/v1/workspaces/{self.wid}{path}"
        response = self.client.request(method, url, headers=headers, json=body)
        assert response.status_code == status, (method, path, response.status_code, response.text)
        return response

    def get(self, path=DISCOVERY):
        return self.request("GET", path).json()

    def post(self, path, body):
        return self.request("POST", path, body).json()

    def member(self, uid, role, supplier_id=""):
        self.request("PUT", "/members", {"uid": uid, "role": role, "supplier_id": supplier_id})
        return replace(self, uid=uid, supplier_id=supplier_id)

    def draft(self, *, status=200, **changes):
        return self.request("POST", "/catalogue", {
            "supplier_id": self.supplier_id, "supplier_name": "River Mill", "product_name": RICE,
            "quantity": "100", "unit": "KG", "price_minor": 10000, "currency": "INR",
            "profile_id": "general", "attributes": PRIVATE, "lead_days": 7,
            "observed_at": stamp(-1), "expires_at": stamp(30), "evidence_ids": [], **changes,
        }, status=status).json()

    def publish(self, previous=None, **changes):
        draft = self.draft(offer_id=previous["offer_id"] if previous else None, **changes)
        return self.post(f"/catalogue/{draft['offer_id']}/publish", {
            "draft_id": draft["draft_id"],
            "expected_revision": previous["source_revision"] if previous else None,
        })

    def visibility(self, offer, listed=True, *, status=200):
        updated = self.request("PUT", f"/catalogue/{offer['offer_id']}/marketplace", {
            "listed": listed, "expected_revision": offer["source_revision"],
        }, status=status).json()
        if status == 200:
            assert updated["offer_id"] == offer["offer_id"]
            assert updated["marketplace"] is listed
            assert updated["source_revision"] and updated["source_revision"] != offer["source_revision"]
        return updated

    def search(self, *, status=200, **changes):
        req = self.post("/requests", {
            "product_query": RICE, "quantity": "12.5", "unit": "kg",
            "profile_id": "general", "profile_version": 1, "currency": "INR",
            "budget_minor": None, "required_evidence": [], "deadline": stamp(14)[:10],
            "destination": "Pune", **changes,
        })
        run = self.post("/runs", {
            "request_id": req["request_id"], "requirement_version": req["requirement_version"],
            "idempotency_key": uuid4().hex,
        })
        return self.request("POST", f"/runs/{run['run_id']}/execute", {}, status=status).json()

    def voice(self, product=RICE):
        events = []

        async def emit(event):
            events.append(event)

        conversation = Conversation(access.member_context(self.wid, self.uid), emit)
        result = asyncio.run(conversation.call("lookup_catalogue", {"product": product}))
        event, = events
        assert event["type"] == "catalogue"
        assert len(event["offers"]) == len(result["offers"])
        return event["offers"], result


@pytest.fixture
def desks(monkeypatch, tmp_path):
    # Exercise token parsing, verified email, membership and role checks. Replace only
    # the external Firebase boundary. All transactions use fresh in-memory dictionaries.
    monkeypatch.setenv("SAMANVAYA_LOCAL", "1")
    for key in ("K_SERVICE", "TEXT_MODEL", "LIVE_MODEL", "MODEL_LOCATION"):
        monkeypatch.delenv(key, raising=False)
    assert local_mode()
    monkeypatch.setattr(store, "records", {})
    monkeypatch.setattr(store, "files", {})
    monkeypatch.setattr(access, "local_mode", lambda: False)
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "offline-auth-fixture")
    monkeypatch.setattr(firebase_admin, "get_app", lambda: object())

    def verify(token, *, app):
        if token == "invalid":
            raise ValueError("Unknown test token")
        return {"uid": token, "email": f"{token}@example.test", "email_verified": token != "unverified"}

    monkeypatch.setattr(auth, "verify_id_token", verify)
    with TestClient(create_app(tmp_path)) as client:
        yield Desk(client, SELLER, access.personal(SELLER)), Desk(client, BUYER, access.personal(BUYER))


def test_existing_and_new_offers_are_private_until_separate_opt_in(desks):
    seller, buyer = desks
    local_reader = seller.member("private-reader", "buyer")
    current = seller.publish()
    assert not current.get("marketplace")
    assert buyer.get() == buyer.get("/catalogue") == []
    assert buyer.search()["offers"] == []
    assert buyer.voice()[0] == []
    # An old record has no marketplace field at all.
    oid = current["offer_id"]
    legacy = store.get(seller.wid, "offers", oid)
    legacy.pop("marketplace", None)
    store.put(seller.wid, "offers", oid, legacy)
    assert buyer.get() == []
    local, = local_reader.get()
    assert local["offer_id"] == oid and local["attributes"] == PRIVATE
    assert "marketplace" not in local
    draft = seller.draft()
    seller.draft(marketplace=True, status=422)
    seller.request("POST", f"/catalogue/{draft['offer_id']}/publish", {
        "draft_id": draft["draft_id"], "expected_revision": None, "marketplace": True,
    }, status=422)
    seller.visibility({**draft, "source_revision": "unpublished"}, status=404)
    assert buyer.get() == []
    listed = seller.visibility(current)
    assert seller.get("/catalogue") == [listed]
    assert buyer.get("/catalogue") == []
    assert len(buyer.get()) == 1


def test_verified_buyer_and_supplier_ownership_are_required(desks):
    seller, buyer = desks
    current = seller.publish()
    reader = seller.member("read-only-user", "buyer")
    rival = seller.member("other-supplier", "supplier", "another-mill")
    for uid, status in [("", 401), ("invalid", 401), ("unverified", 403), ("outsider", 403)]:
        actor = replace(seller, uid=uid)
        actor.request("GET", DISCOVERY, status=status)
        actor.visibility(current, status=status)
    rival.request("GET", DISCOVERY, status=403)
    reader.visibility(current, status=403)
    rival.visibility(current, status=404)
    buyer.visibility(current, status=404)
    assert buyer.get() == []
    public = seller.visibility(current)
    assert len(buyer.get()) == 1
    unverified = replace(buyer, uid="unverified", wid=access.personal("unverified"))
    unverified.request("GET", DISCOVERY, status=403)
    replace(buyer, uid="").request("GET", DISCOVERY, status=401)
    rival.request("GET", DISCOVERY, status=403)
    replace(seller, uid=BUYER).request("GET", "/catalogue", status=403)
    rival.visibility(public, False, status=404)
    reader.visibility(public, False, status=403)
    assert len(buyer.get()) == 1


def test_visibility_is_strict_and_revision_bound(desks):
    seller, buyer = desks
    offer = seller.publish()
    path = f"/catalogue/{offer['offer_id']}/marketplace"
    for invalid in [{"listed": True}, {"expected_revision": offer["source_revision"]},
                    {"listed": True, "expected_revision": None},
                    {"listed": "true", "expected_revision": offer["source_revision"]},
                    {"listed": 1, "expected_revision": offer["source_revision"]},
                    {"listed": True, "expected_revision": offer["source_revision"], "wid": buyer.wid}]:
        seller.request("PUT", path, invalid, status=422)
    assert buyer.get() == []
    pending = seller.draft(offer_id=offer["offer_id"], quantity="150")
    listed = seller.visibility(offer)
    seller.visibility(offer, False, status=409)
    seller.request("POST", f"/catalogue/{offer['offer_id']}/publish", {
        "draft_id": pending["draft_id"], "expected_revision": offer["source_revision"],
    }, status=409)
    assert seller.get("/catalogue") == [listed]
    assert buyer.get()[0]["quantity"] == "100"
    hidden = seller.visibility(listed, False)
    seller.visibility(listed, True, status=409)
    assert seller.get("/catalogue") == [hidden]
    assert buyer.get() == []


def test_edits_refresh_public_stock_and_price_until_withdrawn(desks):
    seller, buyer = desks
    listed = seller.visibility(seller.publish())
    first, = buyer.get()
    edited = seller.publish(listed, price_minor=8750, quantity="23.5")
    assert edited["marketplace"] is True
    seller.visibility(listed, False, status=409)
    current, = buyer.get()
    assert current["offer_id"] == first["offer_id"]
    assert current["source_revision"] != first["source_revision"]
    assert (current["quantity"], current["price_minor"]) == ("23.5", 8750)
    assert buyer.search(quantity="24")["offers"] == []
    assert buyer.search(budget_minor=109374)["offers"] == []
    found, = buyer.search(budget_minor=109375)["offers"]
    assert found["source_revision"] == current["source_revision"]
    hidden = seller.visibility(edited, False)
    assert buyer.get() == [] and buyer.voice()[0] == []
    assert buyer.search()["offers"] == []
    amended = seller.publish(hidden, price_minor=7000)
    assert not amended.get("marketplace")
    assert buyer.get() == []
    assert seller.get("/catalogue")[0]["price_minor"] == 7000


@pytest.mark.parametrize("change", [
    {"quantity": "0"}, {"observed_at": stamp(1)}, {"observed_at": stamp(-5), "expires_at": stamp(-1)},
])
def test_unavailable_public_stock_is_not_discoverable(desks, change):
    seller, buyer = desks
    listed = seller.visibility(seller.publish())
    revised = seller.publish(listed, **change)
    assert revised["marketplace"] is True
    assert buyer.get() == [] and buyer.voice()[0] == []
    assert buyer.search()["offers"] == []
    seller.publish(revised, quantity="100")
    assert len(buyer.get()) == 1


def test_discovery_merges_private_and_listed_offers_without_duplicates(desks):
    seller, buyer = desks
    # Both personal workspaces use "primary". These are distinct suppliers.
    seller.publish(supplier_name="Other private", price_minor=1)
    remote = seller.visibility(seller.publish())
    local = buyer.member("local-seller", "supplier", "local-mill")
    private = local.publish(supplier_name="Private Mill", price_minor=9000)
    shared = local.visibility(local.publish(supplier_name="Shared Mill", price_minor=11000))
    buyer.visibility(buyer.publish(supplier_name="Self", price_minor=2))

    rows = buyer.get()
    assert len(rows) == 3
    by_name = {row["supplier_name"]: row for row in rows}
    public = by_name["River Mill"]
    assert public["marketplace"] is True and public["offer_id"].startswith("market_")
    assert remote["offer_id"] not in public["offer_id"]
    assert public["supplier_id"] != remote["supplier_id"]
    for original in (private, shared):
        row = by_name[original["supplier_name"]]
        assert "marketplace" not in row and row["offer_id"] == original["offer_id"]
        assert row["attributes"] == PRIVATE

    result = buyer.search()
    ids = [private["offer_id"], public["offer_id"], shared["offer_id"]]
    assert result["candidate_offer_ids"] == ids
    assert [row["offer_id"] for row in result["offers"]] == ids
    assert result["source_versions"] == {row["offer_id"]: row["source_revision"] for row in rows}
    assert ["marketplace" in row for row in result["offers"]] == [False, True, False]
    cards, _ = buyer.voice()
    assert len(cards) == 3
    assert {card["supplier_name"] for card in cards} == set(by_name)
    for card in cards:
        if card["supplier_name"] == "River Mill":
            assert card["marketplace"] is True
        else:
            assert "marketplace" not in card


def test_same_person_selling_from_two_workspaces_cannot_buy_either_listing(desks):
    seller, buyer = desks
    agent = buyer.member(SELLER, "supplier", "second-business")
    seller.visibility(seller.publish(supplier_name="First business"))
    agent.visibility(agent.publish(supplier_name="Second business"))
    third = replace(buyer, uid="third-owner", wid=access.personal("third-owner"))
    elsewhere = third.member(SELLER, "buyer")
    assert {r["supplier_name"] for r in third.get()} == {"First business", "Second business"}
    for desk in (seller, elsewhere):
        assert desk.get() == [] and desk.voice()[0] == []
        assert desk.search()["offers"] == []


def test_supplier_affiliation_follows_buyer_across_workspaces_and_role_changes(desks):
    first, second = desks
    # A colleague published the offer, so checking only the publishing UID is insufficient.
    publisher = first.member("mill-manager", "supplier", "mill")
    first.member("mill-staff", "supplier", "mill")
    publisher.visibility(publisher.publish(supplier_name="Affiliated Mill"))
    other = second.member("other-manager", "supplier", "mill")
    other.visibility(other.publish(supplier_name="Unrelated Mill"))
    staff = replace(first, uid="mill-staff", wid=access.personal("mill-staff"))
    for role in (None, "remove", "buyer"):
        if role:
            first.member("mill-staff", role)
        # The same supplier ID in a different workspace must stay discoverable.
        for rows in (staff.get(), staff.search()["offers"], staff.voice()[0]):
            assert [row["supplier_name"] for row in rows] == ["Unrelated Mill"]


def test_preexisting_supplier_membership_also_excludes_own_business(desks):
    owner, buyer = desks
    manager = owner.member("rice-manager", "supplier", "rice-co")
    # A membership created before marketplace support has only the original fields.
    store.put(owner.wid, "members", buyer.uid, {
        "uid": buyer.uid, "roles": ["supplier"], "supplier_ids": ["rice-co"],
    })
    manager.visibility(manager.publish())
    counts = {"catalogue": len(buyer.get()), "search": len(buyer.search()["offers"]),
              "voice": len(buyer.voice()[0])}
    assert counts == {"catalogue": 0, "search": 0, "voice": 0}


def test_same_local_record_ids_in_different_workspaces_are_independent(desks):
    seller, buyer = desks
    second = replace(seller, uid="second-owner", wid=access.personal("second-owner"))
    product = seller.publish()
    # Imported catalogues can reuse their local IDs, even with the same supplier name.
    copy = {**product, "published_by": second.uid, "drafted_by": second.uid, "price_minor": 6900}
    store.put(second.wid, "offers", product["offer_id"], copy)
    listed = seller.visibility(product)
    second.visibility(copy)
    rows = buyer.get()
    assert len(rows) == len({r["offer_id"] for r in rows}) == 2
    assert len({r["supplier_id"] for r in rows}) == 2
    assert [r["price_minor"] for r in buyer.search()["offers"]] == [6900, 10000]
    seller.visibility(listed, False)
    remaining, = buyer.get()
    assert remaining["price_minor"] == 6900


def with_private_evidence(seller):
    store.put(seller.wid, "files", FILE, {
        "file_id": FILE, "name": "private-lab-report.pdf", "supplier_id": seller.supplier_id,
        "scope": "product", "reference": RICE, "status": "published", "published_at": stamp(-1),
        "source_revision": "secret-document-revision",
        "fields": {"document_type": "Quality", "issuer": "Private laboratory"},
    })
    return seller.visibility(seller.publish(evidence_ids=[FILE]))


def check_projection(public, source):
    visible = {
        "supplier_name", "product_name", "profile_id", "profile_version", "unit", "quantity",
        "price_minor", "currency", "lead_days", "observed_at", "published_at", "expires_at",
    }
    assert {key: public[key] for key in visible} == {key: source[key] for key in visible}
    assert public["marketplace"] is True
    assert public["offer_id"].startswith("market_")
    assert public["source_revision"] and public["supplier_id"] != source["supplier_id"]
    assert not public.get("evidence_ids") and not public.get("evidence_revisions")
    assert not public.get("attributes")
    assert set(public) <= visible | {
        "marketplace", "offer_id", "supplier_id", "source_revision",
        "attributes", "evidence_ids", "evidence_revisions",
    }


def check_private_data_absent(seller, source, *outputs):
    text = json.dumps(outputs)
    for secret in (seller.uid, seller.wid, source["offer_id"], source["source_revision"],
                   *PRIVATE.values(), FILE, "secret-document-revision", "private-lab-report.pdf",
                   "Private laboratory", "published_by", "drafted_by", "listed_by",
                   "visibility_changed_at"):
        assert secret not in text


def review(buyer, proposal):
    return buyer.post("/approvals", {
        "run_id": proposal["run_id"], "offer_id": proposal["candidate_offer_ids"][0],
    })


def confirm(buyer, snapshot, *, status=200, **changes):
    return buyer.request("POST", f"/approvals/{snapshot['approval_id']}/confirm", {
        "approved": True, "payload_hash": snapshot["payload_hash"],
        "idempotency_key": snapshot["approval_id"], **changes,
    }, status=status).json()


def test_certification_claims_are_allowlisted_and_never_evidence(desks):
    seller, buyer = desks
    source = seller.visibility(seller.publish(attributes={
        **PRIVATE, "certified": "yes", "upload_ready": "yes",
        "certifications": "ISO 9001, private@example.test, GOTS, ISO 9001 John, iso 9001",
    }))
    public, = buyer.get()
    cards, result = buyer.voice()
    proposal = buyer.search()
    expected = {"certified": "yes", "upload_ready": "yes", "certifications": "ISO 9001, GOTS",
                "certification_status": "unverified"}
    for item in (public, cards[0], result["offers"][0], proposal["offers"][0],
                 review(buyer, proposal)["offer"]):
        assert item["attributes"] == expected
    assert "unverified" in result["summary"] and "unverified" in proposal["public_summary"]
    assert not result["offers"][0]["evidence_count"]
    assert not buyer.search(required_evidence=["ISO 9001"])["offers"]
    assert not buyer.search(product_query=RICE + " GOTS")["offers"]
    check_private_data_absent(seller, source, public, cards, result, proposal)


@pytest.mark.parametrize("label", [
    "Issuer-verified certificate", "verified certifications", "Certificates verified by issuer",
    "Verified ISO 9001", "Verified certs", "VERIFIED_CERTIFICATE",
])
def test_issuer_verification_cannot_be_supplied_by_a_reviewed_title(desks, label):
    seller, _ = desks
    buyer = seller.member("local-reader", "buyer")
    with_private_evidence(seller)
    file = store.get(seller.wid, "files", FILE)
    file.update(scan_status="clean", certificate_check={"status": "reference_match"},
                fields={"title": label, "standard": "ISO 9001"})
    store.put(seller.wid, "files", FILE, file)
    assert buyer.search(required_evidence=["ISO 9001"])["offers"]
    result = buyer.search(required_evidence=[label])
    assert not result["offers"] and "Issuer verification is unavailable" in result["public_summary"]
    assert not buyer.search(product_query=f"{RICE} with {label}")["offers"]
    cards, preview = buyer.voice(f"{RICE} with {label}")
    assert not cards and "Issuer verification is unavailable" in preview["summary"]


@pytest.mark.parametrize("change", [
    {"scan_status": "pending"}, {"scan_status": "infected"},
    {"certificate_check": {"status": "mismatch"}},
])
def test_scan_or_check_change_blocks_review_and_voice_without_a_revision_change(desks, change):
    seller, _ = desks
    buyer = seller.member("local-reader", "buyer")
    with_private_evidence(seller)
    file = store.get(seller.wid, "files", FILE)
    file.update(scan_status="clean", certificate_check={"status": "reference_match"})
    store.put(seller.wid, "files", FILE, file)
    snapshot = review(buyer, buyer.search(required_evidence=["Quality"]))
    store.put(seller.wid, "files", FILE, {**file, **change})
    confirm(buyer, snapshot, status=409)
    assert not buyer.search(required_evidence=["Quality"])["offers"]
    assert not buyer.voice()[0][0]["evidence_count"]


def test_voice_followup_respects_verification_filter(desks):
    seller, buyer = desks
    seller.visibility(seller.publish())
    events = []

    async def emit(event):
        events.append(event)

    call = Conversation(access.member_context(buyer.wid, buyer.uid), emit).call
    assert asyncio.run(call("lookup_catalogue", {"product": RICE}))["offers"]
    result = asyncio.run(call("search_offers", {"required_evidence": ["verified certification"]}))
    assert "Issuer verification is unavailable" in result["summary"]
    assert not result["offers"] and not events[-1]["offers"]


def test_global_projection_survives_replay_review_and_explicit_approval_without_leaks(desks):
    seller, buyer = desks
    source = with_private_evidence(seller)
    public, = buyer.get()
    check_projection(public, source)
    assert source["attributes"] == PRIVATE and source["evidence_ids"] == [FILE]
    assert buyer.get("/files") == []
    buyer.request("GET", f"/files/{FILE}", status=404)
    replace(seller, uid=BUYER).request("GET", f"/files/{FILE}", status=403)

    proposal = buyer.search()
    run_id = proposal["run_id"]
    oid = public["offer_id"]
    assert proposal["candidate_offer_ids"] == [oid]
    assert proposal["source_versions"] == {oid: public["source_revision"]}
    assert proposal["offers"] == [public]
    assert buyer.post(f"/runs/{run_id}/execute", {}) == proposal
    stream = buyer.request("GET", f"/runs/{run_id}/events").text
    assert "run.completed" in stream and oid in stream
    buyer.request("POST", "/approvals", {
        "run_id": run_id, "offer_id": source["offer_id"],
    }, status=404)
    snapshot = review(buyer, proposal)
    assert snapshot["offer"] == public
    assert buyer.get("/drafts") == []
    confirm(buyer, snapshot, approved=False, status=422)
    confirm(buyer, snapshot, payload_hash="0" * 64, status=409)
    peer = buyer.member("second-buyer", "buyer")
    peer.request("POST", "/approvals", {"run_id": run_id, "offer_id": oid}, status=404)
    confirm(peer, snapshot, status=404)
    assert buyer.get("/drafts") == []
    draft = confirm(buyer, snapshot)
    assert draft["offer"] == public and draft["stale"] is False
    assert confirm(buyer, snapshot) == draft
    assert buyer.get("/drafts") == [draft]
    assert peer.get("/drafts") == seller.get("/drafts") == []
    check_private_data_absent(seller, source, public, proposal, stream, snapshot, draft)
    seller.visibility(source, False)
    assert buyer.get("/drafts") == [{**draft, "stale": True}]


def test_private_facts_cannot_be_inferred_via_search_or_evidence_filters(desks):
    seller, buyer = desks
    source = with_private_evidence(seller)
    query = f"{RICE} {PRIVATE['grade']}"
    assert buyer.search(product_query=query)["offers"] == []
    assert buyer.voice(query)[0] == []
    assert buyer.search(required_evidence=["Quality"])["offers"] == []
    # The same source's authorized private view can match both facts.
    reader = seller.member("local-reader", "buyer")
    local, = reader.search(product_query=query, required_evidence=["Quality"])["offers"]
    assert local["offer_id"] == source["offer_id"] and "marketplace" not in local
    assert local["evidence_ids"] == [FILE] and local["attributes"] == PRIVATE


def test_preliminary_voice_and_followup_search_use_the_same_public_offer(desks):
    seller, buyer = desks
    source = with_private_evidence(seller)
    public, = buyer.get()
    events = []

    async def emit(event):
        events.append(event)

    conversation = Conversation(access.member_context(buyer.wid, buyer.uid), emit)

    def call(tool, **args):
        return asyncio.run(conversation.call(tool, args))

    lookup = call("lookup_catalogue", product=RICE)
    partial = call("search_offers", quantity="12.5")
    assert set(partial["missing"]) == {"deadline", "destination"}
    result = call("search_offers", deadline=stamp(14)[:10], destination="Pune")
    assert [e["type"] for e in events] == ["catalogue", "catalogue", "search_started", "search_result"]
    assert events[-1]["proposal"]["offers"] == [public]
    assert result["offers"][0]["base_total"] == "1250.00"
    for message in [lookup, partial, result]:
        offer, = message["offers"]
        assert offer["marketplace"] is True and offer["source_revision"] == public["source_revision"]
        assert not offer["evidence"] and offer["evidence_count"] == 0
    check_private_data_absent(seller, source, events, lookup, partial, result)
    for preview in events[:2]:
        card, = preview["offers"]
        assert card["marketplace"] is True and card["evidence_count"] == 0
        assert card.get("offer_id") == public["offer_id"]


def test_withdrawal_between_ranking_and_commit_stops_the_run(desks, monkeypatch):
    seller, buyer = desks
    listed = seller.visibility(seller.publish())
    original = sourcing.AgentServiceImpl.run_sourcing

    async def withdraw_after_ranking(*args, **kwargs):
        proposal = await original(*args, **kwargs)
        assert proposal["candidate_offer_ids"]
        await asyncio.to_thread(seller.visibility, listed, False)
        return proposal

    monkeypatch.setattr(sourcing.AgentServiceImpl, "run_sourcing", withdraw_after_ranking)
    buyer.search(status=409)
    run, = store.list(buyer.wid, "runs")
    assert run["status"] == "failed" and "result" not in run
    assert buyer.get() == [] and buyer.get("/drafts") == []


@pytest.mark.parametrize("change", ["price", "stock", "hide", "hide_then_relist", "affiliation"])
def test_pending_review_revalidates_public_revision_and_access(desks, change):
    seller, buyer = desks
    publisher = seller.member("publisher", "supplier", "rice-mill")
    listed = publisher.visibility(publisher.publish())
    proposal = buyer.search()
    snapshot = review(buyer, proposal)
    if change == "price":
        publisher.publish(listed, price_minor=9500)
    elif change == "stock":
        publisher.publish(listed, quantity="80")
    elif change == "affiliation":
        seller.member(BUYER, "supplier", "rice-mill")
    else:
        hidden = publisher.visibility(listed, False)
        if change == "hide_then_relist":
            publisher.visibility(hidden)
    rid = proposal["run_id"]
    buyer.request("POST", f"/runs/{rid}/execute", {}, status=409)
    confirm(buyer, snapshot, status=409)
    assert buyer.get("/drafts") == []
    buyer.request("POST", "/approvals", {
        "run_id": rid, "offer_id": proposal["candidate_offer_ids"][0],
    }, status=409)
    fresh = buyer.search()
    if change in ("hide", "affiliation"):
        assert fresh["offers"] == []
    else:
        assert fresh["offers"] and fresh["source_versions"] != proposal["source_versions"]
