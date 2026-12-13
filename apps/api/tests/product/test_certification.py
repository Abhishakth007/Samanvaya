"""Offer attributes can record supplier claims, never trusted evidence results."""

import pytest
from fastapi import HTTPException

from samanvaya.product.certification import checked_certifications


@pytest.mark.parametrize("attributes", [
    {}, {"colour": "blue", "certification": "organic"}, {"certified": "no"},
    {"authentication_method": "fingerprint"},
])
def test_legacy_and_declined_claims_preserve_unrelated_attributes(attributes):
    assert checked_certifications(attributes) == attributes


@pytest.mark.parametrize("willing", ["yes", "no"])
def test_normalize_without_adding_evidence_or_changing_the_source(willing):
    original = {
        "grade": "A", "certified": " YES ", "certifications": "ISO/IEC 27001:2022,  जैविक ",
        "upload_ready": willing.upper(),
    }
    assert checked_certifications(original) == {
        "grade": "A", "certified": "yes", "certifications": "ISO/IEC 27001:2022, जैविक",
        "upload_ready": willing,
    }
    assert original["certified"] == " YES "


@pytest.mark.parametrize("attributes", [
    {"certified": True}, {"certified": "pending"}, {"certified": "yes"},
    {"certified": "yes", "upload_ready": "yes"},
    {"certified": "yes", "certifications": "ISO 9001"},
    {"certified": "yes", "certifications": "ISO 9001", "upload_ready": "later"},
    {"certified": "no", "certifications": "ISO 9001"},
    {"certified": "no", "upload_ready": "yes"},
    {"certifications": "ISO 9001"}, {"upload_ready": "no"},
    {"certified": "no", "Certified": "yes"}, {"certified": "no", "Upload Ready": "yes"},
])
def test_incomplete_or_contradictory_claims_are_rejected(attributes):
    with pytest.raises(HTTPException) as error:
        checked_certifications(attributes)
    assert error.value.status_code == 422


@pytest.mark.parametrize("names", [
    "", " ", "none", "verified", ",ISO", "ISO, ", "ISO,,GOTS", "ISO\nGOTS", "!", "a" * 1001,
    ["ISO 9001"],
])
def test_require_a_flat_list_of_named_certifications(names):
    with pytest.raises(HTTPException) as error:
        checked_certifications({"certified": "yes", "certifications": names, "upload_ready": "no"})
    assert error.value.status_code == 422


@pytest.mark.parametrize("key", [
    "verified", "certification_verified", "certificateVerified", "verification_status",
    "Certificate Status", "authenticity", "scan_status", "certificate_check", "reference_match",
    "certificate_validated", "certificationApproved", "certificate_reference_match",
])
def test_supplier_cannot_supply_verification_or_scan_fields_even_on_legacy_offers(key):
    with pytest.raises(HTTPException) as error:
        checked_certifications({key: "yes"})
    assert error.value.status_code == 422
