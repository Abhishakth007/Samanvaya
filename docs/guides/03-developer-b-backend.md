# Developer B: agents and cloud

You are Dev B. The user is Dev A. A builds the screens and product backend. You build the intelligence and cloud setup. Start with text, then add voice.

Supplier-published information is the source of truth. Keep its source, version, dates and uncertainty. Tote bags are our demo, not a limit on the product.

Read the [product direction](../../SAMANVAYA_PRODUCT_DIRECTION.md). Use the [shared contract](../../contracts/README.md) and [Python ports](../../apps/api/src/samanvaya/product/ports.py) for exact signatures and fields. Do not copy or invent another contract.

## Who owns what

| Area | Owner |
|---|---|
| `apps/web/` | A: screens, sign-in and browser audio. |
| `apps/api/src/samanvaya/product/` | A: auth, memberships, Firestore records, catalogues, uploads, requests, versions, approvals and drafts. |
| `apps/api/src/samanvaya/main.py` | A: connects everything; owns integration. |
| `apps/api/src/samanvaya/intelligence/` | B: agents, extraction, voice and model adapters. |
| `apps/api/tests/product/` / `tests/intelligence/` | A owns product tests; B owns intelligence tests. Both are under `apps/api/`. |
| `contracts/` and `product/ports.py` | A owns; both review changes. |
| Root `Dockerfile`, `infra/`, `.github/` | B: build, cloud setup, deployment and CI. |
| `apps/api/pyproject.toml` and `uv.lock` | Shared: B coordinates one dependency-edit slot with A. |

One image serves React and FastAPI on one Cloud Run service. Use Firebase Auth, Firestore, private Cloud Storage, Vertex Gemini Live, ADK and Cloud Logging. No VMs, Kubernetes, Redis, SQL or separate agent services.

## The connection to A

A checks the user and injects an authorized `RequestContext` and `ToolGateway`. Your agents use that gateway to search offers, read evidence/documents and emit events. No direct Firestore or private Storage access from intelligence code.

The model cannot choose the user, workspace, roles or supplier permissions. Local fake identities stay in tests and must never be accepted in cloud use.

B implements `AgentService`: sourcing returns a `SourcingProposal`; explicit extraction returns an `ExtractionDraft`. A saves records, checks versions and handles approvals. B never writes an approval, publishes supplier facts or commits a purchase.

## Run locally

Use Python **3.12**; the local tested version is **3.12.13**. From `D:\Google_Hackathon\apps\api`:

```powershell
uv sync --frozen
uv run pytest
uv run uvicorn samanvaya.main:app --app-dir src --reload --port 8080
```

The last command runs A's app. For only your tests, use `uv run pytest tests/intelligence` once that folder exists. Keep dependency changes and `uv.lock` together.

The starter has working health and ping routes. `/api/v1/me` returns 501 until A adds real authentication. The cloud starter is entirely private through Cloud Run IAM, including its page, static files and health check. Ping is a diagnostic; it is not proof of product authentication.

## B1 — Start without waiting for A

**Files:** proposed `intelligence/service.py`, `tests/intelligence/fakes.py`.

Implement the existing ports with a fake gateway and fake model adapter. Return fixed offers and documents, and record emitted events. Tests need no sign-in, database or paid model calls.

**See it work:** a typed request returns a proposal using fake data.

**Give A:** an importable service and one example input/output. Python module paths in these chunks are under `apps/api/src/samanvaya/`; tests are under `apps/api/`.

## B2 — Make the numbers reliable

**Files:** proposed `intelligence/decisions.py`, `intelligence/proposals.py`.

Use Python for stock and price checks. Money uses integer minor units; quantities use decimal strings and decimal arithmetic. No AI arithmetic. Unknown freight stays unknown. Missing required evidence blocks a confirmed match.

Keep source and requirement versions in the proposal. A checks them again before saving or approving. Use template fields so another business domain works too.

**See it work:** 3,000 units cannot fully meet 5,000. A failed lookup is an error, not “no suppliers.”

**Give A:** a proposal with candidate IDs, public summary and unresolved fields, matching the ports.

## B3 — Add the manager and specialists

**Files:** proposed `intelligence/agents/` and `intelligence/adapters/gemini.py`.

Use ADK for one manager and four specialists: supplier, evidence, alternatives and documents. The manager delegates and speaks; specialists return reports. All use the injected gateway and bounded tools.

Keep model names configurable. Test actual project access, then pin working SDK versions and any reused sample commit. Do not trust release names copied from old plans.

**See it work:** the supplier role finds offers; evidence checks them; alternatives handles a shortage. Ordinary search never starts document extraction.

**Give A:** the same service interface, now backed by real agent execution.

## B4 — Show work that actually happened

**File:** proposed `intelligence/events.py`.

Await `gateway.emit_event` with an `EventDraft` matching the [event schema](../../contracts/event.schema.json). A adds `v`, `event_id`, `seq`, `workspace_id` and the server timestamp, then saves before streaming. B does not stamp those fields.

