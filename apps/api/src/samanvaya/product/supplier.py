"""Supplier catalogue, private evidence and reviewed publication."""

import asyncio
import json
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import PureWindowsPath
from typing import Annotated, Literal
from urllib.parse import quote
from uuid import uuid4

from fastapi import APIRouter, Depends, Form, HTTPException, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from google.api_core.exceptions import PreconditionFailed
from pydantic import (
    AfterValidator, BaseModel, ConfigDict, Field, JsonValue, StringConstraints,
    field_validator, model_validator,
)

from ..intelligence.service import AgentServiceImpl
from . import malware, marketplace, trade_policy
from .certification import checked_certifications
from .upload_safety import validate_file
from .access import budget, context, own_supply, require_role
from .delivery import DELIVERY_KEYS, public_attributes
from .evidence_policy import checked_evidence_labels
from .ports import DocumentContent, RequestContext
from .store import store

router = APIRouter(prefix="/api/v1/workspaces/{wid}")

MAX_BYTES = 5 * 1024 * 1024
MEDIA_TYPES = {".pdf": "application/pdf", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}

ORIGIN_FIELDS = ("origin_city", "origin_state", "origin_country")
DELIVERY_ROUTES = {
    "interstate": ("interstate_days",),
    "international": ("export_countries", "international_days"),
}
DELIVERY_DAYS = ("interstate_days", "international_days")


def delivery_value(key: str, value: str) -> str:
    """Use the same supplier-stated values for voice and catalogue writes."""
    # A value accepted here must also survive projection onto a public offer.
    clean = public_attributes({key: value}).get(key)
    if key == "export_countries":
        if clean and clean.casefold() == "all":
            return "all"
        if not clean or any(part.strip().casefold() == "all" for part in clean.split(",")):
            raise ValueError("Name the countries separated by commas, or say all countries.")
    if clean and clean.casefold() != "all":
        return clean
    if key in DELIVERY_ROUTES:
        raise ValueError("Please say yes or no.")
    if key in DELIVERY_DAYS:
        raise ValueError("Use a whole number of days from 0 to 36500.")
    raise ValueError("Give a place name on one line, up to 100 characters.")


def _check_delivery(attributes: dict[str, str]) -> dict[str, str]:
    # Missing delivery information on existing offers means unknown.
    checked = attributes.copy()
    for key in attributes:
        if key in DELIVERY_KEYS:
            try:
                checked[key] = delivery_value(key, checked[key])
            except ValueError as exc:
                raise HTTPException(422, f"Check {key.replace('_', ' ')}. {exc}") from exc
    for route, details in DELIVERY_ROUTES.items():
        for key in details:
            if checked.get(route) == "yes" and key not in checked:
                raise HTTPException(422, f"Include {key.replace('_', ' ')} for {route} delivery.")
            if checked.get(route) != "yes" and key in checked:
                raise HTTPException(422, f"Confirm {route} delivery before adding {key.replace('_', ' ')}.")
    return checked


def _prohibited_offer(offer: dict) -> bool:
    attributes = offer.get("attributes", {})
    return any(trade_policy.prohibited_trade(value) for value in (
        offer["product_name"], offer["supplier_name"], offer["unit"],
        *attributes.keys(), *attributes.values(),
    ))


def _checked_offer(offer: dict) -> dict:
    if _prohibited_offer(offer):
        raise HTTPException(422, trade_policy.REFUSAL)
    return {**offer, "attributes": checked_certifications(_check_delivery(offer["attributes"]))}


def _field_name(key: str) -> str:
    if key.startswith("__") and key.endswith("__"):
        raise ValueError("Reserved field name")
    return key


