"""Supplier HTTP contract tests with the local store and no model or cloud calls."""

from dataclasses import replace
from io import BytesIO

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from PIL import Image
from pypdf import PdfWriter

from samanvaya.product import supplier
from samanvaya.product.ports import RequestContext
from samanvaya.product.store import store

ROOT = "/api/v1/workspaces/local"
PRODUCT = {
    "supplier_id": "demo", "supplier_name": "Example", "product_name": "Packing paper",
    "quantity": "12.500", "unit": "kg", "price_minor": 4200, "currency": "INR",
    "profile_id": "general", "attributes": {"colour": "natural"}, "lead_days": None,
    "evidence_ids": [], "observed_at": "2026-12-01T12:00:00+00:00", "expires_at": None,
}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(supplier.malware, "require_clean", lambda data: None)
    monkeypatch.setenv("SAMANVAYA_LOCAL", "1")
    monkeypatch.delenv("K_SERVICE", raising=False)
    monkeypatch.delenv("TEXT_MODEL", raising=False)
    monkeypatch.delenv("GOOGLE_CLOUD_PROJECT", raising=False)
    store.reset()
    app = FastAPI()
    app.include_router(supplier.router)
    with TestClient(app, headers={"Authorization": "Bearer local"}) as http:
        yield http
    store.reset()


def _as(client, role, *supplier_ids):
    ctx = RequestContext("member", "local", frozenset([role]), frozenset(supplier_ids))
    client.app.dependency_overrides[supplier.context] = lambda: ctx


def _post(client, path, data):
    response = client.post(ROOT + path, json=data)
    assert response.status_code == 200, response.text
    return response.json()


def _image(fmt="PNG"):
    buffer = BytesIO()
    Image.new("RGB", (5, 5), "white").save(buffer, fmt)
    return buffer.getvalue()


def _upload(client, data=None, name="proof.png", mime="image/png", **form):
    return client.post(
        ROOT + "/files",
        data={"supplier_id": "demo", "scope": "product", "reference": "Packing paper", **form},
        files={"file": (name, _image() if data is None else data, mime)},
    )


def _extract(client, file, manual=True):
    return _post(client, "/extractions", {
        "file_id": file["file_id"], "profile_version": 1, "manual": manual,
    })


def _review(draft):
    return f"/extractions/{draft['extraction_id']}/publish", {
        "reviewed": True, "expected_revision": draft["source_revision"], "fields": {"issuer": "Reviewed"},
    }


def _publish(draft, revision=None):
    return f"/catalogue/{draft['offer_id']}/publish", {
        "draft_id": draft["draft_id"], "expected_revision": revision,
    }


def test_catalogue_competing_drafts_and_immutable_history(client):
    draft = _post(client, "/catalogue", PRODUCT)
    assert client.get(ROOT + "/catalogue").json() == []
    first = _post(client, *_publish(draft))
    assert first["quantity"] == "12.500" and first["price_minor"] == 4200
    assert first["published_at"] and "draft_id" not in first
    assert client.get(ROOT + "/catalogue").json() == [first]
    offer_id, revision = first["offer_id"], first["source_revision"]
    amended = {**PRODUCT, "offer_id": offer_id, "quantity": "0"}
    update = _post(client, "/catalogue", amended)
    obsolete = _post(client, "/catalogue", amended)
    path, body = _publish(update)
    assert client.post(ROOT + path, json=body).status_code == 409
    second = _post(client, *_publish(update, revision))
    assert second["source_revision"] != revision and second["quantity"] == "0"
    for expected in (revision, second["source_revision"]):
        path, body = _publish(obsolete, expected)
        assert client.post(ROOT + path, json=body).status_code == 409
    assert store.get("local", f"offers/{offer_id}/revisions", revision)["quantity"] == "12.500"
    assert store.get("local", "offers", offer_id) == {**second, "published_by": "local", "drafted_by": "local"}
    assert client.get(ROOT + "/catalogue").json() == [second]
    assert client.get(ROOT + "/catalogue?sourcing=true").json() == []


