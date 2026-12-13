"""Buyer sourcing, replayable activity and approval of unsent drafts."""

import asyncio
import hashlib
import json
import re
from copy import deepcopy
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal, localcontext
from functools import cache
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator
from starlette.concurrency import run_in_threadpool

from ..intelligence.service import AgentServiceImpl
from . import delivery, marketplace, supplier, trade_policy
from .access import budget, context, own_supply as _own_supply, require_role, personal
from .evidence_policy import (
    VERIFICATION_UNAVAILABLE, VERIFIED_CERTIFICATE, checked_evidence_labels,
    evidence_label, requires_verified_certificate, usable_review,
)
from .matching import matches_product, product_terms, units_match
from .ports import DocumentContent, EventDraft, Offer, RequestContext, Requirement, SourcingProposal
from .store import store

router = APIRouter(prefix="/api/v1/workspaces/{wid}")
EXECUTION_SECONDS = 60
ID = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_-]{1,128}$")]
Key = Annotated[str, StringConstraints(min_length=1, max_length=160)]
Version = Annotated[int, Field(ge=1, le=2**31 - 1)]
_MAX_INT = 2**53 - 1


def _now():
    return datetime.now(UTC)


def _end(value: str) -> datetime:
    if len(value) == 10:
        return datetime.combine(date.fromisoformat(value), time.max, UTC)
    stamp = datetime.fromisoformat(value)
    if stamp.tzinfo is None:
        raise ValueError("Include the deadline time zone.")
    return stamp


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class RequestInput(Input):
    profile_id: Literal["textiles", "food", "general"]
    profile_version: int = Field(ge=1, le=1)
    product_query: str = Field(min_length=1, max_length=500)
    quantity: str = Field(pattern=r"^[0-9]+(\.[0-9]+)?$", max_length=32)
    unit: str = Field(min_length=1, max_length=40)
    budget_minor: int | None = Field(ge=0, le=_MAX_INT)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    deadline: str = Field(max_length=40)
    destination: str = Field(min_length=1, max_length=300)
    required_evidence: list[Key] = Field(max_length=20)

    @field_validator("quantity")
    @classmethod
    def positive(cls, value):
        if Decimal(value) <= 0:
            raise ValueError("Quantity must be positive.")
        return value

    @field_validator("deadline")
    @classmethod
    def future(cls, value):
        if _end(value) <= _now():
            raise ValueError("Choose a future deadline.")
        return value


class UpdateInput(RequestInput):
    expected_version: Version


class RunInput(Input):
    request_id: ID
    requirement_version: Version
    idempotency_key: Key


class ReviewInput(Input):
    run_id: ID
    offer_id: ID


class Confirmation(Input):
    payload_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    approved: bool
    idempotency_key: Key

    @field_validator("approved")
    @classmethod
    def explicit(cls, value):
        if not value:
            raise ValueError("Explicit approval is required.")
        return value


def _hash(data) -> str:
    encoded = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode()).hexdigest()


def _owned(ctx, record):
    if not record or record["uid"] != ctx.uid:
        raise HTTPException(404, "Record not found.")
    return record


def _changed():
    return HTTPException(409, "Requirements or supplier information changed. Run a new search.")


def _prohibited_request(fields):
    evidence = fields.get("required_evidence", [])
    values = [fields.get(key) for key in ("product_query", "product", "unit", "destination")]
    if isinstance(evidence, list):
        values.extend(evidence)
    return any(trade_policy.prohibited_trade(value) for value in values if isinstance(value, str))


def _allowed_request(requirement):
    if _prohibited_request(requirement):
        raise HTTPException(422, trade_policy.REFUSAL)
    return requirement


def _check_request(tx, ctx, requirement):
    _allowed_request(requirement)
    item = tx.get("requests", requirement["request_id"])
    if not item or item["uid"] != ctx.uid or item["requirement"] != requirement:
        raise _changed()
    if _end(requirement["deadline"]) <= _now():
        raise _changed()


@router.post("/requests")
def create_request(body: RequestInput, ctx: RequestContext = Depends(context)):
    require_role(ctx, "buyer")
    fields = _allowed_request(body.model_dump())
    budget(ctx, "write")
    rid = uuid4().hex
    req = dict(fields, request_id=rid, requirement_version=1)
    store.put(ctx.workspace_id, "requests", rid, {"uid": ctx.uid, "requirement": req})
    return req


