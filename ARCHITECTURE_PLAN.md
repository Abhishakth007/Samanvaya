# Samanvaya: The Story of What We Are Building

> Superseded by [the Google hackathon architecture](GOOGLE_HACKATHON_ARCHITECTURE.md), researched on 2026-12-11. The new plan accounts for the $100 GCP credit budget and reuses Google native voice, agent and managed application services. Keep this earlier draft only as design history; its framework and database defaults are no longer the recommendation.

Status: first architecture and build plan
Date: 2026-12-11

## 1. Where we are starting

Imagine opening the Samanvaya repository today. There is no running application waiting for us. There is no database, API, frontend, package manifest, or test suite yet.

What we do have is the beginning of a product idea, a set of proposed workflows, and four reference projects under `vendor/`:

- Pipecat for realtime voice conversations;
- LangChain for agent and workflow orchestration;
- Langfuse for tracing, cost tracking and evaluation;
- an MCP server catalogue for discovering possible future integrations.

Those projects are references, not the product itself. We should not build four complicated systems simply because four repositories exist. We should build one clear Samanvaya workflow and use each reference only where it solves a real problem.

The most important product decision is already made: supplier-provided information is Samanvaya's source of truth. The system must never act as if a random web page is live inventory or a verified quotation. Web research can be added later as supplementary evidence, but it is not the foundation.

## 2. The story we want the user to experience

A buyer opens Samanvaya and says:

> “I need 5,000 metres of 180 GSM organic cotton fabric within 10 days, for no more than Rs. 130 per metre, near Tiruppur or Coimbatore.”

The buyer does not need to know which agent to call. They do not need to search five supplier portals. They simply describe the business need.

Samanvaya then has a disciplined conversation with itself:

1. What exactly did the buyer ask for?
2. Which details are missing or ambiguous?
3. Which suppliers in this buyer's permitted data can satisfy the request?
4. Which offers are genuinely eligible?
5. Which eligible option is the best fit, and what evidence supports that conclusion?
6. Is the buyer asking us to recommend something, or asking us to take an action?

The system can recommend. It can explain. It can ask for clarification. It can prepare a draft RFQ or reservation request. But it must stop and ask the buyer before making a substitution, booking a visit, reserving stock or creating a purchase commitment.

That approval boundary is the heart of the product's trust model.

## 3. What happens inside Samanvaya

The request travels through a small number of understandable stages.

```text
Buyer speaks or types
        ↓
Samanvaya understands the requirement
        ↓
Samanvaya searches permitted supplier data
        ↓
Samanvaya checks hard constraints
        ↓
Samanvaya compares the remaining candidates
        ↓
Samanvaya explains the recommendation and its evidence
        ↓
Buyer approves, declines, or asks for another option
```

The architecture should follow this story. Each stage should have one clear responsibility, a typed input and a typed output. Agents should not pass large blobs of persuasive prose to one another and hope the next agent understands them. They should pass structured business objects and references to evidence.

## 4. The parts of the system

### The conversation door

This is the part the buyer sees. In the beginning it should accept text because text makes the workflow easy to test. Pipecat can then provide the voice experience around the same conversation contract.

Pipecat owns microphone input, speech recognition, turn-taking, interruption, text-to-speech and transport. It does not decide whether a supplier has stock, rank suppliers or approve purchases.

### The conversation and session manager

Every conversation belongs to a tenant, a user and a session. This manager remembers the turns and creates a sourcing run when a business request begins. It also enforces which supplier records the user is allowed to see. A model must never be trusted to remember not to mix two businesses' data.

### The intake agent: “What does the buyer mean?”

The intake agent turns natural language into a structured requirement. For the example above, it should produce:

```json
{
  "category": "organic cotton fabric",
  "quantity": {"value": 5000, "unit": "metre"},
  "specification": {"gsm": 180, "certification": "organic"},
  "delivery_deadline": "2026-12-21",
  "delivery_locations": ["Tiruppur", "Coimbatore"],
  "maximum_unit_price": {"amount": 130, "currency": "INR"}
}
```

If an important detail is unclear, it asks a clarification question. It may interpret the request, but it may not invent stock, prices, certifications or supplier facts.

### The workflow coordinator: “What should happen next?”

This is the conductor. We will implement it as a typed workflow using LangChain/LangGraph-style orchestration. It controls state, retries, timeouts, parallel searches and approval pauses.

```text
New request → Clarification needed → Requirement ready → Searching
→ Evaluating → Recommendation ready → Waiting for approval
→ Approved / Declined / Expired
```

The coordinator is a state machine, not another free-form chatbot.

### The supplier research agent: “What is available in our permitted data?”

This agent searches supplier information belonging to the buyer's tenant or explicitly shared with it. It can search suppliers, offers, inventory observations, certifications and evidence. Every material finding must include an evidence ID, source and timestamp.

### The deterministic eligibility checker: “Does this actually qualify?”

This is ordinary application code, not an agent. It checks specification, quantity, deadline, certification, geography and policy. A model may help extract the requirement, but this checker makes the final gate explicit and testable.

### The ranking service: “Which eligible option is best?”

Only candidates that pass hard gates should be ranked. The score can consider specification, price, inventory, certification, delivery and reliability. It must show missing evidence and never treat “unknown” as “verified.”

### The alternatives agent: “What can we do if nothing fits?”