RecordId = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$")]
RetryKey = Annotated[str, StringConstraints(min_length=1, max_length=160, strip_whitespace=True)]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Key = Annotated[str, StringConstraints(min_length=1, max_length=80), AfterValidator(_field_name)]
Value = Annotated[str, StringConstraints(min_length=1, max_length=1000)]
Scope = Literal["company", "product", "batch"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class OfferInput(Input):
    offer_id: RecordId | None = None
    supplier_id: Label
    supplier_name: Label
    product_name: Label
    quantity: str = Field(pattern=r"^[0-9]+(\.[0-9]+)?$", max_length=32)
    unit: str = Field(min_length=1, max_length=40)
    price_minor: int = Field(ge=0, le=2**53 - 1)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    profile_id: Literal["textiles", "food", "general"]
    attributes: dict[Key, Value] = Field(max_length=64)
    lead_days: int | None = Field(ge=0, le=36500)
    evidence_ids: list[RecordId] = Field(max_length=32)
    observed_at: str | None = Field(default=None, max_length=40)
    expires_at: str | None = Field(default=None, max_length=40)

    @field_validator("observed_at", "expires_at")
    @classmethod
    def timestamp(cls, value: str | None) -> str | None:
        if value is None:
            return None
        try:
            parsed = datetime.fromisoformat(value)
            if parsed.tzinfo is None:
                raise ValueError
            return parsed.astimezone(UTC).isoformat()
        except (ValueError, OverflowError) as exc:
            raise ValueError("Use a timestamp with a time zone") from exc

    @model_validator(mode="after")
    def check_offer(self):
        if self.observed_at and self.expires_at and self.observed_at >= self.expires_at:
            raise ValueError("Expiry must follow observation")
        if len(set(self.evidence_ids)) != len(self.evidence_ids):
            raise ValueError("Duplicate evidence")
        return self


class CreateOffer(OfferInput):
    idempotency_key: RetryKey | None = None


class PublishOffer(Input):
    draft_id: RecordId
    expected_revision: Label | None
    idempotency_key: RetryKey | None = None


class PublishedOffer(OfferInput):
    model_config = ConfigDict(extra="ignore")

    offer_id: RecordId
    source_revision: str
    published_at: str
    profile_version: int = 1
    received_at: str | None = None
    evidence_revisions: dict[str, str] = Field(default_factory=dict)
    invalid_evidence_ids: list[RecordId] = Field(default_factory=list, exclude_if=lambda ids: not ids)
    marketplace: bool = False


class CatalogueOffer(PublishedOffer):
    offer_id: str = Field(pattern=r"^(?:[0-9a-f]{32}|market_[0-9a-f]{64})$")


class Visibility(Input):
    listed: bool
    expected_revision: Label


class CertificateCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["reference_match", "mismatch", "unsupported", "not_certificate", "unavailable"]
    reference: str
    findings: list[str]
    fields: dict[str, str]
    pages: list[int]
    checked_at: str


class FileMetadata(BaseModel):
    scan_status: Literal["clean", "pending"] = "pending"
    certificate_check: CertificateCheck | None = None
    file_id: str
    name: str
    supplier_id: str
    scope: Scope
    reference: str
    status: Literal["uploaded", "published"]
    source_revision: str
    fields: dict[str, str]


class Extract(Input):
    file_id: RecordId
    profile_version: int = Field(ge=1, le=1)
    manual: bool = False


class Suggestions(BaseModel):
    model_config = ConfigDict(strict=True, allow_inf_nan=False)

    file_id: RecordId
    profile_version: int
    source_revision: RecordId
    suggested_fields: dict[Key, JsonValue] = Field(max_length=64)
    page_references: dict[Key, list[Annotated[int, Field(gt=0)]]] = Field(max_length=64)
    uncertain_fields: list[Key] = Field(max_length=64)


class Review(Input):
    fields: dict[Key, Value] = Field(min_length=1, max_length=64)
    expected_revision: Label
    reviewed: bool
    idempotency_key: RetryKey | None = None

    @field_validator("reviewed")
    @classmethod
    def confirmed(cls, value: bool) -> bool:
        if not value:
            raise ValueError("Review is required")
        return value


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _reader(ctx: RequestContext) -> None:
    if "buyer" not in ctx.roles:
        require_role(ctx, "supplier")


def _visible(ctx: RequestContext, record: dict, *, published: bool) -> bool:
    return (published and "buyer" in ctx.roles) or (
        "supplier" in ctx.roles and record["supplier_id"] in ctx.supplier_ids
    )


def _owned(ctx: RequestContext, record: dict | None) -> dict:
    if not record or record["supplier_id"] not in ctx.supplier_ids:
        raise HTTPException(404, "Record not found")
    return record


def _digest(value) -> str:
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _operation(ctx: RequestContext, action: str, key: str | None) -> str | None:
    # The transaction itself is workspace-scoped. Never trust a client key as a record ID.
    return _digest([ctx.uid, "supplier", action, key]) if key else None


def _prior(tx, key: str | None, fingerprint: str) -> dict | None:
    if not key:
        return None
    prior = tx.get("idempotency", key)
    if prior and prior["fingerprint"] != fingerprint:
        raise HTTPException(409, "That retry belongs to a different request. Refresh and review again.")
    return prior


def _remember(tx, key: str | None, fingerprint: str, **record) -> None:
    if key:
        tx.put("idempotency", key, {"fingerprint": fingerprint, **record})


def _evidence_snapshot(read, offer: dict) -> dict:
    versions = {}
    invalid = []
    now = datetime.fromisoformat(_now())
    for file_id in offer["evidence_ids"]:
        file = read("files", file_id)
        if not file or file["supplier_id"] != offer["supplier_id"] or file["status"] != "published":
            raise HTTPException(404, "Published evidence not found")
        versions[file_id] = file["source_revision"]
        if checked_evidence_labels(file, offer, now) is None:
            invalid.append(file_id)
    return {"evidence_revisions": versions, **({"invalid_evidence_ids": invalid} if invalid else {})}


@router.get("/catalogue", response_model=list[CatalogueOffer], response_model_exclude_unset=True)
def catalogue(ctx: RequestContext = Depends(context), sourcing: bool = False):
    _reader(ctx)
    if sourcing:
        require_role(ctx, "buyer")
    rows = [
        offer if not sourcing and "supplier" in ctx.roles and offer["supplier_id"] in ctx.supplier_ids
        else {**offer, "attributes": marketplace.buyer_attributes(offer.get("attributes", {}), public=False)}
        for offer in store.list(ctx.workspace_id, "offers")
        if offer.get("published_at") and offer.get("source_revision")
        and offer.get("status", "published") == "published"
        and _visible(ctx, offer, published=True)
        and (not sourcing or not own_supply(ctx, offer))
        and not _prohibited_offer(offer)
    ]
    if sourcing:
        for row in rows:
            row.pop("marketplace", None)
        rows.extend(row for row in marketplace.discover(ctx) if not _prohibited_offer(row))
    return rows


@router.put("/catalogue/{offer_id}/marketplace", response_model=PublishedOffer)
def set_visibility(offer_id: RecordId, body: Visibility, ctx: RequestContext = Depends(context)):
    require_role(ctx, "supplier")
    budget(ctx, "write")
    revision = uuid4().hex

    def update(tx):
        row = _owned(ctx, tx.get("offers", offer_id))
        if (row.get("offer_id") != offer_id or not row.get("published_at")
                or row.get("status", "published") != "published"):
            raise HTTPException(404, "Published product not found.")
        if row["source_revision"] != body.expected_revision:
            raise HTTPException(409, "This product changed. Refresh the catalogue and review it again.")
        if body.listed:
            # Recheck old records before exposing them. Always allow withdrawal.
            row = _checked_offer(row)
        if bool(row.get("marketplace")) == body.listed:
            return row
        changed = {**row, "source_revision": revision, "marketplace": body.listed,
                   "listed_by": ctx.uid, "visibility_changed_at": _now()}
        if body.listed:
            changed["listed_affiliates"] = marketplace.existing_affiliates(tx, row["supplier_id"])
        marketplace.sync(tx, changed)
        tx.put(f"offers/{offer_id}/revisions", revision, changed)
        tx.put("offers", offer_id, changed)
        return changed

    return store.atomic(ctx.workspace_id, update)


@router.post("/catalogue")
def create_offer(body: CreateOffer, ctx: RequestContext = Depends(context)):
    require_role(ctx, "supplier")
    if body.supplier_id not in ctx.supplier_ids:
        raise HTTPException(403, "Supplier access required")
    budget(ctx, "write")
    key = _operation(ctx, "draft", body.idempotency_key)
    payload = _checked_offer(body.model_dump(exclude={"idempotency_key"}))
    fingerprint = _digest(payload)
    offer = {**payload, "offer_id": body.offer_id or uuid4().hex}
    draft_id = uuid4().hex

    def save(tx):
        prior = _prior(tx, key, fingerprint)
        if prior:
            draft = _owned(ctx, tx.get("offer_drafts", prior["draft_id"]))
            return {**_checked_offer(draft["offer"]), "draft_id": prior["draft_id"],
                    "evidence_revisions": draft["evidence_revisions"],
                    "invalid_evidence_ids": draft.get("invalid_evidence_ids", [])}
        base = None
        if body.offer_id:
            current = _owned(ctx, tx.get("offers", body.offer_id))
            if current["supplier_id"] != body.supplier_id:
                raise HTTPException(404, "Offer not found")
            base = current["source_revision"]
        evidence = _evidence_snapshot(tx.get, offer)
        tx.put("offer_drafts", draft_id, {
            "supplier_id": body.supplier_id, "offer": offer, "base_revision": base,
            **evidence, "received_at": _now(), "created_by": ctx.uid,
        })
        _remember(tx, key, fingerprint, draft_id=draft_id)
        return {**offer, "draft_id": draft_id, "evidence_revisions": evidence["evidence_revisions"],
                "invalid_evidence_ids": evidence.get("invalid_evidence_ids", [])}

    return store.atomic(ctx.workspace_id, save)


@router.post("/catalogue/{offer_id}/publish", response_model=PublishedOffer, response_model_exclude_unset=True)
def publish_offer(offer_id: RecordId, body: PublishOffer, ctx: RequestContext = Depends(context)):
    require_role(ctx, "supplier")
    budget(ctx, "write")
    revision, published_at = uuid4().hex, _now()
    key = _operation(ctx, "publish", body.idempotency_key)
    fingerprint = _digest([offer_id, body.draft_id, body.expected_revision])

    def publish(tx):
        draft = _owned(ctx, tx.get("offer_drafts", body.draft_id))
        offer = draft["offer"]
        if offer["offer_id"] != offer_id:
            raise HTTPException(404, "Offer draft not found")
        offer = _checked_offer(offer)
        current = tx.get("offers", offer_id)
        if current and current["supplier_id"] != offer["supplier_id"]:
            raise HTTPException(404, "Offer not found")
        current_revision = current["source_revision"] if current else None
        prior = _prior(tx, key, fingerprint)
        if prior and current_revision == prior["revision"]:
            return _checked_offer(current)
        if prior or draft["base_revision"] != body.expected_revision or current_revision != body.expected_revision:
            raise HTTPException(409, "Offer changed. Refresh and review again.")
        evidence = _evidence_snapshot(tx.get, offer)
        if (evidence["evidence_revisions"] != draft["evidence_revisions"]
                or evidence.get("invalid_evidence_ids") != draft.get("invalid_evidence_ids")):
            raise HTTPException(409, "Evidence changed. Refresh and review again.")
        result = {
            **offer, "source_revision": revision, "published_at": published_at,
            "profile_version": 1, "received_at": draft["received_at"], **evidence,
        }
        if current and current.get("marketplace"):
            result.update(marketplace=True, listed_by=current["listed_by"],
                          listed_affiliates=current.get("listed_affiliates", []),
                          visibility_changed_at=current["visibility_changed_at"])
        tx.put(f"offers/{offer_id}/revisions", revision, {
            **result, "published_by": ctx.uid, "draft_id": body.draft_id,
        })
        # Internal provenance is excluded by PublishedOffer and the buyer projection.
        record = {**result, "published_by": ctx.uid, "drafted_by": draft["created_by"]}
        if record.get("marketplace"):
            marketplace.sync(tx, record)
        tx.put("offers", offer_id, record)
        _remember(tx, key, fingerprint, revision=revision)
        return result

    return store.atomic(ctx.workspace_id, publish)


def _inspect_file(file: UploadFile) -> tuple[str, str, bytes, int]:
    name = PureWindowsPath(file.filename or "").name.strip()
    media_type = MEDIA_TYPES.get(PureWindowsPath(name).suffix.lower())
    if (
        not media_type or file.content_type != media_type or len(name) > 200
        or any(ord(ch) < 32 for ch in name)
    ):
        raise HTTPException(422, "Choose a PDF, JPG or PNG with the matching file type.")
    data = file.file.read(MAX_BYTES + 1)
    if not data or len(data) > MAX_BYTES:
        raise HTTPException(422, "Choose a nonempty file up to 5 MB.")
    malware.require_clean(data)
    pages = validate_file(name, media_type, data)
    return name, media_type, data, pages


@router.post("/files", response_model=FileMetadata)
def upload(
    file: UploadFile, supplier_id: Annotated[Label, Form()], scope: Annotated[Scope, Form()],
    reference: Annotated[Label, Form()], ctx: RequestContext = Depends(context),
    idempotency_key: Annotated[RetryKey | None, Form()] = None,
    purpose: Annotated[Literal["evidence", "certificate"], Form()] = "evidence",
    claimed_supplier: Annotated[str, Form(max_length=200)] = "",
):
    require_role(ctx, "supplier")
    if supplier_id not in ctx.supplier_ids:
        raise HTTPException(403, "Supplier access required")
    budget(ctx, "write")
    name, media_type, data, pages = _inspect_file(file)
    file_id, revision = uuid4().hex, uuid4().hex
    checksum = sha256(data).hexdigest()
    key = _operation(ctx, "upload", idempotency_key)
    fingerprint = _digest([supplier_id, scope, reference, name, media_type, checksum])

    if purpose == "certificate":
        fingerprint = _digest([fingerprint, purpose, claimed_supplier])

    # Bind the key to the bytes before leaving the transaction for private Storage.
    # A crashed worker can resume at the same object without creating another file.
    def reserve(tx):
        prior = _prior(tx, key, fingerprint)
        if prior:
            return prior["file_id"]
        _remember(tx, key, fingerprint, file_id=file_id)
        return file_id

    if key:
        file_id = store.atomic(ctx.workspace_id, reserve)
        existing = store.get(ctx.workspace_id, "files", file_id)
        if existing:
            return _owned(ctx, existing)
    check = None
    if purpose == "certificate":
        from ..intelligence.certificates import check_certificate
        budget(ctx, "extract")
        try:
            report = asyncio.run(check_certificate(data, media_type, pages, claimed_supplier.strip()))
            check = CertificateCheck.model_validate(report)
            if any(page < 1 or page > pages for page in check.pages):
                raise ValueError("Unknown page")
        except Exception:
            raise HTTPException(503, "The certificate check could not finish. Please retry.") from None
        if check.status == "not_certificate":
            raise HTTPException(422, "This does not look like a readable certificate. Upload the complete original.")
        if check.status == "unavailable":
            raise HTTPException(503, "The certificate check could not finish. Please retry.")
    record = {
        "purpose": purpose, "scan_status": "clean", "scanned_at": _now(),
        "certificate_check": check.model_dump() if check else None,
        "file_id": file_id, "name": name, "supplier_id": supplier_id, "scope": scope,
        "reference": reference, "status": "uploaded", "source_revision": revision, "fields": {},
        "media_type": media_type, "pages": pages, "sha256": checksum, "received_at": _now(),
    }
    try:
        store.upload(ctx.workspace_id, file_id, data, media_type)
    except PreconditionFailed:
        # Create-only upload already completed, possibly before a lost response.
        if not key:
            raise
        _read_bytes(ctx.workspace_id, record)

    def save(tx):
        existing = tx.get("files", file_id)
        if existing:
            return _owned(ctx, existing)
        tx.put(f"files/{file_id}/revisions", revision, {**record, "uploaded_by": ctx.uid})
        tx.put("files", file_id, record)
        return record

    return store.atomic(ctx.workspace_id, save)


@router.get("/files", response_model=list[FileMetadata])
def files(ctx: RequestContext = Depends(context)):
    _reader(ctx)
    return [
        file if "supplier" in ctx.roles and file["supplier_id"] in ctx.supplier_ids
        else {**file, "certificate_check": None}
        for file in store.list(ctx.workspace_id, "files")
        if _visible(ctx, file, published=file["status"] == "published")
    ]


def _read_bytes(wid: str, file: dict) -> bytes:
    data = store.download(wid, file["file_id"])
    if sha256(data).hexdigest() != file["sha256"]:
        raise HTTPException(503, "Document unavailable")
    # Legacy evidence was not scanned on upload. Never hand its bytes to a
    # user or document agent until the private scan and format check succeed.
    if file.get("scan_status") != "clean":
        malware.require_clean(data)
        validate_file(file["name"], file["media_type"], data)
    return data


@router.get("/files/{file_id}")
def download(file_id: RecordId, ctx: RequestContext = Depends(context)):
    _reader(ctx)
    file = store.get(ctx.workspace_id, "files", file_id)
    if not file or not _visible(ctx, file, published=file["status"] == "published"):
        raise HTTPException(404, "File not found")
    return Response(
        _read_bytes(ctx.workspace_id, file), media_type=file["media_type"],
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(file['name'], safe='')}",
            "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
        },
    )


