"""The same published claims must be usable at discovery and at review time."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from samanvaya.intelligence import service
from samanvaya.main import create_app
from samanvaya.product import access, sourcing, supplier
from samanvaya.product.evidence_policy import (
    checked_evidence_labels, evidence_label, evidence_labels,
)
from samanvaya.product.store import store

NOW = datetime(2030, 4, 10, 12, tzinfo=UTC)
OFFER = {
    "supplier_id": "demo", "supplier_name": "Synthetic Works", "offer_id": "offer-1",
    "product_name": "Steel wire", "attributes": {"SKU": "W-007", "lotNumber": "LOT-18"},
}
FILE = {"scope": "product", "reference": "Steel wire", "name": "Quality.png"}


def check(fields, *, offer=OFFER, now=NOW, **metadata):
    return checked_evidence_labels({**FILE, **metadata, "fields": fields}, offer, now)


@pytest.mark.parametrize("metadata", [
    {"scan_status": "pending"}, {"scan_status": "infected"}, {"scan_status": None},
    {"purpose": "certificate", "scan_status": "clean"},
    {"certificate_check": {"status": "reference_match"}},
    *({"scan_status": "clean", "certificate_check": {"status": status}}
      for status in ("mismatch", "not_certificate", "unavailable", "unknown", None)),
])
def test_unusable_file_cannot_supply_reviewed_labels(metadata):
    assert check({"standard": "ISO 9001"}, **metadata) is None


@pytest.mark.parametrize("status", ["reference_match", "unsupported"])
def test_only_reviewed_labels_survive_a_format_check(status):
    report = {"status": status, "fields": {"standard": "ISO 9001"}}
    assert check({"type": "Quality"}, scan_status="clean", certificate_check=report) == {"quality"}


def test_labels_only_come_from_whole_reviewed_claims():
    fields = {"documentType": "Invoice", "issuer": "Quality", "notes": "ISO 9001"}
    assert check(fields) == {"invoice"}
    assert check({"issuer": "Quality"}) == set()
    assert check({"notes": "ISO 9001"}, name="ISO 9001.pdf") == set()
    assert check({"standard": "ISO 90011", "certificate ID": "Q-4"}) == {"iso 90011", "q 4"}
    assert check({"certificate_type": "Quality", "standard": "ISO 9001"}) == {
        evidence_label(" QUALITY "), evidence_label("ＩＳＯ-９００１"),
    }
    assert check({"title": "गुणवत्ता"}) == {"गुणवत्ता"}
    assert check({"certification": "not organic"}) == {"not organic"}
    assert evidence_label("Q-4.1") != evidence_label("Q-41")
    assert evidence_label("ISO 9001:2015") != evidence_label("ISO 9001")
    assert evidence_label("A+") != evidence_label("A")
    assert evidence_label("---") == ""


@pytest.mark.parametrize("key", [
    "expires_on", "expiresAt", "expiry", "expiryDate", "expiration date",
    "Expiration_Date", "Date of Expiry", "valid_until", "Valid through",
    "validTo", "valid-till", "Certificate Expiry Date", "documentExpirationDate", "notAfter",
])
def test_expiry_day_includes_the_entire_utc_day(key):
    fields = {"type": "Quality", key: "2030-04-10"}
    tomorrow = datetime(2030, 4, 11, tzinfo=UTC)
    assert check(fields, now=tomorrow - timedelta(microseconds=1)) == {"quality"}
    assert check(fields, now=tomorrow) is None


@pytest.mark.parametrize("key", [
    "issued_on", "issueDate", "issued at", "date of issue", "dateIssued",
    "valid_from", "validityStartDate", "effective date", "certificateValidFrom", "notBefore",
])
def test_future_issuance_and_effective_dates_fail_closed(key):
    assert check({"type": "Quality", key: "2030-04-11"}) is None
    assert check({"type": "Quality", key: "2030-04-10T17:30:01+05:30"}) is None
    assert check({"type": "Quality", key: "2030-04-10T17:30:00+05:30"}) == {"quality"}
    assert check({"type": "Quality", key: "2030-04-10"}) == {"quality"}


def test_precise_expiry_is_exclusive_and_rechecked_even_for_unlabelled_links():
    fields = {"issuer": "Test Labs", "expiration date": "2030-04-10T17:30:01+05:30"}
    assert check(fields, expires_at="2030-04-10T12:00:01Z") == set()
    assert check(fields, now=NOW + timedelta(seconds=1)) is None
    assert check({"type": "Quality"}, expires_at=NOW.isoformat()) is None
    assert check({"type": "Quality"}, published_at="2030-04-11") is None
    assert check({"type": "Quality"}, now=NOW.replace(tzinfo=None)) is None


@pytest.mark.parametrize("bad", [
    "", None, 2030, "unknown", "2030-02-29", "04/11/2030", "2030-04-10T13:00:00",
    "2030-04-10T13:00:00+00:90", "2030-04-10X13:00:00Z", "0001-01-01T00:00:00+05:30",
])
def test_malformed_dates_cannot_be_ignored(bad):
    for key in ("expires_on", "issuedAt", "validFrom"):
        assert check({"type": "Quality", key: bad}) is None


@pytest.mark.parametrize("conflict", [
    {"expiry": "2020-01-01", "expires_on": "2031-01-01"},
    {"expires_on": "2031-01-01", "Expires On": "2032-01-01"},
    {"issued_at": "2029-01-01", "issueDate": "2028-01-01"},
    {"validFrom": "2031-01-01", "expiry": "2029-01-01"},
    {"document_type": "Invoice", "Document Type": "Quality"},
    {"type": "Quality", "evidenceType": "Insurance"},
    {"standard": "ISO 14001", "STANDARD": "ISO 9001"},
    {"certificateID": "Q-19", "certificate number": "Q-18"},
    {"covered_product": "W-008", "Covered Product": "W-007"},
    {"batch": "LOT-19", "lot": "LOT-18"},
    {"certificateStatus": "Revoked"},
    {"certificate_revoked": "yes"},
    {"isSuspended": "true"},
    {"valid": "false"},
    {"expired": "unknown"},
])
def test_conflicts_cannot_be_hidden_by_alias_order(conflict):
    fields = {"title": "Quality", **conflict}
    assert check(fields) is None
    assert check(dict(reversed(fields.items()))) is None
    assert evidence_labels({**FILE, "fields": fields}, OFFER, NOW) == set()


def test_agreeing_aliases_and_independent_dates_are_valid():
    fields = {
        "type": "Quality", "documentType": "QUALITY", "certificate_number": "Q-4",
        "isValid": "Yes", "revoked": "false",
        "certificateId": "q 4", "issued_on": "2030-01-01", "validFrom": "2030-02-01",
        "expiry_date": "2030-04-30", "expiresAt": "2030-05-01T00:00:00Z",
    }
    assert check(fields) == {"quality", "q 4"}
    assert check(fields, expires_at="2031-01-01") is None


@pytest.mark.parametrize(("scope", "reference"), [
    ("company", "Synthetic Works"), ("company", "demo"), ("product", "offer-1"),
    ("product", "W-007"), ("product", "Steel wire"), ("batch", "LOT-18"),
])
def test_each_coverage_claim_must_match_even_under_broader_scope(scope, reference):
    fields = {"standard": "ISO 9001", "supplier_name": "Synthetic Works",
              "coveredProduct": "W-007", "batch_number": "LOT-18"}
    assert check(fields, scope=scope, reference=reference) == {"iso 9001"}
    for key in ("supplier_name", "coveredProduct", "batch_number", "SKU"):
        assert check({**fields, key: "Other"}, scope=scope, reference=reference) is None


@pytest.mark.parametrize(("scope", "reference"), [
    ("company", "Other Works"), ("company", ""), ("product", "W-008"),
    ("product", "Steel"), ("batch", "LOT-19"), ("batch", "W-007"), ("other", "demo"),
])
def test_scope_reference_must_be_bound_to_the_offer(scope, reference):
    assert check({"type": "Quality"}, scope=scope, reference=reference) is None


def test_ambiguous_or_incomplete_records_fail_closed():
    for attrs in (None, {"lot": "LOT-19", "batch": "LOT-18"}, {"sku": "W-007", "SKU": "W-008"}):
        assert check({"type": "Quality"}, offer={**OFFER, "attributes": attrs}) is None
    for fields in (None, [], {}, {"type": " "}, {"type": ["Quality"]}):
        assert check(fields) is None


@pytest.mark.parametrize("required", [[], ["Quality"]])
def test_unchanged_evidence_can_expire_during_approval(monkeypatch, tmp_path, required):
    monkeypatch.setenv("SAMANVAYA_LOCAL", "1")
    for name in ("K_SERVICE", "TEXT_MODEL", "GOOGLE_CLOUD_PROJECT"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(store, "records", {})
    now = NOW

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return now.astimezone(tz) if tz else now.replace(tzinfo=None)

    monkeypatch.setattr(service, "datetime", Clock)
    monkeypatch.setattr(sourcing, "_now", lambda: now)
    monkeypatch.setattr(supplier, "_now", lambda: now.isoformat())
    fid = "b" * 32
    expiry = now + timedelta(seconds=30)
    store.put("local", "files", fid, {
        **FILE, "file_id": fid, "supplier_id": "demo", "status": "published",
        "source_revision": "rev1",
        "fields": {"documentType": "Quality", "expiration date": expiry.isoformat()},
    })
    base = "/api/v1/workspaces/local"
    with TestClient(create_app(tmp_path), headers={"Authorization": "Bearer local"}) as client:
        def post(path, **body):
            response = client.post(base + path, json=body)
            assert response.status_code == 200, response.text
            return response.json()

        draft = post("/catalogue", supplier_id="demo", supplier_name="Synthetic Works",
                     product_name="Steel wire", profile_id="general", attributes={},
                     quantity="10", unit="kg", currency="INR", price_minor=100,
                     lead_days=1, evidence_ids=[fid])
        oid = draft["offer_id"]
        post(f"/catalogue/{oid}/publish", draft_id=draft["draft_id"], expected_revision=None)
        buyer = {"uid": "separatebuyer", "role": "buyer"}
        assert client.put(base + "/members", json=buyer).status_code == 200
        client.app.dependency_overrides[access.principal] = lambda: buyer
        req = post("/requests", profile_id="general", profile_version=1,
                   product_query="Steel wire", quantity="10", unit="kg", currency="INR",
                   budget_minor=None, deadline="2030-04-13", destination="Pune",
                   required_evidence=required)

        def search(key):
            run = post("/runs", request_id=req["request_id"], requirement_version=1,
                       idempotency_key=key)
            return post(f"/runs/{run['run_id']}/execute")

        result = search("before")
        assert result["candidate_offer_ids"] == [oid]
        approval = post("/approvals", run_id=result["run_id"], offer_id=oid)
        now = expiry
        assert now < datetime.fromisoformat(approval["expires_at"])
        response = client.post(base + f"/approvals/{approval['approval_id']}/confirm", json={
            "approved": True, "payload_hash": approval["payload_hash"], "idempotency_key": "save",
        })
        assert response.status_code == 409
        assert client.get(base + "/drafts").json() == []
        assert search("after")["candidate_offer_ids"] == []
