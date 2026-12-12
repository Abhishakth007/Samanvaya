# Developer A: build the screens and product backend

You are DevA. You build what people see **and** the server code that checks permissions and saves business data.
DevB builds agents, document extraction, voice and deployment. Work in one repo: `Abhishakth007/Samanvaya`.

Build text buying first, supplier input next, then voice. Keep the screens simple. The previous UI design is not approved.
Use one web app with `/buyer`, `/supplier` and `/admin`. Deploy it with FastAPI in one Cloud Run image and service.

Read the [product direction](../../SAMANVAYA_PRODUCT_DIRECTION.md) and [architecture](../../GOOGLE_HACKATHON_ARCHITECTURE.md).
Follow the [API contract](../../contracts/README.md), [Python interfaces](../../apps/api/src/samanvaya/product/ports.py) and [event schema](../../contracts/event.schema.json). These define the exact shapes; this guide explains your work.

## Who edits what

| Owner | Files | Work |
| --- | --- | --- |
| A | `apps/web/**` | All screens, browser code and web tests. Includes its `package.json` and `package-lock.json`. |
| A | `apps/api/src/samanvaya/product/**` | Product APIs, sign-in checks, memberships, business rules, stored records and the tool gateway. |
| A | `apps/api/src/samanvaya/main.py` | Connect the modules and serve built web files. Keep business logic elsewhere. |
| A | `apps/api/tests/product/**` | Product tests. |
| A; both review | `contracts/**` and shared `product/ports.py` interfaces | Keep both developers using the same agreement. |
| B | `apps/api/src/samanvaya/intelligence/**`, `apps/api/tests/intelligence/**` | Agents, extraction, voice and their tests. |
| B | `infra/**`, `.github/**` | Packaging, cloud setup, deployment and automatic checks. |
| B; coordinate with A | `apps/api/pyproject.toml`, `apps/api/uv.lock` | Shared Python dependencies. Ask B for changes. |

The starting contracts are included. Coordinate with B before changing their files to solve a shared problem.
Keep `vendor/` read-only. A owns product decisions; B's agents return proposals and draft fields.

## Start locally

Open three PowerShell terminals. Use these commands after the scaffold handoff.

**Terminal 1 — browser app**
```powershell
Set-Location D:/Google_Hackathon/apps/web
npm ci
npm run dev
```
Open `http://127.0.0.1:5173`. Vite forwards `/api` and `/ws` to `127.0.0.1:8080`, including WebSockets.

**Terminal 2 — backend**
```powershell
Set-Location D:/Google_Hackathon/apps/api
uv sync --frozen
uv run --frozen uvicorn samanvaya.main:app --host 127.0.0.1 --port 8080 --reload
```
`uv` installs and runs Python tools. `--frozen` keeps the agreed lockfile unchanged.

**Terminal 3 — checks**
```powershell
Set-Location D:/Google_Hackathon/apps/web
npm test
npm run build
Set-Location D:/Google_Hackathon/apps/api
uv run --frozen pytest tests/product
```

Only `GET /healthz` and `GET /api/v1/ping` work as health checks. Scaffold `GET /api/v1/me` returns **501: not implemented**.
All product APIs are future work. Do not turn unfinished sign-in into a fake success.
Project `samanvaya-517504` and credits are confirmed. Read [setup status](SETUP_STATUS.md) for the actual cloud state; B maintains deployment.

## Your ten small chunks

Paths below sit inside your owned folders. Reuse the scaffold's existing layout where possible.
A workspace means one business's private data area. Supplier information is the working source of truth, with its source, date and uncertainty.

### A1. Connect the app
**Work in:** `apps/web/src/app/`, `apps/web/src/components/` and `apps/api/src/samanvaya/main.py`.

**Do:** Open all three role pages. Check the Vite proxy using `/api/v1/ping`. Keep the layout readable.
**Visible outcome:** The browser reaches the backend and shows a clear error if it stops.

**Done / handoff:** Web checks pass. Agree with B where built web files go in the image. Keep `main.py` small.

### A2. Add real sign-in and permissions
**Work in:** `apps/web/src/auth/`, `apps/web/src/api/` and `apps/api/src/samanvaya/product/auth/`.

**Do:** Use Firebase browser sign-in. Send its ID token in the Authorization header. Verify it on the server, load memberships and implement `/api/v1/me`.
**Visible outcome:** People see their allowed workspaces and role pages. Clear old data when they switch workspace or sign out.

**Done / handoff:** Server checks reject unauthorized workspaces and supplier records. Hiding a page is not permission enforcement. Give A3 the trusted `RequestContext`; introduce the contract's error format.

### A3. Store facts and give B safe tools
**Work in:** `apps/api/src/samanvaya/product/domain/`, `repositories/`, `gateway/` and `apps/api/tests/product/`.

**Do:** Save workspace-owned supplier facts and revisions using an initial versioned template. Implement `ToolGateway` exactly as [ports.py](../../apps/api/src/samanvaya/product/ports.py) defines it. A9 adds the template administration UI.
**Visible outcome:** Product code can find permitted offers and evidence. Each result retains its source and freshness.

**Done / handoff:** Check tenant isolation and quantity/money rules. Give B the gateway and trusted context. B gets no direct Firestore or purchase writes. Verify real storage after B sets it up.