@router.get("/requests/{request_id}")
def current_request(request_id: ID, ctx: RequestContext = Depends(context)):
    """Recover the buyer's saved version after an interrupted edit."""
    require_role(ctx, "buyer")
    req = _owned(ctx, store.get(ctx.workspace_id, "requests", request_id))["requirement"]
    return _allowed_request(req)


@router.patch("/requests/{request_id}")
def update_request(request_id: ID, body: UpdateInput, ctx: RequestContext = Depends(context)):
    require_role(ctx, "buyer")
    fields = _allowed_request(body.model_dump(exclude={"expected_version"}))
    budget(ctx, "write")

    def update(tx):
        old = _owned(ctx, tx.get("requests", request_id))
        if old["requirement"]["requirement_version"] != body.expected_version:
            raise _changed()
        req = dict(fields, request_id=request_id, requirement_version=body.expected_version + 1)
        tx.put("requests", request_id, {"uid": ctx.uid, "requirement": req})
        return req

    return store.atomic(ctx.workspace_id, update)


def _append(tx, ctx, run, event):
    """Commit the sequence counter and its event together, including terminal state."""
    rid = run["run_id"]
    seq = run["seq"] + 1
    record = {
        "v": 1, "event_id": uuid4().hex, "seq": seq, "run_id": rid,
        "workspace_id": ctx.workspace_id, "occurred_at": _now().isoformat(),
        "requirement_version": run["requirement"]["requirement_version"],
        "task_id": event.get("task_id", "manager"),
        "parent_task_id": event.get("parent_task_id"),
        "type": event["type"], "agent": event.get("agent", "manager"),
        "source_versions": event.get("source_versions", {}), "payload": event["payload"],
    }
    tx.put(f"runs/{rid}/events", str(seq), record)
    tx.put("runs", rid, {**run, "seq": seq})


@router.post("/runs")
def create_run(body: RunInput, ctx: RequestContext = Depends(context)):
    require_role(ctx, "buyer")
    budget(ctx, "write")
    key = _hash([ctx.uid, "run", body.idempotency_key])
    rid = uuid4().hex

    def create(tx):
        prior = tx.get("idempotency", key)
        if prior:
            run = _owned(ctx, tx.get("runs", prior["run_id"]))
            req = _allowed_request(run["requirement"])
            if (req["request_id"], req["requirement_version"]) != (
                body.request_id, body.requirement_version
            ):
                raise HTTPException(409, "Idempotency key already used.")
            return {"run_id": run["run_id"], "status": run["status"]}

        req = _owned(ctx, tx.get("requests", body.request_id))["requirement"]
        _allowed_request(req)
        if req["requirement_version"] != body.requirement_version or _end(req["deadline"]) <= _now():
            raise _changed()
        run = {"run_id": rid, "status": "planned", "seq": 0, "uid": ctx.uid, "requirement": req}
        tx.put("idempotency", key, {"run_id": rid})
        _append(tx, ctx, run, {"type": "run.created", "payload": {"summary": "Search planned."}})
        return {"run_id": rid, "status": "planned"}

    return store.atomic(ctx.workspace_id, create)


_OFFER_FIELDS = {
    "offer_id", "supplier_id", "supplier_name", "product_name", "quantity", "unit",
    "price_minor", "currency", "profile_id", "profile_version", "attributes", "lead_days",
    "evidence_ids", "evidence_revisions", "observed_at", "expires_at", "source_revision",
    "published_at", "received_at",
}
_FILE_FIELDS = {
    "file_id", "name", "supplier_id", "scope", "reference", "status", "source_revision",
    "fields", "published_at", "expires_at", "media_type", "scan_status",
}
_TASK_EVENTS = {
    "task.planned", "task.started", "tool.started", "tool.completed", "task.reported",
    "task.completed", "task.failed", "task.superseded",
}
_AGENTS = {"manager", "supplier", "evidence", "alternatives", "documents"}


def _published(item, req, wid):
    return (
        item and item.get("workspace_id", wid) == wid and item.get("supplier_id")
        and item.get("status", "published") == "published" and item.get("published_at")
        and item.get("source_revision") and item.get("profile_id") == req["profile_id"]
        and item.get("profile_version", 1) == req["profile_version"]
        and not supplier._prohibited_offer(item)
    )