class _DocumentGateway:
    """Only the document selected by the authenticated supplier is available."""

    def __init__(self, ctx: RequestContext, file: dict):
        self.ctx = ctx
        self.file = file

    async def read_document(self, context: RequestContext, file_id: str) -> DocumentContent:
        if context != self.ctx or file_id != self.file["file_id"]:
            raise HTTPException(404, "File not found")
        data = await run_in_threadpool(_read_bytes, self.ctx.workspace_id, self.file)
        return DocumentContent(file_id, self.file["media_type"], data, self.file["source_revision"])


@router.post("/extractions")
async def extract(body: Extract, ctx: RequestContext = Depends(context)):
    require_role(ctx, "supplier")
    wid = ctx.workspace_id
    file = _owned(ctx, await run_in_threadpool(store.get, wid, "files", body.file_id))
    if file.get("scan_status") != "clean":
        await run_in_threadpool(_read_bytes, wid, file)
    if (file.get("certificate_check") or {}).get("status") in ("mismatch", "not_certificate", "unavailable"):
        raise HTTPException(422, "This certificate needs a corrected original before it can be used.")
    await run_in_threadpool(budget, ctx, "write" if body.manual else "extract")
    extraction_id = uuid4().hex
    source = {
        "file_id": body.file_id, "source_revision": file["source_revision"], "profile_version": body.profile_version,
    }
    record = {
        **source, "extraction_id": extraction_id, "supplier_id": file["supplier_id"],
        "manual": body.manual, "created_by": ctx.uid, "created_at": _now(),
    }
    if body.manual:
        draft = {**source, "suggested_fields": {}, "page_references": {}, "uncertain_fields": []}
    else:
        try:
            async with asyncio.timeout(60):
                result = await AgentServiceImpl().extract_document(
                    ctx, body.file_id, body.profile_version, _DocumentGateway(ctx, file)
                )
                suggestions = Suggestions.model_validate(result)
                draft = suggestions.model_dump()
                if any(draft[key] != value for key, value in source.items()):
                    raise ValueError("Mismatched document source")
                if any(page > file["pages"] for pages in suggestions.page_references.values() for page in pages):
                    raise ValueError("Invalid page reference")
                if len(suggestions.model_dump_json().encode()) > 128 * 1024:
                    raise ValueError("Extraction too large")
        except (Exception, asyncio.CancelledError) as exc:
            status = "aborted" if isinstance(exc, asyncio.CancelledError) else "failed"
            await run_in_threadpool(store.put, wid, "extractions", extraction_id, {**record, "status": status})
            if isinstance(exc, (HTTPException, asyncio.CancelledError)):
                raise
            raise HTTPException(503, "Extraction unavailable. Retry or enter fields manually.") from exc
    await run_in_threadpool(store.put, wid, "extractions", extraction_id, {**record, **draft, "status": "draft"})
    return {**draft, "extraction_id": extraction_id}


