# API and integration contracts

Version: **1**. This document defines the boundary between the product API and intelligence module. Interface changes require coordinated implementation and validation across consumers.

## Service endpoints

`GET /health` → `{"status":"ok"}`. Avoid `/healthz`: Cloud Run reserves some paths ending in `z` before requests reach the application.

`GET /api/v1/ping` → `{"status":"ok","service":"samanvaya","contract_version":"1"}`.

`GET /api/v1/me` returns the signed-in account's personal workspace. Pass the workspace ID in the workspace query parameter to open a shared workspace. The owner manages roles through GET and PUT on the workspace members endpoint.

## Product API

Every private request carries `Authorization: Bearer <Firebase ID token>`. The server verifies the token and workspace membership. A workspace ID in a URL is a selector, never proof of permission. Supplier operations also check the permitted supplier IDs.

All paths in the table start with `/api/v1/workspaces/{workspace_id}`. `/api/v1/me` is the exception: it returns the caller’s permitted workspaces and roles.

| Method and path | Input | Output / behavior |
| --- | --- | --- |
| `GET /catalogue` | Allowed filters | Published offers and provenance only |
| `POST /catalogue` | Supplier ID, profile/version, validated fields | Draft offer; no publication yet |
| `POST /catalogue/{offer_id}/publish` | Draft ID and expected current revision | New immutable revision; reject a stale edit with 409 |
| `POST /files` | Multipart PDF/JPG/PNG, supplier, scope and reference | Private file ID and metadata; no extraction yet |
| `GET /files/{file_id}` | Caller’s authorised file request | Original file bytes through the backend |
| `POST /extractions` | `file_id`, `profile_version` | Bounded request that returns a persisted extraction draft; no background job is silently abandoned |
| `POST /extractions/{id}/publish` | Reviewed fields, expected revision | Supplier-confirmed revision; not an authenticity badge |
| `POST /requests` | Structured requirement | Request ID and requirement version 1 |
| `PATCH /requests/{id}` | Changes and expected version | Incremented version; old runs/approvals become stale |
| `POST /runs` | Request ID, expected requirement version, idempotency key | Persisted run ID in `planned`; this call does not launch work |
| `POST /runs/{id}/execute` | Run ID already bound to the caller | Await bounded agent execution; persist events while the request is active; duplicate execution returns the existing state |
| `GET /runs/{id}/events?after=42` | Last seen sequence | Authenticated SSE stream / replay of public events |
| `POST /approvals` | Run ID and offer ID. Server binds current versions | Review ID, payload hash, expiry; no action yet |
| `POST /approvals/{id}/confirm` | Payload hash, explicit approval and idempotency key | Atomic version check + one saved draft, or 409/410; never send or reserve |
| `GET /drafts` | Allowed workspace | Drafts with stale/current status and their source snapshot |

Use JSON error bodies with `error.code`, `error.message`, `error.request_id`. Use 401 for missing/invalid login, 403 for insufficient membership, 404 for an inaccessible individual record, 409 for stale versions, 410 for expired approval, 422 for invalid fields, 429 for limits and 503 for a temporary dependency failure. Do not leak private record names in errors.

The client reads error.message and the HTTP status. The service adds a request identifier to API errors.

## Python interfaces

The typed interface is [ports.py](../apps/api/src/samanvaya/product/ports.py). The product module implements `ToolGateway`; the intelligence module implements `AgentService`.

1. The product API authenticates the caller, loads membership and creates `RequestContext`.
2. The product API verifies ownership of the persisted run and calls `AgentService.run_sourcing(context, requirement, gateway, run_id=run_id)`. Events use that server-supplied run ID, never a value from model output or a shared global variable.
3. The intelligence module searches and reads through the gateway. It cannot construct a new user/workspace identity from a model message.
4. The intelligence module sends public task facts to `gateway.emit_event`. The product module adds the workspace, event ID, sequence and server timestamp, then stores the event.
5. The intelligence module returns a proposal. The product API rechecks deterministic constraints. Only the approval endpoint can create an approved draft.

The document entry point is `AgentService.extract_document(context, file_id, profile_version, gateway)`. Only the explicitly allowed extraction tool invokes it. It returns suggested fields with source references and uncertainty. The product module stores the draft for supplier review.

The manager speaks to the buyer. Specialists perform bounded tasks. Do not require five separate Cloud Run services or an agent-to-agent network protocol for this first version.

## Events, live work and reconnects

The wire format is [event.schema.json](event.schema.json). Its envelope contains `v`, `event_id`, `seq`, `run_id`, `task_id`, `parent_task_id`, `workspace_id`, `type`, `agent`, `occurred_at`, `requirement_version`, `source_versions`, and `payload`.

The UI first creates a run, opens its event stream, then calls execute. This keeps real progress visible while the execute request keeps Cloud Run active. Do not return a successful “job started” response and rely on an in-memory thread to finish after the request ends. For the first slice, bound text/extraction work to 60 seconds; persist failure/aborted states and offer explicit retry. If durable long jobs become necessary, add Cloud Tasks and a worker request deliberately.

Persist every public event before streaming it. Sequence numbers increase within a run. Deduplicate by event ID, request missing sequences, and prevent old requirement versions from replacing current results. The event store is Firestore, not a Python global variable. A disconnected stream does not itself grant permission to restart an action.

`task.planned` means assigned. `task.started` means execution began. Never animate planned work as completed. Tool arguments are filtered. Payloads contain task briefs, tool names, source references and result facts—not hidden prompts or private reasoning.

## Voice connection

The live router at `/ws/v1/live` accepts a first JSON message with wid and token. The router verifies buyer access before opening a Gemini session. Dictation is handed to the editable form and cannot perform approval actions.

The browser sends the Firebase ID token in the first message. Reject missing/invalid auth after a short timeout, check Origin against an allowlist, and open no Gemini session before membership succeeds. Do not put bearer tokens in URLs. Stop playback on interruption. Keep transcripts editable; speech alone never approves a draft.

## Shared value rules

Use integer minor currency units: ₹42 is `price_minor: 4200`, with `currency: INR` and a price unit. Quantities are decimal strings plus explicit units; convert with decimal arithmetic on the server. Do not let a model do money or stock arithmetic. Missing freight/tax is unknown, not zero.

Supplier observations, receipt time, publication time, expiry, source IDs and revisions travel with an offer. Published revisions are immutable. A requirement change increments its version. A stock change invalidates dependent proposals. Approval binds the exact proposal hash and all relevant versions and expires after five minutes in the first implementation.

Add a contract test when changing an interface shape. This folder governs the implementation contract.
