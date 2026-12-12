"""Buyer sourcing, replayable activity and approval of unsent drafts."""

import asyncio
import hashlib
import json
import re
import unicodedata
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
from .access import budget, context, require_role, personal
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


def _check_request(tx, ctx, requirement):
    item = tx.get("requests", requirement["request_id"])
    if not item or item["uid"] != ctx.uid or item["requirement"] != requirement:
        raise _changed()
    if _end(requirement["deadline"]) <= _now():
        raise _changed()


@router.post("/requests")
def create_request(body: RequestInput, ctx: RequestContext = Depends(context)):
    require_role(ctx, "buyer")
    budget(ctx, "write")
    rid = uuid4().hex
    req = dict(body.model_dump(), request_id=rid, requirement_version=1)
    store.put(ctx.workspace_id, "requests", rid, {"uid": ctx.uid, "requirement": req})
    return req


@router.patch("/requests/{request_id}")
def update_request(request_id: ID, body: UpdateInput, ctx: RequestContext = Depends(context)):
    require_role(ctx, "buyer")
    budget(ctx, "write")

    def update(tx):
        old = _owned(ctx, tx.get("requests", request_id))
        if old["requirement"]["requirement_version"] != body.expected_version:
            raise _changed()
        req = body.model_dump(exclude={"expected_version"})
        req.update(request_id=request_id, requirement_version=body.expected_version + 1)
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
            req = run["requirement"]
            if (req["request_id"], req["requirement_version"]) != (
                body.request_id, body.requirement_version
            ):
                raise HTTPException(409, "Idempotency key already used.")
            return {"run_id": run["run_id"], "status": run["status"]}

        req = _owned(ctx, tx.get("requests", body.request_id))["requirement"]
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
    "fields", "published_at", "expires_at", "media_type",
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
    )


def _evidence(item, file_id, supplier_id, wid):
    return (
        item and item.get("workspace_id", wid) == wid and item.get("file_id") == file_id
        and item.get("supplier_id") == supplier_id and item.get("fields")
        and item.get("status") == "published" and item.get("source_revision")
    )


def _project(data, fields):
    return {key: data[key] for key in fields if key in data}


class SourcingGateway:
    """One authenticated run. Only linked, published evidence is available to tools."""

    def __init__(self, ctx: RequestContext, requirement: Requirement, run_id: str):
        self.ctx = ctx
        self.requirement = requirement
        self.run_id = run_id
        self.offers = {}
        self.evidence = {}
        self._searched = False

    def _authorize(self, context):
        if context != self.ctx:
            raise HTTPException(403, "Unauthorized tool context.")

    async def search_offers(self, context: RequestContext, requirement: Requirement) -> list[Offer]:
        self._authorize(context)
        if requirement != self.requirement:
            raise _changed()
        if not self._searched:
            rows = await run_in_threadpool(store.list, self.ctx.workspace_id, "offers")
            self.offers = {
                row["offer_id"]: _project(row, _OFFER_FIELDS)
                for row in rows if _published(row, requirement, self.ctx.workspace_id)
            }
            self._searched = True
        return deepcopy(list(self.offers.values()))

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
        return deepcopy(self.evidence[file_id])

    async def read_document(self, context: RequestContext, file_id: str) -> DocumentContent:
        item = await self.read_evidence(context, file_id)
        current = await run_in_threadpool(store.get, self.ctx.workspace_id, "files", file_id)
        if (not _evidence(current, file_id, item["supplier_id"], self.ctx.workspace_id)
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


def _label(text):
    text = unicodedata.normalize("NFKC", text).casefold()
    return " ".join(re.sub(r"[^\w.%\u0300-\u036f\u0900-\u0dff]+|_|(?<!\d)\.|\.(?!\d)", " ", text).split())


def _check_terms(req, offer, now):
    """Independently enforce the buyer's constraints on the actual published record."""
    terms = set(_label(req["product_query"]).split())
    name = set(_label(offer["product_name"]).split())
    attrs = offer.get("attributes", {})
    available = name | set(_label(" ".join(f"{k} {v}" for k, v in attrs.items())).split())
    filler = set("i we am are would like to buy order purchase please can could you help me us "
                 "looking for need find show want get some source sourcing with and".split())
    if not terms.intersection(name) or terms - available - filler:
        raise _changed()
    lead = offer.get("lead_days")
    price = offer["price_minor"]
    if (offer["unit"].strip().casefold() != req["unit"].casefold() or offer["currency"] != req["currency"]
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


def _labels(file, offer, now):
    fields = {_label(k): v for k, v in file["fields"].items()}
    dates = [fields[key] for key in ("expires on", "expires at", "expiry date", "expiry", "valid until")
             if key in fields]
    if file.get("expires_at"):
        dates.append(file["expires_at"])
    try:
        if any(_end(value) <= now for value in dates):
            raise _changed()
    except (ValueError, TypeError):
        raise _changed() from None

    attrs = {_label(k): _label(v) for k, v in offer.get("attributes", {}).items()}
    products = {_label(offer["product_name"]), _label(offer["offer_id"])}
    products.update(attrs[k] for k in ("sku", "product id", "product code") if k in attrs)
    batches = {attrs[k] for k in ("batch", "batch id", "batch number", "lot") if k in attrs}
    ref = _label(file["reference"])
    if (not ref or file["scope"] not in {"company", "product", "batch"}
            or file["scope"] == "product" and ref not in products
            or file["scope"] == "batch" and ref not in batches
            or "covered product" in fields and _label(fields["covered product"]) not in products
            or "batch" in fields and _label(fields["batch"]) not in batches):
        raise _changed()
    keys = {"type", "document type", "evidence type", "certificate type", "certificate",
            "certificate id", "standard", "certification", "title"}
    return {_label(file["name"]), _label(file["name"].rsplit(".", 1)[0]),
            *(_label(fields[k]) for k in keys & fields.keys())} - {""}


def _current_result(read, ctx, run):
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
        offer = read("offers", oid)
        if not _published(offer, req, ctx.workspace_id) or offer["offer_id"] != oid:
            raise _changed()
        _check_terms(req, offer, now)
        offers.append(_project(offer, _OFFER_FIELDS))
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
            labels.update(_labels(file, offer, now))
        if not all(_label(required) in labels for required in req["required_evidence"]):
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
            return {**run, "result": _current_result(tx.get, ctx, run)}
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
        full = _current_result(tx.get, ctx, completed)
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
            proposal = await AgentServiceImpl().run_sourcing(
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
        result = _current_result(tx.get, ctx, run)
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


def _historical_draft(ctx, record, read):
    req = record["requirement"]
    current = read("requests", req["request_id"])
    stale = (not current or current["uid"] != ctx.uid or current["requirement"] != req
             or _end(req["deadline"]) <= _now())
    if not stale:
        try:
            run = read("runs", record["run_id"])
            if not run or run["uid"] != ctx.uid or run.get("proposal_hash") != record["proposal_hash"]:
                raise _changed()
            _current_result(read, ctx, run)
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
            return _historical_draft(ctx, draft, tx.get)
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

    rows = [row for row in store.list(ctx.workspace_id, "drafts") if row["uid"] == ctx.uid]
    rows.sort(key=lambda row: row["created_at"], reverse=True)
    return [_historical_draft(ctx, row, read) for row in rows]
