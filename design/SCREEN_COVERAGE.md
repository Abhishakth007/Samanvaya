# Screen coverage and acceptance

Design coverage only. All rows describe reference behavior, not implemented application features. Production integration follows the [runtime contracts](../contracts/README.md); design-only fixtures and broader screen coverage do not determine release scope.

| Function | Screen/state | Observable acceptance |
|---|---|---|
| Sign-in, tenant/role membership | S01 signed-out/denied/expired | Server membership binds tenant; supplier cannot browse other suppliers; switch clears prior workspace state. |
| Domain configuration and access | S12 edit/version/denied | Required fields, units, evidence and membership save explicitly with version; language/timezone/motion editable. |
| Form/CSV catalogue | S02–03 empty/mapping/errors/preview | Show profile version, units/currency/precision; valid subset confirmed, bad rows remain draft. |
| Multiple domain templates | S03 textile/food/machinery/custom | Fields and evidence change through profile config; no textile-only core assumptions. |
| Certificate attachment and reuse | S04 uploaded/invalid/denied | PDF/JPG/PNG links company/product/batch; one file can cover multiple products; original stays private. |
| Dedicated extraction invocation | S05 queued/working/cached/failed | Only explicit extract_document(file_id, profile_version) starts document agent; ownership and file checks precede job ID. |
| Extraction review/manual fallback | S05 unreadable/uncertain/review | Issuer/ID/scope/dates/page refs visible; supplier corrections preserve original; no invented missing field. |
| Supplier publication | S02/S05 draft/supplier confirmed | Separate publish after review creates immutable revision; unpublished extraction never affects search. |
| Evidence authenticity | S09 uploaded/extracted/confirmed/verified | Independent verification requires distinct evidence; extraction alone never verifies authenticity. |
| Freshness and provenance | S08–09 current/stale/unknown | Tenant, supplier, source revision, received/observed dates, expiry and uncertainty stay inspectable. |
| Voice, multilingual/text fallback | S06 all voice statuses | Capture status truthful; typed input remains available; transcript correction handles numbers/units. |
| Requirement clarification | S06 incomplete/confirmed/corrected | Budget basis, mandatory certificate, delivery vs location and absolute deadline/timezone are explicit. |
| Interruption/versioning | S06 interrupted; S07 superseded | Clear playback; changed requirement increments version; late results cannot replace current cards. |
| Manager dispatch | S07 planned/active | Only task_started activates role; manager remains speaking voice; task brief and parent visible. |
| Specialist execution/progress | S07 queued/running/needs_information/failed | Four specialists have bounded tasks, measured progress and real tool IDs; no fabricated percent. |
| Tool detail/report/handoff | S07 detail/report | Filtered args, evidence refs and recipient visible; no private reasoning or hidden prompts. |
| Deterministic comparison | S08 match/blocked/partial | Quantity, units, currency, price, required evidence and deadlines checked; missing mandatory evidence blocks eligibility. |
| Unknown cost/stale stock | S08 provisional | Unknown freight never becomes zero; old stock prompts reconfirmation. |
| No match vs outage | S08 no_match/unavailable | Successful empty lookup differs from tool failure; actionable retry does not invent offers. |
| Alternatives/substitution | S07 dispatch; S08 proposal; S10 review | Explain shortage and changed terms; buyer explicitly approves exact alternative before draft inclusion. |
| Stock publication invalidation | S02 changed; S08 outdated; S10 invalidated | 6,000 → 3,000 units invalidates old result/approval; new report shows 2,000-unit shortage against a 5,000-unit request. |
| Approval and version race | S10 pending/checking/expired/invalidated | Authenticated explicit action binds payload/requirement/all source versions/expiry; stale approval cannot create draft. |
| Idempotent draft outcome | S11 created/failed/retry/stale | One draft per key, labelled not sent; retry returns same ID; no order/reservation claims. |
| History and reconnect | S07/S11 reconnect/replay/offline | Deduplicate IDs, repair gaps, restore state; no repeat audio, animations or consequential actions. |
| Accessibility/responsive | All screens | Keyboard, focus, labels, 44px targets, contrast, 320px reflow, 200% zoom and reduced motion checked during UI implementation. |
| Honest demo/runtime status | All screens | Simulated fixtures, recorded evidence and authenticated live activity labelled distinctly; no deployment claims. |

## Figma mapping

Native screen IDs reported in `FIGMA.md`; these identify design coverage, not verified application behavior. S01 authentication/membership and S12 access administration remain specified states without dedicated Figma frames. The HTML prototype is being implemented separately; this handoff does not claim its interactions work.

| Figma screen / node | Handoff screens |
|---|---|
| Buyer and visible agent team — 4:203 | S06–07 |
| Comparison and evidence — 4:309 | S08–09 |
| Stock change and alternatives — 4:375 | S07–08, S10 invalidation |
| Buyer approval review — 4:460 | S10 |
| Supplier catalogue and uploads — 4:501 | S02–04 |
| Document extraction review — 4:562 | S04–05 |
| Business templates — 4:609 | S03, S12 profile configuration |
| Recovery states and history — 4:655 | S06–07, S11 recovery |
| Mobile buyer — 4:706 | S06–10 responsive |
| Draft confirmation — 6:83 | S11 |

## Fixture trace

Certificate extraction and supplier review → Kaveri publishes 6,000 cotton tote bags at ₹42/unit → Nila publishes 8,000 at ₹45/unit → buyer requests 5,000 units → manager dispatch/tool calls/report/handoff → approved Kaveri draft → Kaveri stock changes to 3,000 → invalidated approval and stale draft → partial report (2,000-unit shortage) → Nila alternative → fresh explicit approval → new unsent Nila draft for 5,000 units.

The request remains 5,000 units. This contract fixture deliberately exercises an additional missing-evidence case: Nila has enough reported stock but lacks the mandatory certificate; its eligibility stays blocked pending evidence. The second RFQ draft asks for that evidence and discloses unknown freight/tax. It does not purchase, reserve or claim confirmed fulfillment. The main visual demo instead gives Nila supplier-provided evidence and puts the missing-evidence case on Loom & Field. These are separate example runs, not one shared dataset. Metres remain valid in other textile profiles.

Authentication, rejection states, expired approvals, concurrency and actual services require implementation tests. Schema validation verifies structure; semantic checks additionally verify sequence, task/call pairing, source references, quantities and approval bindings.

## Checks completed for this handoff

12 December 2026, local validation using Python and jsonschema 4.25.1, Draft 2020-12, with an explicit timezone-aware date-time checker:

- All three JSON files parse; schema self-validation and all 61 example events pass across a contract of 23 event types.
- Eleven negative cases reject extra/private fields, invalid timestamps/sequences/statuses, malformed extraction arguments, raw tool output, purchase actions, bad hashes, sent drafts and verification without evidence.
- Semantic checks pass: unique ordered IDs, tenant/run consistency, parent tasks, seven matched tool calls, evidence references, stock/shortage arithmetic, approval hashes/versions/expiry and two correctly bound drafts. The first approval becomes invalid after stock changes.
- All six required palette values match. Six approved text/background pairs pass AA; lowest contrast is 6.42:1.

These checks validate artifacts and fixture consistency. They do not test production authentication, concurrent transactions, runtime UI accessibility, model calls or deployment.
