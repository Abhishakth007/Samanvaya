# The agreement between both developers

This folder is the shared plug shape. If one developer changes the plug, the other must know before merging it. Version: **1**. Most product endpoints below are planned, not implemented.

## What works in the starter

`GET /healthz` → `{"status":"ok"}`.

`GET /api/v1/ping` → `{"status":"ok","service":"samanvaya","contract_version":"1"}`.

`GET /api/v1/me` deliberately returns **501** until real authentication exists. A fake successful login would hide unfinished work.

## Product API — Developer A owns it

Every private request carries `Authorization: Bearer <Firebase ID token>`. The server verifies the token and workspace membership. A workspace ID in a URL is a selector, never proof of permission. Supplier operations also check the permitted supplier IDs.

All paths in the table start with `/api/v1/workspaces/{workspace_id}`. `/api/v1/me` is the exception: it returns the caller’s permitted workspaces and roles.

| Method and path | Input | Output / behavior |
| --- | --- | --- |
| `GET /catalogue` | Allowed filters | Published offers and provenance only |
| `POST /catalogue` | Supplier ID, profile/version, validated fields | Draft offer; no publication yet |
| `POST /catalogue/{offer_id}/publish` | Expected current revision | New immutable revision; reject a stale edit with 409 |
| `POST /files` | Multipart PDF/JPG/PNG, supplier, scope and reference | Private file ID and metadata; no extraction yet |
| `GET /files/{file_id}` | Caller’s authorised file request | Original file bytes through the backend |
| `POST /extractions` | `file_id`, `profile_version` | Bounded request that returns a persisted extraction draft; no background job is silently abandoned |
| `POST /extractions/{id}/publish` | Reviewed fields, expected revision | Supplier-confirmed revision; not an authenticity badge |
| `POST /requests` | Structured requirement | Request ID and requirement version 1 |
| `PATCH /requests/{id}` | Changes and expected version | Incremented version; old runs/approvals become stale |
| `POST /runs` | Request ID, expected requirement version, idempotency key | Persisted run ID in `planned`; this call does not launch work |
| `POST /runs/{id}/execute` | Run ID already bound to the caller | Await bounded agent execution; persist events while the request is active; duplicate execution returns the existing state |
| `GET /runs/{id}/events?after=42` | Last seen sequence | Authenticated SSE stream / replay of public events |
| `POST /approvals` | Exact proposal, requirement/source versions | Review ID, payload hash, expiry; no action yet |
| `POST /approvals/{id}/confirm` | Explicit approval and idempotency key | Atomic version check + one saved draft, or 409/410; never send or reserve |
| `GET /drafts` | Allowed workspace | Drafts with stale/current status and their source snapshot |

Use JSON error bodies with `error.code`, `error.message`, `error.request_id`. Use 401 for missing/invalid login, 403 for insufficient membership, 404 for an inaccessible individual record, 409 for stale versions, 410 for expired approval, 422 for invalid fields, 429 for limits and 503 for a temporary dependency failure. Do not leak private record names in errors.

The starter currently uses FastAPI’s default error format. Introduce the agreed product error shape with the first product router, and update tests together.

## Python connection — both developers agree on this

The typed interface is [ports.py](../apps/api/src/samanvaya/product/ports.py). Developer A implements `ToolGateway`; Developer B implements `AgentService`.

1. A authenticates the person, loads their membership and creates `RequestContext`.
2. A verifies that the persisted run belongs to this caller/workspace and calls `AgentService.run_sourcing(context, requirement, gateway, run_id=run_id)`. B uses that server-supplied run ID for its events; it never takes a run ID from model output or a shared global variable.
3. B searches and reads through the gateway. B cannot construct a new user/workspace identity from a model message.
4. B sends **public task facts** to `gateway.emit_event`. A adds the workspace, event ID, sequence and server timestamp, then stores it.
5. B returns a proposal. A rechecks deterministic business constraints. Only A’s approval endpoint can create the approved draft.

The document entry point is `AgentService.extract_document(context, file_id, profile_version, gateway)`. Only the explicitly allowed extraction tool invokes it. It returns suggested fields with source references and uncertainty. A stores the draft; the supplier reviews it.

The manager speaks to the buyer. Specialists perform bounded tasks. Do not require five separate Cloud Run services or an agent-to-agent network protocol for this first version.

## Events, live work and reconnects

The wire format is [event.schema.json](event.schema.json). Its envelope contains `v`, `event_id`, `seq`, `run_id`, `task_id`, `parent_task_id`, `workspace_id`, `type`, `agent`, `occurred_at`, `requirement_version`, `source_versions`, and `payload`.

The UI first creates a run, opens its event stream, then calls execute. This keeps real progress visible while the execute request keeps Cloud Run active. Do not return a successful “job started” response and rely on an in-memory thread to finish after the request ends. For the first slice, bound text/extraction work to 60 seconds; persist failure/aborted states and offer explicit retry. If durable long jobs become necessary, add Cloud Tasks and a worker request deliberately.

Persist every public event before streaming it. Sequence numbers increase within a run. Deduplicate by event ID, request missing sequences, and prevent old requirement versions from replacing current results. The event store is Firestore, not a Python global variable. A disconnected stream does not itself grant permission to restart an action.

`task.planned` means assigned. `task.started` means execution began. Never animate planned work as completed. Tool arguments are filtered. Payloads contain task briefs, tool names, source references and result facts—not hidden prompts or private reasoning.

## Voice connection

Reserve `/ws/v1/live`. B builds the live router; A mounts it in `main.py` and injects an `authorize_session` callback plus the gateway. Define its exact callable signature together before chunk 5.

The browser sends the Firebase ID token in the first message. Reject missing/invalid auth after a short timeout, check Origin against an allowlist, and open no Gemini session before membership succeeds. Do not put bearer tokens in URLs. Stop playback on interruption. Keep transcripts editable; speech alone never approves a draft.

## Shared value rules

Use integer minor currency units: ₹42 is `price_minor: 4200`, with `currency: INR` and a price unit. Quantities are decimal strings plus explicit units; convert with decimal arithmetic on the server. Do not let a model do money or stock arithmetic. Missing freight/tax is unknown, not zero.

Supplier observations, receipt time, publication time, expiry, source IDs and revisions travel with an offer. Published revisions are immutable. A requirement change increments its version. A stock change invalidates dependent proposals. Approval binds the exact proposal hash and all relevant versions and expires after five minutes in the first implementation.

Both developers add a contract test before changing any of these shapes. Earlier schemas under `design/` are design studies; this folder governs the implementation.
