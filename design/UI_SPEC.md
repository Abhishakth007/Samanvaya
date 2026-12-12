# Samanvaya UI handoff

Design contract, 12 December 2026. These files specify behavior; they do not claim implementation, authentication, model execution or deployment. Demo fixtures must be labelled **Simulated demo**. Captured runs use **Recorded run**; use **Live** only for a connected, authenticated backend.

Suppliers publish their information. The manager asks specialists to check it. Buyers see the evidence and approve an exact draft; nothing is sent or ordered. If stock changes, the old result and approval become outdated.

Included here: design specifications, tokens, prototype schema and simulated examples. Figma locations are in `SCREEN_COVERAGE.md`; prototype checks are documented in `REVIEW.md`. Backend services and production integration remain planned. These are exploratory references: the [runtime contracts](../contracts/README.md) and [Python ports](../apps/api/src/samanvaya/product/ports.py) take precedence over design-only API examples and event fixtures.

## Layout and visual language

Use cream canvas, pine text, teal actions, mint agent stage and brass manager accent from `tokens.json`. Desktop buyer workspace: conversation + requirements, agent stage + activity, comparison + evidence. Below 960px use one column with Requirements / Activity / Offers tabs; keep status and approval reachable. Below 640px replace the stage with a compact agent rail and chronological list.

Follow `ART_DIRECTION.md` for spacing and motion; `REFERENCE_ANALYSIS.md` refines the characters to smooth satin toy robots, rounded rectangular helmets, dark inset screens and rectangular eyes. Keep five role colors and manager collar. Portraits are decorative beside named roles. No UI or Blender implementation is included here.

## Screens and states

| ID / screen | Contents and behavior |
|---|---|
| S01 Workspace | Sign-in, workspace membership, role and tenant name; loading, signed-out, expired-session, denied, offline. Server resolves tenant from membership. Supplier sees only their permitted records. Switching workspace clears prior documents, audio, events and cached results. |
| S02 Catalogue | Supplier-owned offers; template/version, draft/published badge, observation and expiry dates. Empty, valid, missing-field, stale, unpublished edits. Form or CSV entry; explicit units, precision, currency and price basis. |
| S03 Template and import | Administrator-approved profile/version; sample fields, CSV preview, column mapping, row errors and valid-row count. Supplier confirms exactly which valid rows publish; invalid rows stay drafts. Template changes require administrator confirmation and a new version. |
| S04 Evidence | Attach PDF/JPG/PNG to company, product or batch; allow one certificate to cover several products. Check access, type and configured size/page limits. Uploaded / queued / extracting / unreadable / failed / review / supplier confirmed. Private original viewer and page references; no public file URL. |
| S05 Extraction review | Explicit Extract button invokes `extract_document(file_id, profile_version)`, exactly two arguments. Backend checks ownership/type/size and returns a job ID; only this tool invokes the document agent. Display issuer, certificate ID, covered product/batch, dates, confidence/uncertainty and source page. Missing values stay unknown. Correct or manually enter unreadable fields while retaining original evidence. Save review, then separately publish. |
| S06 Buyer request | Empty prompt, microphone and text entry, transcript and editable requirement card. Show quantity/unit, mandatory vs preferred attributes, budget/currency/tax/freight basis, destination and absolute deadline/timezone. Clarify location vs delivery, certificate scope and unknown landed cost. Confirm changes; increment requirement version and supersede old work. |
| S07 Agent activity | Manager dispatch, specialist queue/start/progress, tool call, handoff, report and completion. Roles: manager, supplier, evidence, alternatives, documents. Task detail shows public brief, parent task, deadline, filtered arguments, source versions and concise report. No percentage without measured progress; no private reasoning, hidden prompts or fabricated animation. Manager is the only speaking agent. |
| S08 Comparison | Match, partial, blocked, provisional/stale, no-match and unavailable. Explain quantity, price, units, mandatory evidence and delivery checks without invented scores. Show supplier-reported quantity, base price and unknown freight separately. Each card links exact source revisions and evidence in S09. Alternatives describe proposed changes and require buyer approval before inclusion in an approved draft. |
| S09 Source viewer | Supplier identity, owning workspace, received/observed/published timestamps, expiry, revision, uncertainty, coverage and authorized original. Distinguish uploaded, extracted, supplier confirmed and independently verified; the last needs separate verification evidence. Denied, missing, expired and unreadable states never expose private filenames or links. |
| S10 Approval review | Exact supplier, specification, quantity, draft text, unresolved terms and any substitution. CTA **Approve and create draft RFQ**. Show requirement/source versions and approval expiry. Pending, declined, checking versions, expired, invalidated, creation failed and created. Transcript or silence is never approval. |
| S11 Draft and history | **Draft created — not sent** with draft ID, approved content and source versions. Retry returns the same draft via idempotency key. History restores saved requirements, tasks, evidence and approval outcome. Stale historical drafts stay visibly stale; no reservation, order or sent badge. |
| S12 Administration | Versioned domain fields, allowed units, mandatory evidence and upload mappings; workspace membership and supplier scope; language/timezone and motion preferences. Explicit save, validation and access-denied states. No silent agent edits to requirements or templates. |

## Configurable templates

Common fields: product/category, quantity + unit + precision, integer price in minor currency units, currency, price basis, location/service area, supplier/source, observed/received dates and expiry if supplied. Separate required constraints from preferences. Never infer a missing value.