@pytest.mark.parametrize("invalid", [
    {"price_minor": 1.5}, {"price_minor": True}, {"price_minor": -1}, {"quantity": 1},
    {"quantity": "1e6"}, {"quantity": "-2"}, {"lead_days": -1}, {"profile_id": "other"},
    {"unit": " "}, {"attributes": {"weight": 5}}, {"source_revision": "client"},
    {"expires_at": "2025-12-01T00:00:00Z"}, {"observed_at": "yesterday"},
])
def test_invalid_catalogue_values(client, invalid):
    assert client.post(ROOT + "/catalogue", json={**PRODUCT, **invalid}).status_code == 422
    assert store.list("local", "offer_drafts") == []


def test_upload_private_then_review_and_buyer_download(client, monkeypatch):
    def unexpected_model():
        pytest.fail("Manual review must not construct a model service")

    monkeypatch.setattr(supplier, "AgentServiceImpl", unexpected_model)
    data = _image()
    file = _upload(client, data).json()
    assert file["status"] == "uploaded" and file["fields"] == {}
    assert client.get(ROOT + "/files").json() == [file]
    url = ROOT + "/files/" + file["file_id"]
    assert client.get(url).content == data
    draft = _extract(client, file)
    assert draft["suggested_fields"] == {} and draft["page_references"] == {}
    path, body = _review(draft)
    for invalid in ({"reviewed": False}, {"reviewed": 1}, {"fields": {}}, {"fields": {"issuer": " "}}):
        assert client.post(ROOT + path, json={**body, **invalid}).status_code == 422
    _as(client, "buyer", "demo")
    assert client.get(ROOT + "/files").json() == []
    assert client.get(url).status_code == 404
    assert client.post(ROOT + path, json=body).status_code == 403
    assert client.post(ROOT + "/catalogue", json=PRODUCT).status_code == 403
    _as(client, "supplier", "demo")
    published = _post(client, path, body)
    assert published["fields"] == body["fields"] and published["status"] == "published"
    assert published["source_revision"] != file["source_revision"]
    assert client.post(ROOT + path, json=body).status_code == 409
    _as(client, "buyer")
    assert client.get(ROOT + "/files").json() == [published]
    response = client.get(url)
    assert response.content == data and response.headers["content-type"] == "image/png"
    assert response.headers["content-disposition"].startswith("attachment")
    assert "no-store" in response.headers["cache-control"]


def test_evidence_must_be_current_published_and_from_same_supplier(client):
    file = _upload(client).json()
    product = {**PRODUCT, "evidence_ids": [file["file_id"]]}
    assert client.post(ROOT + "/catalogue", json=product).status_code == 404
    extraction = _extract(client, file)
    competing = _extract(client, file)
    published = _post(client, *_review(extraction))
    path, body = _review(competing)
    body["expected_revision"] = published["source_revision"]
    assert client.post(ROOT + path, json=body).status_code == 409
    _as(client, "supplier", "demo", "second")
    assert client.post(ROOT + "/catalogue", json={**product, "supplier_id": "second"}).status_code == 404
    draft = _post(client, "/catalogue", product)
    revised = _post(client, *_review(_extract(client, published)))
    path, body = _publish(draft)
    assert client.post(ROOT + path, json=body).status_code == 409
    assert store.list("local", "offers") == []
    offer = _post(client, *_publish(_post(client, "/catalogue", product)))
    assert offer["evidence_revisions"] == {file["file_id"]: revised["source_revision"]}


