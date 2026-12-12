"""Deterministic coverage and validity checks on authorized, published evidence.

Both search and approval must check ownership, linkage and pinned revisions before
calling this module. The authenticity of supplier claims remains unverified.
"""

import re
import unicodedata
from collections.abc import Mapping
from datetime import UTC, date, datetime, time, timedelta


def evidence_label(value: object) -> str:
    """Compare whole labels, allowing e.g. ISO-9001 and ISO 9001, preserving versions."""
    if not isinstance(value, str) or not any(c.isalnum() for c in value):
        return ""
    text = unicodedata.normalize("NFKC", value).casefold()
    text = re.sub(r"(?<=\w)[‐‑-](?=\w)|_", " ", text)
    return " ".join(text.split())


# Keys are compacted separately from values so expiryDate, expiry_date and
# "Expiry date" describe the same claim. Never let a later spelling overwrite it.
_ALIASES = {
    "type": ("documenttype", "evidencetype"),
    "certificatetype": ("certificationtype",),
    "certificateid": ("certificatenumber", "certificateno", "certid", "certno"),
    "title": ("documenttitle", "certificatetitle"),
    "standard": ("standardname",),
    "certificate": ("certificatename",),
    "certification": ("certificationname",),
    "expires": (
        "expireson", "expiresat", "expiresdate", "dateexpires", "expiry", "expirydate", "dateofexpiry",
        "expiration", "expirationdate", "dateofexpiration", "expiryat", "expiryon",
        "expirationon", "expirationat", "validuntil", "validto", "validupto",
        "validtill", "validthrough", "validthru", "validityend", "validityenddate",
        "validityto", "validityuntil", "enddate", "notafter", "expiresby",
    ),
    "issued": (
        "issuedon", "issuedat", "issuedate", "issueddate", "dateissued", "dateofissue",
        "issuancedate", "dateofissuance", "issueon", "issueat",
    ),
    "start": (
        "validfrom", "validsince", "validitystart", "validitystartdate", "validityfrom",
        "effective", "effectivefrom", "effectiveon", "effectiveat", "effectivedate",
        "startdate", "begins", "notbefore",
    ),
    "company": ("coveredcompany", "supplier"),
    "suppliername": ("companyname",),
    "supplierid": ("companyid",),
    "product": ("coveredproduct",),
    "productname": ("coveredproductname",),
    "productid": ("coveredproductid",),
    "offerid": (),
    "productcode": ("coveredproductcode",),
    "sku": ("coveredsku", "productsku"),
    "batch": (
        "batchid", "batchnumber", "batchno", "batchcode", "coveredbatch",
        "lot", "lotid", "lotnumber", "lotno", "lotcode", "coveredlot",
    ),
    "status": ("certificatestatus", "certificationstatus", "documentstatus"),
    "revoked": ("isrevoked",),
    "suspended": ("issuspended",),
    "expired": ("isexpired",),
    "valid": ("isvalid",),
}
_KEYS = {alias: key for key, aliases in _ALIASES.items() for alias in (key, *aliases)}
_LABELS = {"type", "certificatetype", "certificateid", "title", "standard",
           "certificate", "certification"}
_DATES = {"issued", "start", "expires"}
_NEGATIVE_FLAGS = {"revoked", "suspended", "expired"}


def _key(raw: str) -> str:
    compact = re.sub(r"[\W_]", "", unicodedata.normalize("NFKC", raw).casefold())
    for prefix in ("certificate", "document", "certification", "cert"):
        if compact.startswith(prefix):
            key = _KEYS.get(compact[len(prefix):])
            if key in _DATES or key in _NEGATIVE_FLAGS or key == "valid":
                return key
    return _KEYS.get(compact, "")


def _boundary(value: object, key: str) -> datetime:
    """Calendar days are inclusive in UTC. Timestamp expiries are exclusive."""
    if not isinstance(value, str):
        raise ValueError("Invalid date")
    value = value.strip()
    if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        day = date.fromisoformat(value)
        if key == "expires":
            day += timedelta(days=1)
        return datetime.combine(day, time.min, UTC)
    if not re.fullmatch(
        r"\d{4}-\d{2}-\d{2}[Tt ]\d{2}:[0-5]\d(?::[0-5]\d(?:\.\d{1,6})?)?"
        r"(?:Z|[+-]\d{2}:?[0-5]\d)", value, re.ASCII,
    ):
        raise ValueError("Expected ISO date or timestamp with an offset")
    return datetime.fromisoformat(value).astimezone(UTC)


def _coverage(offer: Mapping[str, object]) -> dict[str, set[str]]:
    attrs = offer.get("attributes", {})
    if not isinstance(attrs, Mapping):
        raise ValueError("Invalid attributes")
    coverage: dict[str, set[str]] = {
        key: set() for key in ("sku", "productcode", "productid", "batch")
    }
    for raw, value in attrs.items():
        key = _key(raw)
        if key in coverage:
            identity = evidence_label(value)
            coverage[key].add(identity)
            if not identity or len(coverage[key]) > 1:
                raise ValueError("Ambiguous identifier")
    for field in ("supplier_name", "supplier_id", "product_name", "offer_id"):
        coverage[_key(field)] = {evidence_label(offer.get(field, ""))} - {""}
    coverage["company"] = coverage["suppliername"] | coverage["supplierid"]
    coverage["product"] = (coverage["productname"] | coverage["offerid"] | coverage["sku"]
                           | coverage["productcode"] | coverage["productid"])
    return coverage


def checked_evidence_labels(
    file: Mapping[str, object], offer: Mapping[str, object], now: datetime,
) -> set[str] | None:
    """Return None for an unusable link. An issuer-only record proves no labels."""
    fields = file.get("fields")
    scope = file.get("scope")
    if not isinstance(fields, Mapping) or not fields or now.tzinfo is None:
        return None
    if not isinstance(scope, str) or scope not in {"company", "product", "batch"}:
        return None
    try:
        coverage = _coverage(offer)
        if evidence_label(file.get("reference", "")) not in coverage[scope]:
            return None
        dates = {}
        if file.get("expires_at") is not None:
            dates["expires"] = _boundary(file["expires_at"], "expires")
        if file.get("published_at") is not None and _boundary(file["published_at"], "published") > now:
            return None
        claims = {}
        for raw, value in fields.items():
            if not isinstance(raw, str) or not isinstance(value, str) or not value.strip():
                return None
            key = _key(raw)
            if not key:
                continue
            if key in _DATES:
                stamp = _boundary(value, key)
                if dates.setdefault(key, stamp) != stamp:
                    return None
                continue
            label = evidence_label(value)
            if not label or claims.setdefault(key, label) != label:
                return None
            if key in coverage and label not in coverage[key]:
                return None
            if key == "status" and label not in {
                "active", "valid", "current", "issued", "approved", "certified", "in force",
            }:
                return None
            if key in _NEGATIVE_FLAGS and label not in {"no", "false", "0"}:
                return None
            if key == "valid" and label not in {"yes", "true", "1"}:
                return None
        if "expires" in dates and dates["expires"] <= now:
            return None
        if any(dates[key] > now for key in ("issued", "start") if key in dates):
            return None
        return {value for key, value in claims.items() if key in _LABELS}
    except (ValueError, OverflowError, TypeError):
        return None


def evidence_labels(
    file: Mapping[str, object], offer: Mapping[str, object], now: datetime,
) -> set[str]:
    """Return only qualifying reviewed labels, never a filename or its stem."""
    return checked_evidence_labels(file, offer, now) or set()