### A4. Build a text buyer request
**Work in:** `apps/web/src/features/buyer/` and `apps/api/src/samanvaya/product/requests/`, `runs/`.

**Do:** Save the buyer's requirements and version. Create a planned run, open its event stream, then call execute. A5 provides the stream.
**Visible outcome:** The buyer sees confirmed quantities, units, budget and dates, then a sourcing result.

**Done / handoff:** Await B's service within the active request, bounded to **60 seconds**. Persist failure/aborted states and offer explicit retry. No abandoned `BackgroundTasks`. Old results cannot replace corrected requirements.

### A5. Show real agent activity
**Work in:** `apps/web/src/features/activity/` and `apps/api/src/samanvaya/product/events/`.

**Do:** Accept B's public event drafts, add server-owned fields and store them before streaming. Read authenticated SSE with browser `fetch`; SSE means server-sent updates.
**Visible outcome:** A timeline shows the manager and four specialists: supplier, evidence, alternatives and documents. Show public task facts, never private reasoning.

**Done / handoff:** Follow the contract's `GET /runs/{id}/events?after=...` replay rules. Reconnect without duplicate work. Finish A4–A5 together with B's real sourcing service.

### A6. Confirm approval and save one draft
**Work in:** `apps/web/src/features/approvals/` and `apps/api/src/samanvaya/product/approvals/`, `drafts/`.

**Do:** Show evidence, gaps and the exact proposed RFQ, meaning request for quotation. Create a review via `POST /approvals`; only an explicit buyer click calls `/approvals/{id}/confirm`.
**Visible outcome:** The buyer reviews the proposal and gets one saved draft. Nothing is sent or reserved.

**Done / handoff:** In one transaction, check permissions, proposal hash, five-minute expiry and current versions, then save confirmation and draft. A retry must not create another draft.

**Milestone 1:** A1–A6 work with real product storage and B's sourcing service. A supplies authorized demo records through product code. The text buyer journey works before supplier screens or voice.

### A7. Add supplier forms and publication
**Work in:** `apps/web/src/features/supplier/` and `apps/api/src/samanvaya/product/catalogue/`.

**Do:** Add a form and CSV preview. CSV is a spreadsheet exchange format. Save drafts, validate fields, then publish only after supplier review.
**Visible outcome:** Suppliers update their permitted records. Published revisions keep the source and dates; they are not overwritten.

**Done / handoff:** Reject stale edits. Show 6,000 tote units becoming 3,000 for a buyer who needs 5,000. Mark old recommendations and approvals stale. Give A8 the supplier/product/batch links.

### A8. Add certificates and review extraction
**Work in:** `apps/web/src/features/documents/` and `apps/api/src/samanvaya/product/files/`, `extractions/`.

**Do:** Upload private PDF/JPG/PNG files and return authorized bytes through the API. On explicit extraction, await B for at most 60 seconds and persist its draft before returning.
**Visible outcome:** The supplier sees suggested fields, page references and uncertainty, then reviews or corrects them before publication.

**Done / handoff:** Upload alone starts no extraction. Failed work is recorded and can be retried explicitly. Extraction never proves authenticity or silently publishes facts. Connect B's real extractor.

### A9. Make fields fit different businesses
**Work in:** `apps/web/src/features/admin/`, `features/supplier/` and `apps/api/src/samanvaya/product/profiles/`.

**Do:** Agree on the profile API first; version 1 does not define it yet. A profile is a versioned set of fields, units and evidence rules chosen by the workspace administrator.
**Visible outcome:** One complete demo profile and a small second-domain example use the same app.

**Done / handoff:** Only authorized admins change profiles. Suggestions cannot silently change requirements. Finish the supplier upload, review and stock-change journey.

**Milestone 2:** A7–A9 work with real storage and B's extraction service. Supplier facts remain authoritative. Textiles and food are examples, not product limits.

### A10. Connect voice and check deployment
**Work in:** `apps/web/src/features/voice/`, product authorization/run code and `apps/api/src/samanvaya/main.py`.

**Do:** Agree on B's live-router signature, then mount it with A's authorization callback and gateway. Use future `/ws/v1/live` with first-frame token auth, a short timeout and an Origin allowlist.
**Visible outcome:** The buyer can speak, interrupt and correct requirements, while text remains available. Reconnect restores saved business state.

**Done / handoff:** No Gemini session before membership succeeds. No tokens in URLs or browser secrets. Stop microphone/playback on exit. With B, check a real voice run and direct role-page visits in the one deployed service.

**Milestone 3:** Text, suppliers and voice work together. Speech alone never approves an action. Polish the UI after these journeys work.

## Work together each day

- Use a small branch such as `codex/product-a6-approvals`. Edit only your owned files.
- For interface changes, both review and add contract tests. A updates contracts; B updates shared Python dependencies.
- Run the relevant web/product checks above. Open a small draft PR with the visible outcome and what B needs next.
- Keep browser samples in `apps/web/src/mocks/fixtures/` and test doubles in `apps/api/tests/product/`. Label samples “Local sample data”; never silently substitute them for a failed API.
- Report real integrations separately from fixture checks. Do not claim cloud setup or an agent run happened until verified.