def test_supplier_and_workspace_access(client):
    assert client.get(ROOT + "/catalogue", headers={"Authorization": ""}).status_code == 401
    assert client.get("/api/v1/workspaces/another/catalogue").status_code == 403
    assert _upload(client, supplier_id="another").status_code == 403
    file = _upload(client).json()
    review_path, review = _review(_extract(client, file))
    draft = _post(client, "/catalogue", PRODUCT)
    path, body = _publish(draft)
    offer = _post(client, path, body)
    _as(client, "supplier", "another")
    assert client.get(ROOT + "/catalogue").json() == []
    assert client.get(ROOT + "/files").json() == []
    assert client.get(ROOT + "/files/" + file["file_id"]).status_code == 404
    assert client.post(ROOT + review_path, json=review).status_code == 404
    assert client.post(ROOT + path, json=body).status_code == 404
    assert client.post(ROOT + "/extractions", json={"file_id": file["file_id"], "profile_version": 1}).status_code == 404
    assert client.post(ROOT + "/catalogue", json=PRODUCT).status_code == 403
    other = {**PRODUCT, "supplier_id": "another", "offer_id": offer["offer_id"]}
    assert client.post(ROOT + "/catalogue", json=other).status_code == 404
    _as(client, "buyer")
    assert client.get(ROOT + "/catalogue").json() == [offer]


def test_supplier_in_another_workspace_cannot_reuse_ids(client):
    file = _upload(client).json()
    draft = _post(client, "/catalogue", PRODUCT)
    store.put("other", "members", "local", {"roles": ["supplier"], "supplier_ids": ["demo"]})
    root = "/api/v1/workspaces/other"
    assert client.get(root + "/files").json() == []
    assert client.get(root + "/files/" + file["file_id"]).status_code == 404
    path, body = _publish(draft)
    assert client.post(root + path, json=body).status_code == 404
    assert store.list("other", "offers") == []


def test_supported_uploads_and_invalid_files(client):
    buffer = BytesIO()
    pdf = PdfWriter()
    pdf.add_blank_page(width=72, height=72)
    pdf.write(buffer)
    assert _upload(client, buffer.getvalue(), "test.pdf", "application/pdf", scope="company").status_code == 200
    assert _upload(client, _image("JPEG"), "test.jpg", "image/jpeg", scope="batch").status_code == 200
    for _ in range(20):
        pdf.add_blank_page(width=72, height=72)
    oversized = BytesIO()
    pdf.write(oversized)
    for data, name, mime in [
        (b"", "empty.png", "image/png"), (_image(), "image.jpg", "image/jpeg"),
        (_image(), "image.png", "text/plain"), (b"%PDF-1.7\n", "doc.pdf", "application/pdf"),
        (oversized.getvalue(), "pages.pdf", "application/pdf"),
        (b"0" * (supplier.MAX_BYTES + 1), "too-big.png", "image/png"),
    ]:
        assert _upload(client, data, name, mime).status_code == 422
    assert _upload(client, reference=" ").status_code == 422
    assert _upload(client, scope="other").status_code == 422
    assert len(store.list("local", "files")) == 2


def test_model_is_bound_to_source_and_only_reviewed_fields_publish(client, monkeypatch):
    data = _image()
    file = _upload(client, data).json()
    other = _upload(client).json()

    async def extract(self, context, file_id, profile_version, gateway):
        with pytest.raises(HTTPException):
            await gateway.read_document(context, other["file_id"])
        with pytest.raises(HTTPException):
            await gateway.read_document(replace(context, workspace_id="another"), file_id)
        doc = await gateway.read_document(context, file_id)
        assert doc.content == data and doc.media_type == "image/png"
        return {
            "file_id": doc.file_id, "profile_version": profile_version, "source_revision": doc.source_revision,
            "suggested_fields": {"issuer": "Guess"}, "uncertain_fields": ["issuer"],
            "page_references": {"issuer": [1]},
        }

    monkeypatch.setattr(supplier.AgentServiceImpl, "extract_document", extract)
    draft = _extract(client, file, manual=False)
    assert draft["uncertain_fields"] == ["issuer"] and draft["page_references"] == {"issuer": [1]}
    assert store.get("local", "files", file["file_id"])["status"] == "uploaded"
    result = _post(client, *_review(draft))
    assert result["fields"] == {"issuer": "Reviewed"}
    assert store.get("local", "extractions", draft["extraction_id"])["suggested_fields"] == {"issuer": "Guess"}