| Starter profile | Example configured fields | Evidence examples |
|---|---|---|
| Textiles v1 | Composition, GSM, width, metres, batch | Buyer-required organic certificate and applicable product/batch |
| Food v1 | Ingredients, allergens, shelf life, storage, kilograms | Buyer-required food certificate and batch/expiry |
| Machinery v1 | Model, capacity + unit, warranty, pieces | Buyer-required conformity or warranty attachment |
| Custom | Administrator chooses fields, units and evidence | Workspace-defined scope and validity rules |

These examples are not legal requirements. Keep core screens independent of domain names. Supplier mapping and extraction use the selected profile version; changing it requires a new review. Extraction cache key: file hash + profile version + extractor version. Normal supplier lookup never triggers extraction. Unpublished corrections cannot change published truth.

## Voice and recovery

Voice states: idle, connecting, listening, processing, speaking, interrupted, muted, permission_denied, reconnecting, unavailable, closed. Always expose typed input and transcript correction. Label listening only while capture is active; show mute and stop controls. Barge-in clears queued playback immediately. A requirement correction also supersedes affected tasks; an audio interruption alone does not change business facts. Close audio on exit/inactivity.

On reconnect, show connection status, restore authoritative business state and resume from the last sequence. Do not restart successful actions or replay speech/animations. Distinguish tool failure (**Supplier check unavailable — retry**) from a successful empty lookup (**No matching offers**).

## Stock and approval boundary

Required story: Kaveri publishes 6,000 cotton tote bags at ₹42/unit → buyer requests 5,000 units with a ₹45/unit base-price limit → quantity fits → buyer reviews draft → Kaveri publishes 3,000 units. Nila reports 8,000 units at ₹45/unit as an alternative. Mark dependent comparisons outdated immediately and disable approval. Invalidate pending/granted approval for the old revision; preserve its audit record. Manager rechecks, reports partial 3,000 units / shortage 2,000 units and may dispatch alternatives. Do not silently lower the request or approve a substitution. The fixture proposes a new 5,000-unit draft to Nila; its missing mandatory certificate blocks confirmed eligibility. A buyer may explicitly approve an unsent RFQ asking for that evidence, with unknown freight/tax disclosed. This does not approve supplier eligibility, purchase or substitution execution.

A fresh proposal needs fresh explicit buyer approval. Backend atomically checks authenticated buyer, expiry, payload hash, requirement version and every source/evidence revision before recording approval and creating a single draft using an idempotency key. Disable repeat clicks while checking. A race or changed version returns invalidated, never success. The fixture splits these persisted outcomes into ordered UI events; it does not imply approval and draft writes are separate transactions. Already-created drafts remain historical records and become stale when relevant facts change.

Hash contract: SHA-256 of UTF-8 JSON containing `binding` (all approval binding fields except `payload_hash`) and `proposal` (the exact draft text), with recursively sorted object keys, no whitespace separators and unescaped Unicode. Arrays retain their order. The fixture hashes follow this contract. Any edit needs a new proposal and approval.

Sending, reserving, purchasing or accepting a substitution outside the reviewed draft needs a separate explicit approval and a real connector. This prototype ends at saved draft RFQ; it sends nothing.

## Public event contract

`events.schema.json` validates one event; `demo-events.json` is an ordered array of simulated events. Version 1 uses closed objects and typed payloads. Validate each array item with Draft 2020-12 and enabled date-time format assertions; some validators ignore formats without an explicit checker. The backend projects an allowlisted public event after permission checks; never stream raw model messages, arbitrary tool output, credentials or signed file URLs. Free text is for concise public facts only and must be filtered before emission; JSON Schema cannot detect secrets or reasoning in text.

Every event has event/run/task/parent IDs, tenant, sequence, UTC timestamp, agent, status, requirement version and source versions. Supplier ingestion uses requirement version 0. Sequence is strictly increasing per tenant/run, not per task. IDs are opaque; source revision IDs are immutable. Parent can be null only for root tasks. Event envelope source versions describe the exact snapshot read or written. Empty versions mean no source read yet.

Reducer rules: deduplicate event ID; buffer sequence gaps and request replay; replace from an authorized snapshot if history expired. Never display another tenant's event. Old-requirement reports remain history and cannot overwrite the current result. Superseded tasks cannot become active from late events. A report is evidence, not authorization. A stock event invalidates dependents even when received after an approval event; a valid new draft requires the transaction check above.

Task dispatch creates a planned node; task_started alone activates it. Tool starts and completions pair by call ID and tool name. Reports reference permitted source pages/revisions. Handoffs name source/destination tasks. Progress gives completed/total measured items. Queue timing, active edges and elapsed times derive from recorded timestamps. No “deployed” label for invoked agents. Proposed lookup/check/alternative tool names in this contract are UI integration contracts, not claims that backend APIs exist.

## Accessibility and motion

Use token-approved text/background pairs at WCAG AA (4.5:1 normal text, 3:1 large text); focus and meaningful control boundaries need 3:1. Decorative border is too light for a sole input boundary; use teal control borders. Pine text works on mint/brass; never use brass or mint as text on cream. Status uses a label and icon, never color alone.

Use semantic headings/forms/tables, associated error text, 44px targets, visible focus and keyboard-accessible activity details. Trap focus only in modal dialogs and return it to the opener. Announce concise task/stock changes politely; announce approval invalidation assertively once. Do not announce every audio frame or duplicate replay. Support 200% zoom, 320px reflow, text scaling and no hover-only controls.

Motion is event-driven: start rises 8px once; working breathes subtly; handoff pulses once; complete nods once; failed/superseded/approval-pending rests. Provide Pause motion without pausing work. Reduced motion removes translation, bobbing and looping; use immediate text changes or <=100ms opacity. Never flash; do not animate historical replay.
