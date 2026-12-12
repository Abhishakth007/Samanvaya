# First, understand what we are building

Imagine one office with two doors. One door says **Buyer**. The other says **Supplier**. Behind both doors is the same office and the same carefully controlled records.

That is our application. We do not need two independent applications now.

## Buyer and supplier: separate workspaces, shared application

- `/buyer`: ask for products, watch agent tasks, inspect evidence and approve a draft.
- `/supplier`: maintain your own catalogue, attach certificates, review extraction and publish updates.
- `/admin`: configure business templates and workspace membership.

The login and server decide which door a person may enter. Changing the address from `/supplier` to `/buyer` must never grant access. Hiding a button is presentation; checking permission on the server is protection.

For a demo with two identities, use two browser profiles, or a normal window and an incognito window. Two ordinary windows can share the same Firebase login. A person can have both roles only if membership grants both.

## The actual split between you two

**You are Developer A: web app + product backend.** You make the product work: login, permissions, forms, supplier data, certificates, requirements, comparisons, approvals and saved drafts.

**Your teammate is Developer B: intelligence backend + cloud operations.** They connect Google’s models, coordinate the agents, handle live voice, extract document fields and keep the deployment pipeline working.

Both backends are modules inside one Python service. They are not separate servers yet.

| Files | Owner |
| --- | --- |
| `apps/web/**` and its Node lockfile | You |
| `apps/api/src/samanvaya/product/**` | You |
| `apps/api/tests/product/**` | You |
| `apps/api/src/samanvaya/main.py` — joins the modules | You; teammate requests a small integration change |
| `apps/api/src/samanvaya/intelligence/**` | Teammate |
| `apps/api/tests/intelligence/**` | Teammate |
| `apps/api/pyproject.toml`, `apps/api/uv.lock` | Teammate; you request dependency changes |
| `infra/**`, `Dockerfile`, `.github/**` | Teammate |
| `contracts/**` | You maintain it; both review changes |

## How the parts talk

```mermaid
flowchart LR
  Buyer[Buyer workspace] --> API[Product API · you]
  Supplier[Supplier workspace] --> API
  API --> Auth[Firebase Authentication]
  API --> DB[Firestore]
  API --> Files[Private Cloud Storage]
  API --> AI[Intelligence module · teammate]
  AI --> Google[Gemini Live + ADK + Gemini models]
  AI --> Gateway[Authorised tools supplied by product backend]
  Gateway --> DB
  Gateway --> Files
  Gateway --> Events[Saved public activity events]
  Events --> Buyer
```

The agent does not get to choose a tenant, invent stock or approve a purchase. Your product backend gives it a checked user/workspace context and a small set of tools. Your teammate makes the agent use those tools.

## Small chunks, in order

| Chunk | You build | Teammate builds | Finished when |
| --- | --- | --- | --- |
| 0 · Foundation | Run the web starter | Set up Cloud Run and Cloud Build | The deployed `/healthz` answers and the web starter reaches the API |
| 1 · Agree on the connection | Read `contracts/`, implement product gateway stubs | Build an agent against a fake gateway | Neither developer waits for the other’s full implementation |
| 2 · One real supplier | Login, membership, form, publish/revision, Firestore | One bounded sourcing agent using Google | A typed buyer request returns a real stored offer with its source |
| 3 · Trust the answer | Evidence viewer, checks, approvals and draft transaction | Evidence/alternative specialists and public task events | Changing stock from 6,000 to 3,000 blocks the old approval for 5,000 |
| 4 · Supplier documents | Private upload, scope, review and publication | Explicit `extract_document` tool and draft extraction | An uploaded certificate produces reviewable fields; nothing auto-publishes |
| 5 · Talk naturally | Mic, playback, transcript, typed fallback | Gemini Live session, tools, interruption and reconnect | A spoken request uses the same real supplier tools as text |
| 6 · Make it presentable | New UI direction, useful agent visuals, mobile | Latency, quota, tracing and error handling | A complete demo works twice, including a failure and recovery |

After chunk 2, do a small real voice smoke test in parallel. This catches model access or audio problems early; it does not require finishing the entire voice UI first.

Do not build every specialist on day one. Get one complete path working, then add the next piece. Keep the senior manager and four specialist roles as logical roles in the same service.

## What Google builds for us

Cloud Run runs the server. Cloud Build builds and deploys it. Firebase Authentication signs people in. Firestore stores records. Cloud Storage holds files. Vertex AI provides Gemini. ADK supplies orchestration building blocks. Cloud Logging records failures and timings.

We still write business permissions, supplier validation, source tracking, approval rules and the user experience. These are Samanvaya’s actual product.

The four `vendor/` projects are references, not four compulsory runtime dependencies. We start with Google’s stack and add another library only for a specific unmet need.
