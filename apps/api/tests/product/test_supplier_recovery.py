"""Supplier write retries, immutable review pins and coverage warnings."""

from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from threading import Barrier

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from google.api_core.exceptions import PreconditionFailed
from PIL import Image

from samanvaya.product import supplier
from samanvaya.product.ports import RequestContext
from samanvaya.product.store import store

ROOT = "/api/v1/workspaces/local"
PRODUCT = {
    "supplier_id": "demo", "supplier_name": "Orchid", "product_name": "Carton",
    "profile_id": "general", "quantity": "1", "price_minor": 500, "currency": "INR",
    "unit": "box", "attributes": {}, "lead_days": 1, "evidence_ids": [],
}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(supplier.malware, "require_clean", lambda data: None)
    monkeypatch.setenv("SAMANVAYA_LOCAL", "1")
    monkeypatch.delenv("K_SERVICE", raising=False)
    monkeypatch.setattr(supplier, "_now", lambda: "2030-05-03T10:00:00+00:00")
    app = FastAPI()
    app.include_router(supplier.router)
    store.reset()
    with TestClient(app, headers={"Authorization": "Bearer local"}) as http:
        yield http
    store.reset()


def post(client, path, payload, expected=200):
    response = client.post(ROOT + path, json=payload)
    assert response.status_code == expected, response.text
    return response.json()


def upload(client, color="white", expected=200, **params):
    data = BytesIO()
    Image.new("RGB", (5, 5), color).save(data, "PNG")
    response = client.post(ROOT + "/files", files={"file": ("a.png", data.getvalue(), "image/png")},
                           data={"supplier_id": "demo", "scope": "product", "reference": "Carton",
                                 "idempotency_key": "upload-1", **params})
    assert response.status_code == expected, response.text
    return response.json()


def review(client, file, **fields):
    extraction = post(client, "/extractions", {
        "file_id": file["file_id"], "profile_version": 1, "manual": True,
    })
    path = f"/extractions/{extraction['extraction_id']}/publish"
    body = {"fields": fields, "reviewed": True, "expected_revision": file["source_revision"],
            "idempotency_key": extraction["extraction_id"]}
    published = post(client, path, body)
    assert post(client, path, body) == published
    post(client, path, {**body, "fields": {"type": "Different"}}, 409)
    return published


def publication(draft, key, expected=None):
    return f"/catalogue/{draft['offer_id']}/publish", {
        "draft_id": draft["draft_id"], "expected_revision": expected, "idempotency_key": key,
    }


def test_concurrent_retries_reuse_one_offer_and_immutable_revision(client):
    payload = {**PRODUCT, "idempotency_key": "row-draft"}
    with ThreadPoolExecutor(max_workers=3) as workers:
        drafts = list(workers.map(lambda _: post(client, "/catalogue", payload), range(3)))
        assert drafts[0] == drafts[1] == drafts[2]
        path, body = publication(drafts[0], "row")
        results = list(workers.map(lambda _: post(client, path, body), range(3)))
    first = results[0]
    assert results == [first] * 3
    assert "idempotency_key" not in first and "idempotency_key" not in drafts[0]
    assert len(store.list("local", "offer_drafts")) == 1
    assert len(store.list("local", f"offers/{first['offer_id']}/revisions")) == 1
    post(client, "/catalogue", {**payload, "quantity": "2"}, 409)
    post(client, path, {**body, "expected_revision": "wrong"}, 409)
    # Reopening and editing an unresolved row cannot create a second offer.
    other = post(client, "/catalogue", PRODUCT)
    post(client, *publication(other, "row"), expected=409)
    assert client.get(ROOT + "/catalogue").json() == [first]
    changed = post(client, "/catalogue", {**PRODUCT, "offer_id": first["offer_id"], "quantity": "7"})
    updated = post(client, *publication(changed, "edit", first["source_revision"]))
    post(client, path, body, 409)
    assert client.get(ROOT + "/catalogue").json() == [updated]


def test_upload_retry_is_bound_to_bytes_metadata_user_and_workspace(client):
    original = upload(client)
    assert upload(client) == original
    upload(client, color="red", expected=409)
    upload(client, reference="New", expected=409)
    upload(client, scope="batch", expected=409)
    assert len(store.files) == 1
    reviewed = review(client, original, type="Certificate")
    assert upload(client) == reviewed
    assert len(store.list("local", f"files/{original['file_id']}/revisions")) == 2
    ids = {original["file_id"]}
    for uid, wid in [("another", "local"), ("local", "other")]:
        ctx = RequestContext(uid, wid, frozenset({"supplier"}), frozenset({"demo"}))
        client.app.dependency_overrides[supplier.context] = lambda: ctx
        ids.add(upload(client)["file_id"])
    assert len(ids) == 3


def test_concurrent_uploads_cannot_replace_metadata(client, monkeypatch):
    barrier = Barrier(2)
    write = store.upload

    def concurrent(*args):
        barrier.wait(timeout=5)
        write(*args)

    monkeypatch.setattr(store, "upload", concurrent)
    with ThreadPoolExecutor(max_workers=2) as workers:
        a, b = workers.map(upload, [client, client])
    assert a == b
    assert len(store.files) == 1
    assert len(store.list("local", f"files/{a['file_id']}/revisions")) == 1


def test_interruption_after_object_creation_can_resume_without_replacing_bytes(client, monkeypatch):
    write = store.upload

    def interrupted(*args):
        write(*args)
        raise HTTPException(503, "Lost storage reply")

    def already_created(*args):
        raise PreconditionFailed("Object exists")

    monkeypatch.setattr(store, "upload", interrupted)
    upload(client, expected=503)
    assert len(store.files) == 1 and not store.list("local", "files")
    monkeypatch.setattr(store, "upload", already_created)
    upload(client, color="red", expected=409)
    path, data = next(iter(store.files.items()))
    store.files[path] = b"wrong bytes"
    upload(client, expected=503)
    assert not store.list("local", "files")
    store.files[path] = data
    result = upload(client)
    assert path.endswith(result["file_id"])
    assert client.get(ROOT + "/files").json() == [result]


def test_evidence_clock_rename_and_exact_draft_pins(client):
    proof = review(client, upload(client), type="Certificate", issued_on="2030-05-02")
    file_id = proof["file_id"]
    payload = {**PRODUCT, "evidence_ids": [file_id], "idempotency_key": "carton"}
    draft = post(client, "/catalogue", payload)
    assert draft["evidence_revisions"] == {file_id: proof["source_revision"]}
    assert not draft["invalid_evidence_ids"]
    corrected = review(client, proof, type="Certificate", certificate_id="QC-17")
    assert post(client, "/catalogue", payload) == draft
    post(client, *publication(draft, "carton"), expected=409)
    latest = post(client, "/catalogue", {**payload, "idempotency_key": "new-draft"})
    offer = post(client, *publication(latest, "carton"))
    assert offer["evidence_revisions"] == {file_id: corrected["source_revision"]}
    assert not offer.get("invalid_evidence_ids")
    renamed = post(client, "/catalogue", {
        **PRODUCT, "offer_id": offer["offer_id"], "product_name": "Envelope", "evidence_ids": [file_id],
    })
    assert renamed["invalid_evidence_ids"] == [file_id]
    result = post(client, *publication(renamed, "rename", offer["source_revision"]))
    assert result["invalid_evidence_ids"] == [file_id]
    assert client.get(ROOT + "/catalogue").json() == [result]
