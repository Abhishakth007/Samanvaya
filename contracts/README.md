# API and integration contracts

Version: **1**. This document defines the boundary between the product API and intelligence module. Interface changes require coordinated implementation and validation across consumers.

## Service endpoints

`GET /health` → `{"status":"ok"}`. Avoid `/healthz`: Cloud Run reserves some paths ending in `z` before requests reach the application.

`GET /api/v1/ping` → `{"status":"ok","service":"samanvaya","contract_version":"1"}`.

`GET /api/v1/me` returns the signed-in account's personal workspace. Pass the workspace ID in the workspace query parameter to open a shared workspace. The owner manages roles through GET and PUT on the workspace members endpoint.

## Product API

Every private request carries `Authorization: Bearer <Firebase ID token>`. The server verifies the token and workspace membership. A workspace ID in a URL is a selector, never proof of permission. Supplier operations also check the permitted supplier IDs.

All paths in the table start with `/api/v1/workspaces/{workspace_id}`. For sourcing, use the buyer’s active workspace, including when selecting a marketplace offer.

| Method and path | Input | Output / behavior |
| --- | --- | --- |
| `GET /catalogue` | Current workspace and roles | Authorized published offers. The supplier view includes optional `marketplace` status. |
| `GET /catalogue?sourcing=true` | Buyer role | Workspace and global marketplace offers, excluding own supply and duplicates |
| `POST /catalogue` | Supplier ID, profile/version, validated fields | Unpublished draft |
| `POST /catalogue/{offer_id}/publish` | Draft ID and expected current revision | Publish a workspace revision. Preserve the existing listing choice on edits. Reject a stale edit with 409. |
| `PUT /catalogue/{offer_id}/marketplace` | `listed: boolean`, `expected_revision: string` | Current supplier offer with `marketplace: boolean`. A visibility change creates a new `source_revision`. |
| `POST /files` | Multipart PDF/JPG/PNG, supplier, scope and reference | Private file ID and metadata; no extraction yet |
| `GET /files/{file_id}` | Caller’s authorised file request | Original file bytes through the backend |
| `POST /extractions` | `file_id`, `profile_version` | Bounded request that returns a persisted extraction draft; no background job is silently abandoned |
| `POST /extractions/{id}/publish` | Reviewed fields, expected revision | Supplier-confirmed revision; not an authenticity badge |
| `POST /requests` | Structured requirement | Request ID and requirement version 1 |
| `GET /requests/{id}` | Request ID | Current version and fields for the original buyer, including after a lost edit response |
| `PATCH /requests/{id}` | Changes and expected version | Incremented version; old runs/approvals become stale |
| `POST /runs` | Request ID, expected requirement version, idempotency key | Persisted run ID in `planned`; this call does not launch work |
| `POST /runs/{id}/execute` | Run ID already bound to the caller | Search both sources, persist activity and return the validated proposal. Duplicate execution returns the existing state. |
| `GET /runs/{id}/events?after=42` | Last seen sequence | Authenticated SSE stream / replay of public events |
| `POST /approvals` | Run ID and offer ID. Server binds current versions | Review ID, payload hash, expiry; no action yet |
| `POST /approvals/{id}/confirm` | Payload hash, explicit approval and idempotency key | Atomic version check + one saved draft, or 409/410; never send or reserve |
| `GET /drafts` | Allowed workspace | Drafts with stale/current status and their source snapshot |
| `GET /inventory?supplier_id=` | Supplier bound to the configured inventory connection | Unsaved review rows read from the supplier's inventory MCP server. 404 for any other workspace or supplier. 503 with a fixed message when the source fails. Nothing is saved. |

Use JSON error bodies with `error.code`, `error.message`, `error.request_id`. Use 401 for missing/invalid login, 403 for insufficient membership, 404 for an inaccessible individual record, 409 for stale versions, 410 for expired approval, 422 for invalid fields, 429 for limits and 503 for a temporary dependency failure. Do not leak private record names in errors.

The client reads error.message and the HTTP status. The service adds a request identifier to API errors.

Supplier clients can include a stable `idempotency_key` when uploading a file, creating an offer draft or publishing an offer or extraction. Reuse it only for retries of the same operation and content. Review a new draft after a revision conflict.

