"""Supplier-stated certification details. Only reviewed evidence can be linked."""

import re
import unicodedata

from fastapi import HTTPException

CERTIFICATION_DETAILS = ("certifications", "upload_ready")
CERTIFICATION_KEYS = frozenset({"certified", *CERTIFICATION_DETAILS})
_CLAIM_KEYS = {key.replace("_", "") for key in CERTIFICATION_KEYS}


def certification_value(key: str, value: str) -> str:
    """Normalize a single answer for both incremental voice drafts and offers."""
    if not isinstance(value, str):
        raise ValueError("Use text for certification details.")
    value = value.strip()
    if key in {"certified", "upload_ready"}:
        if value.casefold() not in {"yes", "no"}:
            raise ValueError("Please say yes or no.")
        return value.casefold()

    names = [part.strip() for part in value.split(",")]
    if not value.isprintable() or any(
        not any(c.isalnum() for c in name)
        or name.casefold() in {"yes", "no", "none", "unknown", "verified", "unverified"}
        for name in names
    ):
        raise ValueError("Give the certification names on one line, separated by commas.")
    result = ", ".join(names)
    if len(result) > 1000:
        raise ValueError("Use up to 1000 characters for certification names.")
    return result


def _check_attribute_key(key: str) -> None:
    # Match casing and punctuation variants such as certificateVerified and Scan status.
    compact = re.sub(r"[\W_]", "", unicodedata.normalize("NFKC", key).casefold())
    if compact in _CLAIM_KEYS and key not in CERTIFICATION_KEYS:
        raise HTTPException(422, "Use certified, certifications or upload_ready for certification details.")
    if (
        "verified" in compact or "verification" in compact or "authenticity" in compact
        or compact.endswith(("authentic", "scanstatus", "referencematch", "malwarescan"))
        or re.fullmatch(r"(?:cert|certificate|certification)(?:check.*|status|valid|validated|approved)", compact)
    ):
        raise HTTPException(422, "Suppliers cannot set verification or scan results.")


def checked_certifications(attributes: dict[str, str]) -> dict[str, str]:
    """Validate a complete claim, preserving offers with no certification answers."""
    checked = attributes.copy()
    for key, value in attributes.items():
        _check_attribute_key(key)
        if key in CERTIFICATION_KEYS:
            try:
                checked[key] = certification_value(key, value)
            except ValueError as exc:
                raise HTTPException(422, f"Check {key.replace('_', ' ')}. {exc}") from exc

    if checked.get("certified") == "yes":
        if "certifications" not in checked:
            raise HTTPException(422, "Name the certifications that apply.")
        if "upload_ready" not in checked:
            raise HTTPException(422, "Say whether you are willing to upload the certificates.")
    elif any(key in checked for key in CERTIFICATION_DETAILS):
        raise HTTPException(422, "Confirm certification before adding names or upload preferences.")
    return checked