def _evidence(item, file_id, supplier_id, wid):
    return (
        item and item.get("workspace_id", wid) == wid and item.get("file_id") == file_id
        and item.get("supplier_id") == supplier_id and item.get("fields")
        and item.get("status") == "published" and item.get("source_revision")
        and usable_review(item)
    )


def _project(data, fields):
    return {key: data[key] for key in fields if key in data}


def _product(row):
    return {**row, "attributes": marketplace.product_attributes(row.get("attributes", {}))}


def _buyer_offer(row, route: delivery.Delivery):
    projected = _project(row, _OFFER_FIELDS)
    public = row["offer_id"].startswith("market_")
    if public:
        projected["marketplace"] = True
    if public or "attributes" in row:
        projected["attributes"] = marketplace.buyer_attributes(row.get("attributes", {}), public=public)
    # Preserve the original offer shape for legacy records and bind any resolved
    # estimate into the proposal hash, including for marketplace revalidation.
    if delivery.DELIVERY_KEYS.intersection(projected.get("attributes", {})):
        projected.update(route.details())
    return projected


class SourcingGateway:
    """One authenticated run. Only linked, published evidence is available to tools."""

    def __init__(self, ctx: RequestContext, requirement: Requirement, run_id: str):
        self.ctx = ctx
        self.requirement = requirement
        self.run_id = run_id
        self.offers = {}
        self.excluded_routes = 0
        self.evidence = {}
        self._searched = False

    def _authorize(self, context):
        if context != self.ctx:
            raise HTTPException(403, "Unauthorized tool context.")

    async def search_offers(self, context: RequestContext, requirement: Requirement) -> list[Offer]:
        self._authorize(context)
        if requirement != self.requirement:
            raise _changed()
        if requires_verified_certificate(requirement):
            return []
        if not self._searched:
            rows = await run_in_threadpool(store.list, self.ctx.workspace_id, "offers")
            rows.extend(await run_in_threadpool(marketplace.discover, self.ctx))
            terms = product_terms(requirement["product_query"])
            for row in rows:
                if (not _published(row, requirement, self.ctx.workspace_id)
                        or _own_supply(self.ctx, row)):
                    continue
                route = delivery.resolve(row, requirement["destination"])
                if route.status == "unsupported":
                    if matches_product(_product(row), terms):
                        self.excluded_routes += 1
                    continue
                self.offers[row["offer_id"]] = _buyer_offer(row, route)
            self._searched = True
        # Only the ranking tool's working copy uses the destination estimate in
        # its lead-time slot. Keep the supplier's local lead_days on the record.
        candidates = deepcopy([_product(row) for row in self.offers.values()])
        for offer in candidates:
            if offer.get("delivery_days") is not None:
                offer["lead_days"] = offer["delivery_days"]
        return candidates

    async def read_evidence(self, context: RequestContext, file_id: str) -> dict[str, object]:
        self._authorize(context)
        suppliers = {
            offer["supplier_id"] for offer in self.offers.values()
            if file_id in offer["evidence_ids"]
        }
        if not suppliers or not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", file_id):
            raise HTTPException(404, "Evidence not found.")
        if file_id not in self.evidence:
            item = await run_in_threadpool(store.get, self.ctx.workspace_id, "files", file_id)
            if not any(_evidence(item, file_id, sid, self.ctx.workspace_id) for sid in suppliers):
                raise HTTPException(404, "Evidence not found.")
            self.evidence[file_id] = _project(item, _FILE_FIELDS)
            if item.get("certificate_check") is not None:
                # Never send specialist findings or extracted fields to the ranking tool.
                self.evidence[file_id]["certificate_check"] = {"status": item["certificate_check"]["status"]}
        return deepcopy(self.evidence[file_id])

    async def read_document(self, context: RequestContext, file_id: str) -> DocumentContent:
        item = await self.read_evidence(context, file_id)
        current = await run_in_threadpool(store.get, self.ctx.workspace_id, "files", file_id)
        if (not _evidence(current, file_id, item["supplier_id"], self.ctx.workspace_id)
                or current.get("scan_status") != "clean"
                or current["source_revision"] != item["source_revision"]):
            raise _changed()
        data = await run_in_threadpool(store.download, self.ctx.workspace_id, file_id)
        if current.get("sha256") and hashlib.sha256(data).hexdigest() != current["sha256"]:
            raise _changed()
        return DocumentContent(file_id, item.get("media_type", "application/octet-stream"),
                               data, item["source_revision"])

    async def emit_event(self, context: RequestContext, event: EventDraft) -> None:
        self._authorize(context)
        if (event["run_id"] != self.run_id
                or event["requirement_version"] != self.requirement["requirement_version"]):
            raise _changed()
        # Run lifecycle events are emitted only by the committing transactions.
        if event["type"] in {"run.created", "run.completed", "run.failed"}:
            return
        if (event["type"] not in _TASK_EVENTS or event["agent"] not in _AGENTS
                or not isinstance(event["task_id"], str) or not event["task_id"]
                or not isinstance(event["parent_task_id"], str | None)):
            raise ValueError("Invalid public event")
        payload = event["payload"]
        public = {
            key: payload[key][:limit]
            for key, limit in (("summary", 1000), ("tool_name", 100), ("call_id", 150),
                               ("recipient_task_id", 150), ("error_code", 100))
            if isinstance(payload.get(key), str)
        }
        if "summary" not in public:
            raise ValueError("Missing public summary")
        if event["type"] == "tool.completed" and public.get("tool_name") == "search_offers":
            public["summary"] += self._route_summary()
        known = {key: row["source_revision"] for key, row in (self.offers | self.evidence).items()}
        if "source_ids" in payload:
            public["source_ids"] = [key for key in payload["source_ids"] if key in known]
        versions = {
            key: value for key, value in event["source_versions"].items()
            if key in known and known[key] == value
        }

        def record(tx):
            run = _owned(self.ctx, tx.get("runs", self.run_id))
            if run["status"] != "running":
                raise _changed()
            _check_request(tx, self.ctx, self.requirement)
            _append(tx, self.ctx, run, {**event, "payload": public, "source_versions": versions})

        await run_in_threadpool(store.atomic, self.ctx.workspace_id, record)

    def _route_summary(self):
        if self.excluded_routes:
            noun = "listing" if self.excluded_routes == 1 else "listings"
            return f" Excluded {self.excluded_routes} matching {noun} without delivery to this destination."
        return ""