Search and approval check the same supplier claims. Unit symbols retain prefix case. Required evidence must match a reviewed field such as the document type, standard or certificate ID. Filenames are display metadata. Dates should be ISO calendar dates or timestamps with a time zone. An expired, future-dated, contradictory or incorrectly scoped link disqualifies the offer.

## Marketplace visibility

### Supplier writes

Publishing a new offer keeps it private to the workspace. Treat an absent `marketplace` flag on an existing supplier offer as unlisted. To change visibility, use the published offer’s workspace ID, original offer ID and current supplier revision. Only a supplier authorized to manage that offer may make this request.

```http
PUT /api/v1/workspaces/{workspace_id}/catalogue/{offer_id}/marketplace
Authorization: Bearer <Firebase ID token>
Content-Type: application/json

{"listed":true,"expected_revision":"<current source_revision>"}
```

On success replace the supplier’s local offer with the returned current offer. If the revision matches and visibility is already as requested, the revision stays unchanged. On a stale revision (409), refresh the catalogue and review the current offer before retrying.

The listing stays active across later published edits, including stock and price changes. To withdraw it, send `listed: false` with the latest revision. The offer remains published in the workspace and future edits stay private until it is listed again.

### Buyer reads

Signed-in, verified buyers automatically search both sources through `GET /catalogue?sourcing=true`, `POST /runs/{id}/execute` and live catalogue lookup. No membership in the seller’s workspace is needed for marketplace access. Exclude own supply and duplicates across sources. An offer already available in the buyer’s active workspace appears once as a workspace offer.

| Buyer result | Representation |
| --- | --- |
| Workspace | Omit `marketplace`. Use the authorized workspace offer and its normal provenance and evidence permissions. |
| Global marketplace | Set `marketplace: true`. Full offers use an opaque `market_`-prefixed `offer_id` and opaque supplier and revision references. Keep these values unchanged for downstream checks. |

The marketplace business fields are limited to `supplier_name`, `product_name`, `profile_id`, `profile_version`, `quantity`, `unit`, `price_minor`, `currency`, `lead_days`, `observed_at`, `published_at` and `expires_at`. Never expose the source workspace, private identifiers, product attributes, contact details, documents or linked evidence. Empty attribute and evidence containers convey no private data. A marketplace listing alone cannot satisfy required evidence.

Use the selected proposal’s exact offer ID and run ID for review in the buyer’s workspace. Recheck the current listing and revision before saving an approved draft. A changed or withdrawn listing requires a fresh search.

## Inventory import over MCP

The operator binds one inventory connection to one workspace and supplier with `INVENTORY_MCP_URL`, `INVENTORY_MCP_KEY`, `INVENTORY_MCP_WORKSPACE`, `INVENTORY_MCP_SUPPLIER` and an optional display name in `INVENTORY_MCP_NAME`. The URL must use HTTPS, or HTTP to this machine. Keep the key in Secret Manager, never in the browser, a client bundle or the repository. `GET /me` returns `inventory_supplier` only to a caller who may use the connection.

The server sends `initialize`, `notifications/initialized` and one `tools/call` of `search_inventory` with `limit: 200`, using MCP revision 2025-11-25 over Streamable HTTP. It follows no redirects, reads at most 2 MB and stops after 15 seconds. Application code chooses the tool and arguments. No model sees the response.

The response is untrusted data. Each item must have a one-line SKU, name and unit, plus a finite non-negative decimal quantity with up to 18 whole digits and 9 decimal places. Other items are skipped and counted. Location, reorder level, costs, listing flags and tool error text are never returned.

```json
{"source":{"name":"Whitefield inventory","host":"example.test","read_at":"2026-12-13T10:00:00+00:00","total":2,"skipped":0,"stock_basis":"On hand in the source system. Open orders and reservations are not deducted."},
 "items":[{"sku":"YRN-C30","product_name":"Carded ring-spun yarn Ne 30/1","quantity":"1250.5","unit":"kg"}]}
```

The client turns each item into an unsaved batch row with `observed_at` set to `read_at` and the private attributes `inventory_sku` and `inventory_source`. The source has no selling price, so each row needs one before the supplier can select it. Rows whose `inventory_sku` is already in the batch or the published catalogue are skipped. Publication uses the normal draft and publish routes.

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

