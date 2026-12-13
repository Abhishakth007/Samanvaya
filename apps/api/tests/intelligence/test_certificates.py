"""Offline certificate checks with synthetic model transcriptions."""

import asyncio
from datetime import datetime
from unittest.mock import AsyncMock

import pytest

from samanvaya.intelligence.certificates import VertexGemini, check_certificate
from samanvaya.product.ports import DocumentContent


@pytest.fixture
def reader(monkeypatch):
    model = AsyncMock()
    monkeypatch.setattr(VertexGemini, "configured", lambda: model)
    return model.generate


@pytest.fixture
def form_c():
    return dict(
        kind="fssai_form_c", page=2, uncertain=False, form="Form 'C'",
        title="License under FSS Act, 2006", issuer="Food Safety & Standards Authority of India",
        certificate_id="10023000000009", supplier_name="Example & Co.", trade_name="",
        labels=["License No.", "1. Name and Registered Office address of licensee",
                "2. Address of authorized premises", "3. Kind of Business",
                "4. For dairy business", "5. Category of License", "Place", "Date"],
        premises_filled=True, business="Distributor", category="Central License",
        issued_on="01-04-2026", valid_from="", expires_on="Perpetual",
    )


@pytest.fixture
def gst(form_c):
    return dict(
        form_c, kind="gst_reg_06", page=1, form="FORM GST REG-06",
        title="Registration Certificate", issuer="Government of India",
        certificate_id="27ABCDE1234F1Z0", trade_name="Demo Brand",
        labels=["Registration Number", "Legal Name", "Trade Name, if any",
                "Constitution of Business", "Address of Principal Place of Business",
                "Date of Liability", "Period of Validity", "Type of Registration",
                "Particulars of Approving Authority", "Signature", "Date of issue of Certificate"],
        business="Partnership", category="Regular", issued_on="20/02/2021", expires_on="NA",
    )


def check(reader, reading, supplier=""):
    reader.return_value = reading
    report = asyncio.run(check_certificate(b"fixture", "application/pdf", 2, supplier))
    assert set(report) == {"status", "reference", "fields", "findings", "pages", "checked_at"}
    assert datetime.fromisoformat(report["checked_at"]).tzinfo
    assert "Unverified" in report["findings"][0]
    assert "review" in report["findings"][0]
    return report


def test_form_c_private_transcription_and_bounded_report(reader, form_c):
    report = check(reader, form_c, "EXAMPLE and CO")
    assert report["status"] == "reference_match"
    assert report["pages"] == [2]
    assert "https://www.fssai.gov.in/" in report["reference"]
    assert "04.12.2026" in report["reference"]
    assert report["fields"] == {
        "document_type": "FSSAI Form C", "issuer": "FSSAI", "issued_on": "2026-04-01",
    }
    instruction, upload, schema = reader.await_args.args
    assert "untrusted" in instruction and isinstance(upload, DocumentContent)
    assert upload.content == b"fixture" and upload.media_type == "application/pdf"
    assert "EXAMPLE" not in str(reader.await_args)
    assert schema["additionalProperties"] is False and "status" not in schema["properties"]
    for key in ("certificate_id", "supplier_name", "business"):
        assert form_c[key] not in str(report)


@pytest.mark.parametrize("change", [
    {"certificate_id": "20023000000009"}, {"certificate_id": "1234567890123"},
    {"form": "Form B"}, {"title": "FSS Act application"}, {"issuer": "Fake FSSAI"},
    {"issued_on": "31/02/2024"}, {"issued_on": "2999-01-01"},
    {"issued_on": "2021-01-01", "expires_on": "2022-01-01"},
    {"issued_on": "2022-01-01", "expires_on": "2020-01-01"},
    {"category": "Registration"}, {"uncertain": True}, {"premises_filled": False},
    {"business": ""}, {"labels": []}, {"supplier_name": "Example and Co East"},
])
def test_form_c_mismatches(reader, form_c, change):
    report = check(reader, form_c | change, "Example and Co")
    assert report["status"] == "mismatch"
    assert len(report["findings"]) >= 2


def test_gst_regular_trade_name_and_order(reader, gst):
    report = check(reader, gst, "demo brand")
    assert report["status"] == "reference_match"
    assert "https://cbic-gst.gov.in/" in report["reference"]
    assert "24.09.2021" in report["reference"]
    assert report["pages"] == [1]
    assert gst["certificate_id"] not in str(report)
    gst["labels"][3:5] = reversed(gst["labels"][3:5])
    assert check(reader, gst)["status"] == "mismatch"


@pytest.mark.parametrize("change", [
    {"issuer": "Example Inc."}, {"form": "Form GST REG-01"}, {"category": "Casual"},
    {"category": "Non-resident taxable person"}, {"certificate_id": "123456789012345"},
    {"valid_from": "2999-01-01"}, {"expires_on": "2024-02-31"},
])
def test_gst_mismatches(reader, gst, change):
    assert check(reader, gst | change)["status"] == "mismatch"


def test_other_credential_vs_unrelated_or_blank_document(reader, form_c):
    other = dict(form_c, kind="other_certificate", form="", title="Quality certificate",
                 issuer="Example Board", labels=[], certificate_id="ABC-12")
    report = check(reader, other)
    assert report["status"] == "unsupported"
    assert not report["reference"] and not report["fields"]
    for change in ({"kind": "not_certificate", "page": 0}, {"supplier_name": ""},
                   {"issuer": "", "certificate_id": ""}):
        report = check(reader, other | change)
        assert report["status"] == "not_certificate"
        assert not report["pages"] and not report["fields"]


def test_other_cannot_bypass_recognized_form_checks(reader, form_c, gst):
    for reading in (form_c, gst):
        report = check(reader, dict(reading, kind="other_certificate", certificate_id="junk"))
        assert report["status"] == "mismatch"
        assert report["reference"]


def test_supplier_comparison_preserves_vowel_marks(reader, form_c):
    reading = dict(form_c, supplier_name="किरण")
    assert check(reader, reading, "करण")["status"] == "mismatch"
    assert check(reader, reading, "किरण")["status"] == "reference_match"


@pytest.mark.parametrize("change", [
    {"status": "reference_match"}, {"page": True}, {"page": 3}, {"uncertain": "false"},
    {"labels": ["x"] * 25}, {"issuer": "x" * 201}, {"kind": "approved"},
])
def test_malformed_output_never_becomes_evidence(reader, form_c, change):
    report = check(reader, form_c | change)
    assert report["status"] == "unavailable"
    assert not report["fields"] and not report["pages"]


def test_no_model_or_error_fails_closed_without_details(reader, monkeypatch):
    reader.side_effect = TimeoutError("sensitive details")
    report = check(reader, None)
    assert report["status"] == "unavailable" and "sensitive" not in str(report)
    monkeypatch.setattr(VertexGemini, "configured", lambda: None)
    assert check(reader, None)["status"] == "unavailable"


def test_basic_input_bounds_before_vertex(reader):
    for data, mime, pages in ((b"", "image/jpeg", 1), (b"x", "text/plain", 1),
                              (b"x", "image/png", 2), (b"x", "application/pdf", 6)):
        assert asyncio.run(check_certificate(data, mime, pages))["status"] == "not_certificate"
    reader.assert_not_awaited()