def _check_terms(req, offer, now):
    """Independently enforce the buyer's constraints on the actual published record."""
    if requires_verified_certificate(req):
        raise _changed()
    route = delivery.resolve(offer, req["destination"])
    if (route.status == "unsupported" or supplier._prohibited_offer(offer)
            or not matches_product(_product(offer), product_terms(req["product_query"]))):
        raise _changed()
    lead = route.days if route.days is not None else offer.get("lead_days")
    price = offer["price_minor"]
    if (not units_match(offer["unit"], req["unit"]) or offer["currency"] != req["currency"]
            or type(price) is not int or price < 0
            or type(lead) is not int or not 0 <= lead <= 36500
            or now + timedelta(days=lead) > _end(req["deadline"])
            or _end(offer["published_at"]) > now
            or offer.get("observed_at") and _end(offer["observed_at"]) > now
            or offer.get("expires_at") and _end(offer["expires_at"]) <= now):
        raise _changed()
    quantity = Decimal(req["quantity"])
    with localcontext() as arithmetic:
        arithmetic.prec = 64
        if (Decimal(offer["quantity"]) < quantity
                or req["budget_minor"] is not None and quantity * price > req["budget_minor"]):
            raise _changed()
    return route


def _current_result(read, ctx, run, tx=None):
    """Rebuild the exact result from published records, avoiding a large run document."""
    if run.get("invalidated"):
        raise _changed()
    req = run["requirement"]
    result = run["result"]
    now = _now()
    versions = {}
    offers = []
    files = {}
    for oid in result["candidate_offer_ids"]:
        offer = marketplace.resolve(ctx, oid, tx) if oid.startswith("market_") else read("offers", oid)
        if (not _published(offer, req, ctx.workspace_id) or offer["offer_id"] != oid
                or _own_supply(ctx, offer)):
            raise _changed()
        route = _check_terms(req, offer, now)
        offers.append(_buyer_offer(offer, route))
        versions[oid] = offer["source_revision"]
        labels = set()
        for fid in offer["evidence_ids"]:
            if fid not in files:
                files[fid] = read("files", fid)
            file = files[fid]
            if not _evidence(file, fid, offer["supplier_id"], ctx.workspace_id):
                raise _changed()
            revision = file["source_revision"]
            if "evidence_revisions" in offer and offer["evidence_revisions"].get(fid) != revision:
                raise _changed()
            versions[fid] = revision
            names = checked_evidence_labels(file, offer, now)
            if names is None:
                raise _changed()
            labels.update(names)
        if not all(evidence_label(required) in labels for required in req["required_evidence"]):
            raise _changed()
    full = {**result, "offers": offers}
    if versions != result["source_versions"] or _hash(full) != run["proposal_hash"]:
        raise _changed()
    return full