This agent suggests alternatives when there is no full match. It clearly describes differences such as partial quantity, changed material or later delivery. It may not silently relax constraints; substitutions become approval requests.

### The response agent: “How do we explain the result?”

This agent turns the structured result into a clear answer: what was found, why candidates qualify or fail, what is fresh or stale, what is uncertain and what the buyer can approve next. It explains decisions; it does not create facts.

### The approval and action service: “May we do it?”

Recommendations are not actions. The approval service records what is proposed, who approved it and when. Before execution, the system rechecks relevant facts such as inventory. Every action receives an idempotency key so retries cannot create duplicate reservations or requests.

## 5. How the parts communicate

The internal language of Samanvaya should be structured data. Each sourcing run has state like this:

```json
{
  "run_id": "uuid",
  "tenant_id": "uuid",
  "session_id": "uuid",
  "requirement": {},
  "candidate_ids": [],
  "evidence_ids": [],
  "recommendation": {},
  "pending_approval_id": null,
  "status": "evaluating",
  "trace_id": "string"
}
```

Every supplier fact carries the same context:

```json
{
  "source_id": "uuid",
  "tenant_id": "uuid",
  "observed_at": "timestamp",
  "valid_until": "timestamp|null",
  "provenance": {"kind": "supplier_upload", "record_id": "string"},
  "confidence": "confirmed|estimated|unverified|unknown",
  "data": {}
}
```

Freshness, provenance and uncertainty travel with the fact from the database through the agents to the buyer.

## 6. What the database remembers

The database is the memory of the business, not the memory of the language model. We need records for:

- businesses, users, roles and permissions;
- conversations, turns, channels and timestamps;
- sourcing runs, requirement versions and workflow status;
- suppliers, capabilities, catalogue items, offers and inventory observations;
- source records, evidence, certifications, timestamps and confidence;
- candidate evaluations, ranking factors and recommendations;
- approvals, action requests, idempotency keys and results;
- audit events and observability references.

PostgreSQL is the sensible first system of record. Every important table carries `tenant_id`, and every repository query enforces it. Supplier observations should retain history rather than overwrite it, so an old recommendation can still be explained.

## 7. The first interfaces

The first API can be small:

- `POST /v1/sessions` creates a tenant-scoped conversation;
- `POST /v1/sessions/{session_id}/messages` sends text and starts/continues a run;
- `GET /v1/runs/{run_id}` reads workflow status and recommendation;
- `POST /v1/runs/{run_id}/approvals/{approval_id}:decide` approves or declines an action;
- `POST /v1/supplier-data/imports` starts a supplier upload;
- `GET /v1/supplier-data/imports/{import_id}` reads import status.

Pipecat uses this session/message contract. It does not connect directly to PostgreSQL.

Agents receive narrow tools such as `search_suppliers`, `search_offers`, `get_inventory` and `get_evidence`. No agent receives unrestricted SQL. MCP integrations are considered one by one after a security and permission review.

## 8. What we build first

### First, make the story work with text

Create one Python application, one PostgreSQL schema, one seeded demo tenant and clearly invented supplier data. The first vertical slice is:

```text
text request → structured requirement → supplier search → eligibility → ranking → cited recommendation
```

### Then, make the story trustworthy

Add tenant checks, evidence records, timestamps, uncertainty labels, audit events, no-match handling, stale-data handling and approval enforcement. Test both correct decisions and unsafe attempted actions.

### Then, put a voice door on the story

Wrap the working message contract with Pipecat. Voice becomes a transport and interaction layer, not a second business-logic implementation.

### Then, let suppliers maintain their information

Add CSV/form/API ingestion, validation errors, source history and supplier permissions. This makes the source-of-truth model real rather than just a demo assumption.

### Finally, demonstrate one approved action

Choose one safe action, such as creating a draft RFQ or simulating a reservation. Show the approval, recheck stock and record the result. Do not start with autonomous purchasing.

## 9. How we know the first version works

The first version should pass these stories:

- a complete request produces eligible candidates and cited evidence;
- insufficient stock is shown as insufficient, not fabricated into a full match;
- an over-budget quote is clearly marked;
- missing certification blocks eligibility when mandatory;
- partial fulfilment is labelled as partial;
- stale inventory triggers a refresh or warning;
- no suitable match is explained honestly;
- two tenants cannot see one another's suppliers or runs;
- an action cannot execute without approval;
- retrying an approved action does not duplicate it.

Langfuse should observe each run: workflow stages, model calls, tool calls, latency, token/cost usage and outcome. Sensitive audio and confidential supplier details should be redacted or represented by references. Build a small labelled evaluation set from these stories before tuning prompts.

## 10. Decisions to make before coding

1. Which first demonstration domain: textiles, food or generic synthetic data?
2. Is the first visible experience text-first with voice added around it?
3. What supplier input is guaranteed: CSV, form, API or seeded records?
4. Which speech and model providers are approved?
5. Which single post-approval action will be demonstrated?
6. What identity and tenant assumption is acceptable for the prototype?

If nobody has a preference yet, use synthetic textile data, a text-first workflow, Python with pinned dependencies, PostgreSQL, Pipecat over WebSocket and a draft RFQ as the only post-approval action.

## 11. The guiding rule

Samanvaya should feel like one reliable coordinator helping a business make a decision. Internally, it may use specialized agents, but the buyer should see one coherent conversation, one explainable recommendation and one clear approval boundary.

That is the product we should build first.