### Sourcing dispatch and handoffs

Within a sourcing run, `task_id` equals `agent`. The manager has `parent_task_id: null`. Each specialist keeps `parent_task_id: "manager"` even when sending a report to a peer.

1. Creating the run records `run.created`. Execution begins with the manager's `task.started`.
2. The manager assigns `supplier`, `evidence`, then `alternatives` before interpreting the query. Each assignment emits one `task.planned` with the specialist's ID and its brief in `payload.summary`. Show these tasks as waiting.
3. Each specialist emits `task.started` only when execution reaches it with its inputs. It sends any downstream handoff, reports to the manager, then emits `task.completed`. The next specialist can now start.
4. The manager summarizes the result in `task.completed`. The product API checks the proposal before committing `run.completed`. A `run.failed` ends the run even if some tasks are still waiting.

For each `task.reported`, draw the communication from `task_id` to `payload.recipient_task_id`. The following reports occur in order on a successful run.

| Sender | Recipient | Contents of `source_versions` |
| --- | --- | --- |
| `supplier` | `evidence` | Matching offers after the initial checks |
| `supplier` | `manager` | The same matching offers |
| `evidence` | `alternatives` | Only offers that passed evidence checks |
| `evidence` | `manager` | Evidence records supporting those offers |
| `alternatives` | `manager` | Ranked eligible offers |

Each map associates authorized record IDs with their revisions. When nonempty, `payload.source_ids` lists those IDs. An empty result still passes to the next specialist with `source_versions: {}` and no `source_ids`. Use the final proposal for ranking order. Public summaries omit private prompts, reasoning and raw tool arguments.

Pair `tool.started` and `tool.completed` by `run_id` and `payload.call_id`. Both carry the same `payload.tool_name`. The manager calls `interpret_query` only when model interpretation is configured. Supplier calls `search_offers`. Evidence emits one `read_evidence` pair for a batch of distinct linked IDs and skips the tool when there are none. Alternatives ranks locally. A failed gateway call can end with `task.failed` and `run.failed` without a `tool.completed`. Leave dependent tasks unstarted in that case.

## Voice connection

The browser opens `/ws/v1/live` with `{wid, token, conversation: true, side: "buyer" | "supplier"}`. The side defaults to buyer. Omitting conversation retains buyer dictation. The server checks the origin, Firebase token, membership and selected role before opening Gemini Live. Each tool invocation rechecks membership. Tokens stay out of URLs. There is no daily session counter. Sourcing runs and writes still consume their respective budgets.

After `ready`, send 16 kHz mono PCM16 LE or `{type: "message", text}` (up to 1,000 characters). The server streams 24 kHz audio, `transcript` and `assistant` deltas with a final flag, `tool` started/completed events and recoverable `notice` messages. Stop playback on `interrupted`. Send plain `stop` to end. Conversational sessions allow up to 240 seconds, 30 typed messages and 12 tool calls.

- Buyer tools emit `catalogue` for preliminary matches from both sources. Mark marketplace matches with `marketplace: true` and keep their evidence count at zero. A full search emits `search_started` with the requirement and run ID for the event stream. `search_result` contains the same proposal as `/execute`, plus the requirement and summary. `review_offer` opens review for an eligible offer in the latest result. Each new search creates a separate saved request and run.
- The supplier tool `fill_listing` emits `supplier_draft` with validated fields, missing keys and a summary. The form accepts price in major units and converts it for submission. The tool cannot save, publish, list or hide an offer.

Neither conversation can approve, send or reserve. Use the authenticated review and confirmation routes for an unsent quote draft.

## Shared value rules

Use integer minor currency units: ₹42 is `price_minor: 4200`, with `currency: INR` and a price unit. Quantities are decimal strings plus explicit units; convert with decimal arithmetic on the server. Do not let a model do money or stock arithmetic. Missing freight/tax is unknown, not zero.

Supplier observations, receipt time, publication time, expiry, source IDs and revisions travel with an offer. Published revisions are immutable. A requirement change increments its version. A stock change invalidates dependent proposals. Approval binds the exact proposal hash and all relevant versions and expires after five minutes in the first implementation.

Add a contract test when changing an interface shape. This folder governs the implementation contract.