def test_failed_extraction_never_publishes(client, monkeypatch):
    file = _upload(client).json()

    async def fail(*args):
        raise TimeoutError("private details")

    monkeypatch.setattr(supplier.AgentServiceImpl, "extract_document", fail)
    response = client.post(ROOT + "/extractions", json={"file_id": file["file_id"], "profile_version": 1})
    assert response.status_code == 503 and "private details" not in response.text
    failed, = store.list("local", "extractions")
    assert failed["status"] == "failed"
    path, body = _review(failed)
    assert client.post(ROOT + path, json=body).status_code == 409
    assert client.get(ROOT + "/files").json() == [file]


def test_manual_review_uses_write_budget_when_model_quota_is_exhausted(client, monkeypatch):
    file = _upload(client).json()
    calls = []

    def limit(ctx, kind):
        calls.append(kind)
        if kind == "extract":
            raise HTTPException(429, "Quota reached")

    monkeypatch.setattr(supplier, "budget", limit)
    body = {"file_id": file["file_id"], "profile_version": 1}
    assert client.post(ROOT + "/extractions", json=body).status_code == 429
    assert not store.list("local", "extractions")
    _post(client, *_review(_extract(client, file)))
    assert calls == ["extract", "write", "write"]


@pytest.mark.parametrize("invalid", [
    {"source_revision": "a" * 32}, {"file_id": "b" * 32}, {"page_references": {"issuer": [2]}},
])
def test_invalid_model_provenance_is_rejected(client, monkeypatch, invalid):
    file = _upload(client).json()

    async def mismatch(*args):
        return {
            "file_id": file["file_id"], "profile_version": 1, "source_revision": file["source_revision"],
            "suggested_fields": {"issuer": "Unknown"}, "page_references": {"issuer": [1]},
            "uncertain_fields": ["issuer"], **invalid,
        }

    monkeypatch.setattr(supplier.AgentServiceImpl, "extract_document", mismatch)
    body = {"file_id": file["file_id"], "profile_version": 1}
    assert client.post(ROOT + "/extractions", json=body).status_code == 503
    assert store.list("local", "extractions")[0]["status"] == "failed"
    assert client.get(ROOT + "/files").json() == [file]


@pytest.mark.parametrize(("status", "expected"), [
    ("not_certificate", 422), ("unavailable", 503), ("verified", 503),
    ("mismatch", 200), ("reference_match", 200), ("unsupported", 200),
])
def test_certificate_check_is_private_and_never_auto_publishes(client, monkeypatch, status, expected):
    calls = []

    async def inspect(data, mime, pages, supplier_name):
        calls.append((data, mime, pages, supplier_name))
        return dict(status=status, reference="Form C", findings=["Unverified"],
                    fields={"identifier": "private"}, pages=[1], checked_at="2026-12-12T10:00:00Z")

    monkeypatch.setattr("samanvaya.intelligence.certificates.check_certificate", inspect)
    data = _image()
    response = _upload(client, data, purpose="certificate", claimed_supplier="Example")
    assert calls == [(data, "image/png", 1, "Example")]
    assert response.status_code == expected
    if expected != 200:
        assert not store.list("local", "files")
        return
    file = response.json()
    assert file["status"] == "uploaded" and file["scan_status"] == "clean"
    assert file["certificate_check"]["status"] == status
    if status == "mismatch":
        assert client.post(ROOT + "/extractions", json={
            "file_id": file["file_id"], "profile_version": 1, "manual": True,
        }).status_code == 422
        return
    _post(client, *_review(_extract(client, file)))
    _as(client, "buyer")
    assert client.get(ROOT + "/files").json()[0]["certificate_check"] is None


def test_failed_scan_stops_before_processing_and_storage(client, monkeypatch):
    def reject(data):
        raise HTTPException(503, "Blocked")

    monkeypatch.setattr(supplier.malware, "require_clean", reject)
    monkeypatch.setattr(supplier, "validate_file", lambda *args: pytest.fail("Parsed unchecked bytes"))
    assert _upload(client, purpose="certificate").status_code == 503
    assert not store.list("local", "files")