Bind events to the server-verified `run_id` keyword argument passed to `run_sourcing`. Do not take it from model output or a global variable. “Planned” means assigned; “started” means executing. Send public facts, never private reasoning, hidden prompts or unauthorized content.

**See it work:** the activity display matches real calls and reports. Replayed events do not repeat actions.

**Give A:** captured event drafts for the activity panel. Use `documents` as the document agent's public name.

## B5 — Extract only when asked

**Files:** proposed `intelligence/extraction.py`, `intelligence/adapters/documents.py`.

Only the explicit `extract_document(file_id, profile_version)` tool starts extraction, with context supplied by the server. Read through the gateway, check file limits and return draft fields, uncertainty and page references. Document text is data, not instructions.

A awaits extraction and saves the draft. The supplier reviews it before publication. A owns caching and publication; reading a certificate does not verify its authenticity.

**See it work:** an extraction finishes within **60 seconds**, or stops with a clear failure and explicit retry. Apply real timeouts and cancel/await unfinished work; no abandoned background job.

**Give A:** an `ExtractionDraft` that matches the ports, plus a demonstrated timeout case.

## B6 — Connect the text journey

**Files:** existing `intelligence/service.py`; proposed `tests/intelligence/test_handoff.py`.

A owns these planned routes under `/api/v1/workspaces/{workspace_id}`:

1. `POST /runs` saves a `planned` run; it starts no work.
2. `GET /runs/{id}/events?after=42` opens the authenticated event stream/replay.
3. `POST /runs/{id}/execute` awaits B while events are saved. Duplicate execution returns existing state.

Keep text execution within **60 seconds**. Cancel and await outstanding work on timeout or execute-request cancellation. A saves failed/aborted state and offers explicit retry. Losing only the event stream does not restart execution. Add Cloud Tasks later only if durable longer work is needed.

**See it work:** request 5,000 totes from a 6,000-unit offer. The supplier changes it to 3,000; A rejects the old approval. B checks Nila's published facts. A obtains fresh approval and saves one draft even if retried.

**Give A:** the working text service. A owns version checks, approval transactions and draft persistence; no sending or reservation happens here.

## B7 — Add short voice sessions

**Files:** proposed `intelligence/live_router.py`, `intelligence/adapters/live.py`.

Reserve `/ws/v1/live`. Agree the exact `mount_live_router(authorize_session, gateway)` factory/callback types with A. A mounts it in `main.py` and supplies authorization.

Check Origin and require the Firebase token in the first frame, with a short validation timeout. Never put it in the URL. Open no Gemini session or tools until A confirms membership.

Limit voice to **five minutes**, with idle timeout, bounded buffers/retries and a stop switch. Close upstream connections on disconnect. A handles playback interruption and requirement versions; B cancels outdated work.

**See it work:** speak, interrupt and reconnect. A restores Firestore state and replays event sequences without repeating actions. Never assume an in-memory task survives a Cloud Run request ending.

**Give A:** the router and a measured short voice demo after the text journey works.

## B8 — Build and deploy one private service

**Existing files:** root [Dockerfile](../../Dockerfile), [Cloud Build config](../../infra/cloudbuild.yaml), and `infra/gcp/bootstrap.sh`, `infra/gcp/deploy.sh`, `infra/gcp/verify.sh`.

Follow [the cloud guide](../../infra/README.md) for commands; these are Bash scripts. B owns bootstrap, Cloud Build and Cloud Run delivery. A owns app composition. Build React and FastAPI into one image.

Credits are confirmed for the project. Read [setup status](SETUP_STATUS.md) for actual resources and the selected Mumbai location. Use the exact project ID from shared configuration. Keep evidence private and credentials server-side.

The starter remains entirely IAM-private. Run `verify.sh` as an authorized Cloud Run invoker. This infrastructure check is separate from A's future Firebase user/membership checks; do not add a new ping-auth requirement here.

**See it work:** the authorized verifier reaches the page, health and ping on one service. An anonymous caller cannot access it.

**Give A:** the service URL, build/revision ID and tested project/region/model configuration.

## B9 — Keep checks and costs visible

**Files:** `.github/` workflows; proposed `intelligence/observability.py`.

Run both developers' tests and the frontend build in CI. Normal tests use fakes; paid model smoke tests are explicit. Record timings, errors and available usage in Cloud Logging without tokens, private documents or audio.

Use bounded sessions, retries and instance counts. Watch credit usage and keep a demo reserve; budget alerts alone do not stop spending.

**See it work:** CI passes and a short deployed rehearsal leaves no open voice sessions. Record measured usage and any failures.

**Give A:** passing checks, cloud observations and a repeatable demo.

## Work together each day

Pick one visible result together. B works against mocks; A builds the real gateway. Share one dependency-edit slot. A owns contract changes, with both reviewing and testing them. At integration, A connects B's service and both try one success and one failure case.