def _failure(tx, ctx, run, code):
    _append(tx, ctx, {**run, "status": "failed"}, {
        "type": "run.failed",
        "payload": {"summary": "Search stopped. Start a new search.", "error_code": code},
    })


def _claim(ctx, run_id):
    def claim(tx):
        run = _owned(ctx, tx.get("runs", run_id))
        if run["status"] == "completed":
            _check_request(tx, ctx, run["requirement"])
            return {**run, "result": _current_result(tx.get, ctx, run, tx)}
        if run["status"] == "running":
            if _end(run["timeout_at"]) <= _now():
                _failure(tx, ctx, run, "timeout")
                return None
            return run
        if run["status"] != "planned":
            raise HTTPException(409, "Search failed. Start a new search.")
        try:
            _check_request(tx, ctx, run["requirement"])
        except HTTPException as exc:
            if exc.status_code != 409:
                raise
            _failure(tx, ctx, run, "superseded")
            return None
        timeout = _now() + timedelta(seconds=EXECUTION_SECONDS)
        tx.put("runs", run_id, {**run, "status": "running", "timeout_at": timeout.isoformat()})
        return run

    return store.atomic(ctx.workspace_id, claim)


def _finish(ctx, gateway, proposal: SourcingProposal):
    req = gateway.requirement
    ids = proposal["candidate_offer_ids"]
    if (proposal["request_id"] != req["request_id"]
            or proposal["requirement_version"] != req["requirement_version"]
            or len(ids) != len(set(ids)) or not set(ids) <= gateway.offers.keys()):
        raise _changed()
    result = {
        "run_id": gateway.run_id, "request_id": req["request_id"],
        "requirement_version": req["requirement_version"], "candidate_offer_ids": ids,
        "public_summary": proposal["public_summary"], "unresolved_fields": proposal["unresolved_fields"],
        "source_versions": dict(proposal["source_versions"]),
    }
    offers = [gateway.offers[key] for key in ids]
    if requires_verified_certificate(req):
        result["public_summary"] = VERIFICATION_UNAVAILABLE
        result["unresolved_fields"] = [VERIFIED_CERTIFICATE]
    result["public_summary"] += gateway._route_summary()
    if offers:
        if any("certification_status" in o.get("attributes", {}) for o in offers):
            result["public_summary"] += " " + marketplace.CLAIM_NOTICE
        first = delivery.resolve(offers[0], req["destination"])
        result["public_summary"] += " " + first.summary()
        if first.days is not None and any(o.get("delivery_days") is None for o in offers):
            result["public_summary"] += " Some other delivery estimates are unconfirmed."
    for offer in offers:
        for fid in offer["evidence_ids"]:
            if fid in gateway.evidence:
                revision = gateway.evidence[fid]["source_revision"]
                if result["source_versions"].setdefault(fid, revision) != revision:
                    raise _changed()
    proposal_hash = _hash({**result, "offers": offers})

    def complete(tx):
        run = _owned(ctx, tx.get("runs", gateway.run_id))
        if run["status"] != "running" or _now() >= _end(run["timeout_at"]):
            raise _changed()
        _check_request(tx, ctx, req)
        completed = {**run, "status": "completed", "result": result, "proposal_hash": proposal_hash}
        full = _current_result(tx.get, ctx, completed, tx)
        if _now() >= _end(run["timeout_at"]):
            raise TimeoutError
        _append(tx, ctx, completed, {
            "type": "run.completed", "source_versions": result["source_versions"],
            "payload": {"summary": result["public_summary"][:1000], "source_ids": ids},
        })
        return full

    return store.atomic(ctx.workspace_id, complete)


@router.post("/runs/{run_id}/execute")
async def execute(run_id: ID, body: Input, ctx: RequestContext = Depends(context)):
    return await execute_search(run_id, ctx, structured_product=False)