@router.post("/extractions/{extraction_id}/publish", response_model=FileMetadata)
def publish_extraction(extraction_id: RecordId, body: Review, ctx: RequestContext = Depends(context)):
    require_role(ctx, "supplier")
    budget(ctx, "write")
    revision, published_at = uuid4().hex, _now()
    key = _operation(ctx, "review", body.idempotency_key)
    fingerprint = _digest([extraction_id, body.expected_revision, body.fields])

    def publish(tx):
        draft = _owned(ctx, tx.get("extractions", extraction_id))
        file_id = draft["file_id"]
        file = tx.get("files", file_id)
        if not file or file["supplier_id"] != draft["supplier_id"]:
            raise HTTPException(404, "File not found")
        if (file.get("certificate_check") or {}).get("status") in ("mismatch", "not_certificate", "unavailable"):
            raise HTTPException(422, "The certificate cannot be published. Upload a corrected original.")
        prior = _prior(tx, key, fingerprint)
        if prior and file["source_revision"] == prior["revision"]:
            return file
        if (
            prior or draft["status"] != "draft" or draft["source_revision"] != body.expected_revision
            or file["source_revision"] != body.expected_revision
        ):
            raise HTTPException(409, "Evidence changed. Refresh and review again.")
        result = {
            **file, "fields": body.fields, "status": "published", "source_revision": revision,
            "published_at": published_at, "profile_version": draft["profile_version"],
        }
        tx.put(f"files/{file_id}/revisions", revision, {
            **result, "reviewed_by": ctx.uid, "extraction_id": extraction_id,
        })
        tx.put("files", file_id, result)
        _remember(tx, key, fingerprint, revision=revision)
        return result

    return store.atomic(ctx.workspace_id, publish)
