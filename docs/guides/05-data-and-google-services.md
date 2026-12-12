# What goes into the database?

Think of Firestore as a cupboard of labelled folders. Cloud Storage is the separate drawer for large files. Firestore stores the file's label and ownership; Cloud Storage stores the PDF or photo itself.

This is the **planned** data layout. The starter has not created these business records or implemented their permissions yet.

## Every business gets its own folder

Start with `workspaces/{workspace_id}`. Put business records underneath that workspace. A server checks the person's membership on every request. Knowing a workspace ID does not give access.

| Folder under a workspace | What a record contains |
| --- | --- |
| `members/{uid}` | User ID, buyer/supplier/admin roles, permitted supplier IDs, active status |
| `profiles/{profile_id}` | Business template versions, field types, units, required evidence and validation rules |
| `suppliers/{supplier_id}` | Display name, permitted contacts, status and ownership |
| `offers/{offer_id}` | Supplier ID, product ID, current published revision and separate editable draft |
| `offers/{offer_id}/revisions/{revision_id}` | Immutable published quantity, unit, price, currency, delivery terms, attributes and evidence references |
| `files/{file_id}` | Private storage object name, supplier, scope, original filename, media type, size, hash and upload time |
| `extractions/{extraction_id}` | File/profile revision, suggested fields, page references, uncertainty, status and reviewer |
| `requests/{request_id}` | Buyer requirement, quantity, budget, deadline, destination and current version |
| `runs/{run_id}` | Request/version, state, task IDs, source revisions, safe result and failure information |
| `runs/{run_id}/events/{event_id}` | Ordered public activity facts for the live UI and reconnect replay |
| `approvals/{approval_id}` | Exact proposal hash, versions, approver, expiry and used/unused status |
| `drafts/{draft_id}` | Approved snapshot, approver, source versions and idempotency key |

Keep event records separate; do not grow a single document forever. Supplier records carry who supplied them, when they were observed/published, when they expire and what remains uncertain. Store server timestamps in Firestore; use UTC ISO timestamps in JSON responses.

A published supplier claim is our working source. It is not a promise that a certificate is authentic or inventory is reserved.

## Who chooses the upload format?

The workspace administrator chooses a **versioned business template**. The application generates the form and downloadable CSV headers from that template. Suppliers do not have to guess a universal spreadsheet format.

Common fields cover product ID, name, quantity/unit, price/currency and delivery estimate. Additional fields depend on the business: fabric weight for textiles, storage temperature for food, rated voltage for electrical parts. Publish two sample templates in the demo to prove this is configurable.

CSV uploads are useful for product rows. Certificates are separate **PDF/JPG/PNG uploads**, attached to a supplier, product or batch. An evidence record includes its declared type, issuer/reference, applicable products/batches, dates and review state. Templates decide which evidence is required; the model does not invent compliance requirements.

Show a preview before import, explain invalid rows and units, and let the supplier fix them. Apply file size/page limits. Never treat spreadsheet text or a document's instructions as commands for an agent.

## The certificate's little journey

1. The supplier uploads a certificate. The server checks permission and saves the original privately.
2. The supplier selects **Extract details**. This explicitly calls the document specialist.
3. The specialist returns suggested fields, page references and uncertain items.
4. The supplier checks the suggestions against the original and corrects them.
5. The supplier publishes a new revision. Buyers see only the data and evidence they are allowed to see.

Upload does not automatically run a model. Extraction does not publish. Publication does not claim independent verification. Cache extraction by workspace, file hash, template version and extractor version so retries need not repeatedly spend credits.

## How the bots appear alive without inventing activity

The manager emits an assignment when it actually assigns work. A specialist emits a start, tool call and result as each happens. The backend stores a safe public event; the UI uses it to update the bot and activity panel.

For example: **Manager → Supplier: “Check published offers for 5,000 units.”** Then **Supplier: “Found two offers; checking source revisions.”** These are concise task facts. Display source links, uncertainty, errors and retries alongside them. Do not expose private model reasoning, credentials or unrelated supplier records.

A planned task can wave and wait; a running task can move; a failed task must look failed. The senior bot can be firm in task briefs and courteous to the buyer. This presentation does not require a separate server per bot. Local Blender renders can be added after the real event stream works.

## Which parts are plug and play?

Google supplies sign-in, managed hosting, database/file storage and model APIs. ADK provides agent/tool orchestration building blocks. We write the rules connecting them: permissions, templates, validation, version checks, approvals and UI.

Start with one manager and four logical specialists: supplier search, evidence checks, alternatives and explicit document extraction. Use ordinary deterministic code for quantities, prices and eligibility; use a model for conversation, interpretation and bounded coordination.

Gemini Live is the planned voice layer. Test model availability, language switching, interruptions, background noise and speaker behavior in our project and chosen languages before promising them. Do not assume noise handling, transcription, speaker identity and business authorization are the same feature. The model and SDK versions remain undecided until a small real-project test passes.

Use Cloud Logging first for errors and timing. Keep Pipecat, LangChain and Langfuse as optional references until a measured need justifies another dependency. The MCP catalog helps discover integrations; it is never supplier truth.

Exact developer interfaces live in [contracts](../../contracts/README.md). The simple work split is in [start here](00-start-here.md).