async def execute_search(run_id: str, ctx: RequestContext, *, structured_product: bool):
    require_role(ctx, "buyer")
    run = await run_in_threadpool(_claim, ctx, run_id)
    if run and run["status"] == "running":
        # Concurrent callers join the original request without invoking the agent twice.
        while run["status"] == "running" and _now() < _end(run["timeout_at"]):
            await asyncio.sleep(0.5)
            run = _owned(ctx, await run_in_threadpool(store.get, ctx.workspace_id, "runs", run_id))
        run = await run_in_threadpool(_claim, ctx, run_id)
    if not run:
        raise _changed()
    if run["status"] == "completed":
        return run["result"]

    try:
        async with asyncio.timeout(EXECUTION_SECONDS):
            await run_in_threadpool(budget, ctx, "text")
            gateway = SourcingGateway(ctx, run["requirement"], run_id)
            proposal = await AgentServiceImpl(structured_product=structured_product).run_sourcing(
                ctx, deepcopy(run["requirement"]), gateway, run_id=run_id,
            )
            return await run_in_threadpool(_finish, ctx, gateway, proposal)
    except (Exception, asyncio.CancelledError) as exc:
        code = "timeout" if isinstance(exc, TimeoutError) else "execution_failed"

        def fail(tx):
            current = _owned(ctx, tx.get("runs", run_id))
            if current["status"] == "running":
                _failure(tx, ctx, current, code)

        await run_in_threadpool(store.atomic, ctx.workspace_id, fail)
        if isinstance(exc, (HTTPException, asyncio.CancelledError)):
            raise
        raise HTTPException(503, "Search unavailable. Start a new search.") from exc


@router.get("/runs/{run_id}/events")
def events(run_id: ID, after: int = Query(0, ge=0), ctx: RequestContext = Depends(context)):
    require_role(ctx, "buyer")
    wid = ctx.workspace_id
    initial = _owned(ctx, store.get(wid, "runs", run_id))

    async def stream():
        yield ": connected\n\n"
        seq = after
        run = initial
        loop = asyncio.get_running_loop()
        end = loop.time() + EXECUTION_SECONDS + 15
        heartbeat = loop.time() + 10
        while True:
            while seq < run["seq"]:
                event = await run_in_threadpool(store.get, wid, f"runs/{run_id}/events", str(seq + 1))
                if not event or event["seq"] != seq + 1:
                    return  # Disconnect at a gap so the client can replay from its last event.
                seq += 1
                data = json.dumps(event, ensure_ascii=False, separators=(",", ":"))
                yield f"id: {seq}\ndata: {data}\n\n"
            if run["status"] in {"completed", "failed"} or loop.time() >= end:
                return
            if loop.time() >= heartbeat:
                yield ": keep-alive\n\n"
                heartbeat = loop.time() + 10
            await asyncio.sleep(0.5)
            run = _owned(ctx, await run_in_threadpool(store.get, wid, "runs", run_id))

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


def _snapshot(tx, ctx, run_id, offer_id, *, confirming=False):
    run = _owned(ctx, tx.get("runs", run_id))
    if run["status"] != "completed":
        raise HTTPException(409, "Only a completed search can be reviewed.")
    if offer_id not in run["result"]["candidate_offer_ids"]:
        raise HTTPException(404, "Candidate not found.")
    req = run["requirement"]
    try:
        _check_request(tx, ctx, req)
        result = _current_result(tx.get, ctx, run, tx)
    except HTTPException as exc:
        if exc.status_code != 409:
            raise
        # Commit the invalidation before returning a conflict to the buyer.
        if not run.get("invalidated"):
            _append(tx, ctx, {**run, "invalidated": True}, {
                "type": "approval.invalidated" if confirming else "source.changed",
                "payload": {"summary": "This proposal is out of date. Start a new search."},
            })
        return None
    offer = next(row for row in result["offers"] if row["offer_id"] == offer_id)
    return {
        "uid": ctx.uid, "workspace_id": ctx.workspace_id, "run_id": run_id,
        "requirement": req, "offer": offer, "source_versions": result["source_versions"],
        "proposal_hash": run["proposal_hash"],
    }


def _review(snapshot, approval_id, expires_at):
    binding = {**snapshot, "approval_id": approval_id, "expires_at": expires_at}
    return {**binding, "payload_hash": _hash(binding)}


@router.post("/approvals")
def review(body: ReviewInput, ctx: RequestContext = Depends(context)):
    require_role(ctx, "buyer")
    budget(ctx, "write")
    approval_id = uuid4().hex
    expires = (_now() + timedelta(minutes=5)).isoformat()

    def create(tx):
        snapshot = _snapshot(tx, ctx, body.run_id, body.offer_id)
        if snapshot is None:
            return None
        record = _review(snapshot, approval_id, expires)
        tx.put("approvals", approval_id, record)
        return _project(record, {"approval_id", "expires_at", "payload_hash", "offer", "requirement"})

    result = store.atomic(ctx.workspace_id, create)
    if result is None:
        raise _changed()
    return result


def _draft(record, stale):
    return {
        **_project(record, {"draft_id", "created_at", "requirement", "offer"}),
        "stale": stale,
    }


def _allowed_draft(record):
    return not (_prohibited_request(record["requirement"]) or supplier._prohibited_offer(record["offer"]))


def _historical_draft(ctx, record, read, tx=None):
    if not _allowed_draft(record):
        raise HTTPException(422, trade_policy.REFUSAL)
    req = record["requirement"]
    current = read("requests", req["request_id"])
    stale = (not current or current["uid"] != ctx.uid or current["requirement"] != req
             or _end(req["deadline"]) <= _now())
    if not stale:
        try:
            run = read("runs", record["run_id"])
            if not run or run["uid"] != ctx.uid or run.get("proposal_hash") != record["proposal_hash"]:
                raise _changed()
            _current_result(read, ctx, run, tx)
        except HTTPException as exc:
            if exc.status_code != 409:
                raise
            stale = True
    return _draft(record, stale)


@router.post("/approvals/{approval_id}/confirm")
def confirm(approval_id: ID, body: Confirmation, ctx: RequestContext = Depends(context)):
    require_role(ctx, "buyer")
    budget(ctx, "write")
    key = _hash([ctx.uid, "confirm", body.idempotency_key])
    draft_id = uuid4().hex

    def save(tx):
        record = _owned(ctx, tx.get("approvals", approval_id))
        if ctx.workspace_id != personal(ctx.uid):
            membership = tx.get("members", ctx.uid)
            if not membership or "buyer" not in membership.get("roles", []):
                raise HTTPException(403, "Buyer access has changed.")
        if body.payload_hash != record["payload_hash"]:
            raise HTTPException(409, "Review does not match the approval.")
        prior = tx.get("idempotency", key)
        if prior:
            if prior["approval_id"] != approval_id:
                raise HTTPException(409, "Idempotency key already used.")
            draft = _owned(ctx, tx.get("drafts", prior["draft_id"]))
            return _historical_draft(ctx, draft, tx.get, tx)
        if record.get("draft_id"):
            raise HTTPException(409, "This review has already been approved.")
        if _now() >= _end(record["expires_at"]):
            raise HTTPException(410, "Review expired. Review the offer again.")

        snapshot = _snapshot(tx, ctx, record["run_id"], record["offer"]["offer_id"], confirming=True)
        if snapshot is None:
            tx.put("approvals", approval_id, {**record, "invalidated": True})
            return None
        if _review(snapshot, approval_id, record["expires_at"]) != record:
            raise _changed()
        created = _now()
        if created >= _end(record["expires_at"]):
            raise HTTPException(410, "Review expired. Review the offer again.")
        draft = {**record, "draft_id": draft_id, "created_at": created.isoformat()}
        tx.put("approvals", approval_id, {**record, "draft_id": draft_id})
        tx.put("drafts", draft_id, draft)
        tx.put("idempotency", key, {"approval_id": approval_id, "draft_id": draft_id})
        return _draft(draft, False)

    result = store.atomic(ctx.workspace_id, save)
    if result is None:
        raise _changed()
    return result


@router.get("/drafts")
def drafts(ctx: RequestContext = Depends(context)):
    require_role(ctx, "buyer")

    @cache
    def read(collection, key):
        return store.get(ctx.workspace_id, collection, key)

    rows = [row for row in store.list(ctx.workspace_id, "drafts")
            if row["uid"] == ctx.uid and _allowed_draft(row)]
    rows.sort(key=lambda row: row["created_at"], reverse=True)
    return [_historical_draft(ctx, row, read) for row in rows]
