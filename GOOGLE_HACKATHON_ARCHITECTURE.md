# Samanvaya: building on Google's voice and agent platform

> Implementation update, 12 December 2026: start with the [two-developer guides](docs/guides/00-start-here.md) and [shared contracts](contracts/README.md). They supersede older deployment, ownership and interface details below. One app serves buyer/supplier workspaces. Developer A owns web + product backend; Developer B owns intelligence + cloud. Check [setup status](docs/guides/SETUP_STATUS.md) for actual provisioning. Model IDs and capabilities still require a project smoke test.

Research date: 11 December 2026. Proposed architecture; no services provisioned or credit spent. This replaces the implementation defaults in `ARCHITECTURE_PLAN.md`. The supplier ownership, provenance and buyer approval requirements in `SAMANVAYA_PRODUCT_DIRECTION.md` still apply.

Updated 12 December: supplier evidence uploads, business templates, a buyer-visible agent activity panel and a dedicated document agent are now part of the planned prototype. The short explanation below is the current design; the later sections retain supporting research.

## The architecture in plain language

**The supplier brings the information. The manager assigns the work. Specialist agents report back. The buyer watches the work and approves the next action.**

The supplier can fill in a form or upload a catalogue CSV. Certificates are separate PDF/JPG/PNG attachments, linked to the supplier, product or batch they cover. A dedicated document agent reads those attachments when specifically called. The supplier reviews extracted details before publishing.

Different businesses get different templates. Samanvaya provides a starting template; the buyer workspace administrator chooses required fields, units and evidence. Suppliers map their spreadsheet columns to those fields. Buyers can add requirements to a particular request. The agent may suggest a template or mapping, but cannot silently change the agreed requirements.

The buyer sees three areas: the conversation and requirement card; a live view of the manager and specialist agents; and supplier comparisons with evidence and approval buttons. Actual task assignments, tool activity and results drive that live view.

We use Gemini Live for the manager's voice, ADK for specialist tasks, Cloud Run to run the application, Firestore for records and activity events, Cloud Storage for files, and Firebase Authentication for sign-in. The agents share one application initially and are invoked only when needed.

**Recommendation:** adapt Google's ADK streaming example into Samanvaya. Use Gemini Live for conversation, ADK for agent execution, Cloud Run for the application, Firestore for supplier and workflow records, and Firebase Authentication for sign-in. Build the supplier-specific decisions, evidence presentation and approval flow around those services.

## Why this hackathon changes the architecture

Google is giving teams a reason to turn its voice and agent technology into useful business applications. The event explicitly describes adoption of Gemini Enterprise and Google Cloud as its purpose. Its public rubric allocates 25% to Gemini Enterprise capability and 25% to product execution, alongside impact, presentation and build-journey content. My interpretation is that a convincing Samanvaya entry should demonstrate Google's capabilities solving a concrete procurement problem, with a working outcome the judges can inspect. [Event and judging criteria](https://hack2skill.com/event/buildwithgemini/)

The terms specifically identify Voice AI as the theme. Consequently, our first technical milestone should include a real voice interaction and a real tool result. Text remains useful for debugging and accessibility. [Participation terms](https://docs.google.com/document/d/e/2PACX-1vTpwQYnm1XjPMBOIWky60j0WHXwgByAT2F0Z1VcfsrSuman_EsUe_0snleXKgf8iyRAZp9d2GRjen-i/pub)

There is a scheduling uncertainty: the public site places prototype development through 6 December and evaluation on 7–13 December. Today is 11 December. The team's shortlist instructions may contain a different deadline; use that communication to set the delivery date. This plan therefore uses ordered milestones rather than assuming weeks remain.

“Gemini Enterprise” also needs precision. A model API, ADK, the managed agent runtime, and the Gemini Enterprise employee application are different parts of Google's offering. An API call alone does not establish that we have integrated with the Enterprise application. Google documents registering ADK agents hosted on Agent Runtime into Enterprise, subject to licensing and registration quota. Confirm which of these the team's provided environment and judging instructions require. The core sourcing tools can serve both our voice application and that Enterprise agent. [Enterprise registration](https://docs.cloud.google.com/gemini/enterprise/docs/register-and-manage-an-adk-agent)

## What Google already gives us

The old plan assembled speech recognition, a language model and speech synthesis as separate stages. Gemini Live can carry a conversation directly through streamed audio. We still integrate microphone capture, playback and application tools, but Google supplies the conversational model.

Google's 15 September 2026 announcement introduces Gemini 3.8 Live and Extended Thinking, including asynchronous function calls, multilingual conversation, better handling of alphanumeric information, and incremental context updates. It also introduces the separate Gemini 3.5 Transcribe capability for transcription workloads. These are relevant because procurement conversations mix spoken language with quantities, product codes and backend lookups. [Google audio announcement](https://blog.google/innovation-and-ai/technology/developers-tools/build-real-time-voice-applications-gemini-audio/)

The Cloud Live model list currently marks `gemini-3.8-live` and `gemini-live-2.5-flash-native-audio` as generally available. Proposed default: test 3.8 Live in the credited project first; use 2.5 native audio if access, quota, SDK compatibility or measured demo reliability requires it. A successful request in the actual project is the availability test. [Cloud model list](https://docs.cloud.google.com/gemini/platform/models/live-api)

| Capability | How it helps our buyer | What we must verify |
|---|---|---|
| Native audio conversation | Speak requirements and hear a useful response | Latency and numerical accuracy with our microphone |
| Interruption / barge-in | Correct “five thousand” to “three thousand” while the agent speaks | Stop queued playback and invalidate the old search result |
| Language switching | Mix English product terms with an Indian language | Test the exact language pair; support counts vary by model |
| Voice activity detection | Recognize when the buyer starts and stops speaking | Tune using actual background conditions |
| Proactive audio | Reduce responses to irrelevant nearby conversation | Feature availability and behavior on the selected model |
| Function calling | Check supplier records during a conversation | Actual schema-valid calls to our backend |
| Input/output transcripts | Let the buyer see and correct numbers | Transcript alone never constitutes an approval |

Google documents improved noisy-environment interruption and proactive audio for its 2.5 native audio offering, with proactive audio described as preview there. That supports a noise-resilience test; it does not support a promise of “zero noise.” Browser echo cancellation/noise suppression can help capture quality. “Understanding the speaker” may mean language, intent, tone or who is addressing the device. Speaker diarization labels speakers; authentication establishes identity. We will use authenticated accounts to establish the buyer's identity. [Native audio capabilities](https://docs.cloud.google.com/gemini/platform/models/gemini/2-5-flash-live-api)

## The story begins with a supplier

A supplier representative signs in and opens “My catalogue.” They choose a business template, then fill in a form or upload a catalogue CSV. We show a preview, map their column names to our fields, flag missing units or dates, and ask them to publish valid rows. The preview must identify the chosen template version.

Certificates go through an “Attach evidence” button accepting PDF/JPG/PNG files. The supplier selects whether each file covers their company, a particular product or a batch. Several products may reference one certificate. Original files stay in private Cloud Storage; Firestore records their ownership, links and extracted details. Authorized buyers can open the supporting file from a recommendation card.

Who decides the format? Samanvaya defines the common fields (product, quantity/unit, price/currency, location, source and dates) and provides starter templates. The buyer workspace administrator configures business-specific fields and mandatory evidence. The supplier chooses column mappings and confirms the upload. An individual buyer can add request-specific constraints, without altering published supplier facts.

For example, a textile template can ask for composition and GSM; a food template can ask for ingredients, allergens and shelf life; a machinery template can ask for model, capacity and warranty. These are illustrative business fields, not a declaration of legal requirements. Template changes are versioned, and missing fields prompt a correction rather than being invented by the agent.

For the first prototype, a published catalogue belongs to one buyer workspace. Supplier users have an explicit membership linking them to their supplier records in that workspace. They cannot browse the buyer's other suppliers. Cross-workspace publication is a later feature requiring explicit grants; no shared global catalogue is needed for the demo.

Firestore stores published records and Cloud Storage holds original uploads and evidence attachments. Each published revision records who supplied it, when it was received, when the observation was made, and any expiry. A supplier's stock claim is labelled supplier-reported, even though it is our authoritative working source. It is not proof of a live reservation in the supplier's ERP.

CSV parsing uses ordinary validation. For evidence PDFs/photos, the backend's dedicated `extract_document(file_id, profile_version)` tool invokes the separate document agent. It extracts issuer, certificate identifier, covered product/batch, dates and readable evidence references, marking unreadable or missing fields. The supplier reviews and corrects the draft before publication. Reading a certificate does not establish authenticity: distinguish “uploaded,” “extracted,” “supplier confirmed” and “independently verified.” The last status requires separate verification evidence.

This ingestion step belongs in the first complete demonstration. Otherwise we cannot show how supplier truth reaches the agent or how a changed quantity changes the answer.

The demo will publish 6,000 metres, let a buyer request 5,000, then have the supplier reduce availability to 3,000. Publication marks affected active recommendations as outdated; the manager runs a fresh check and the UI shows the change from “quantity fits” to “partial fulfilment.” Any prior approval tied to the old facts must be rechecked. This is a required demo story.

## Now the buyer opens Samanvaya

The buyer signs in through Firebase Authentication. The screen has three areas: conversation and requirement card; live agent activity; supplier comparisons, evidence and approval buttons. The activity panel is a core product feature. It shows the manager assigning work, which specialists are queued/running/finished, tool calls, handoffs and concise results. Clicking an agent opens its task brief and evidence-backed report.

For example, it can show: Manager → Supplier agent: “Find offers for 5,000 metres of 180 GSM cotton.” Manager → Evidence agent: “Check quantity, price and certificate scope for these candidates.” Evidence agent → Manager: “A fits quantity; B lacks certificate evidence.” Manager → Alternatives agent: “Find an option for the remaining shortage.” To the buyer, the manager says: “I found a possible match. I’m checking its supporting documents.” Internal assignments are direct and precise; buyer responses remain courteous.

These are real structured task briefs and reports, with sensitive fields filtered to the buyer's permissions. The panel presents public activity summaries, not private model reasoning or hidden prompts. Pending tasks are labelled planned; a node becomes active only when execution starts. Show “agent started” rather than “deployed” when an existing role is invoked. Several specialists may run concurrently, but we do not animate work or communication that did not occur.

The buyer says: “I need 5,000 metres of 180 GSM organic cotton within ten days, under 130 rupees per metre, delivered to Tiruppur.”

The browser streams audio to our Cloud Run backend, which connects to Gemini Live through ADK. Cloud credentials stay on the server. The server verifies the signed-in user and binds the connection to their workspace. It supplies the allowed tools and conversation instructions to the model.

Gemini asks about ambiguities that affect the decision: which organic certification is mandatory, whether the price includes freight/tax, and whether delivery is to Tiruppur or the supplier must be located there. These distinctions were blurred in the earlier example and should be explicit.

As the conversation proceeds, a validated tool updates the requirement card. The buyer can see quantity, unit, specification, budget basis, destination and deadline. Relative dates use the session date and buyer timezone. A correction increments `requirement_version`; results for earlier versions can no longer replace the current recommendation.

Google's [ADK Python streaming quickstart](https://adk.dev/live/get-started/streaming-python/) supplies the initial voice-agent setup. Its [custom streaming server guide](https://adk.dev/live/custom-server/) is the starting point for the browser/backend connection. Adapt the sample's tools to supplier lookup. At implementation time pin the sample commit and tested SDK releases together, rather than mixing APIs from different ADK generations.

## What the agents do while the buyer waits

We need a manager and four specialist roles. They share one Python application and are invoked only for relevant work; each role has a clear input, permitted tools and structured result.

The **manager agent**, powered by Gemini Live, handles the buyer conversation, confirms requirements, assigns specialist tasks and combines their reports. It remains the single speaking voice. The backend validates its task requests, limits concurrency/cost and prevents stale results from replacing current results.

The **supplier agent** finds matching offers in permitted supplier data. The **evidence agent** uses deterministic checks for quantities, prices, dates and required document coverage, then reports gaps with source references. The **alternatives agent** runs when a shortage or failed constraint needs another option; it describes the proposed change for buyer approval. These are ADK specialist tasks using a configurable Gemini Flash model and bounded tool access. Model and SDK versions are selected and pinned after the project smoke test.

The **document extraction agent** is included in the prototype and is invoked only by `extract_document(file_id, profile_version)`. The upload-review workflow or an authorized manager request may call that tool. The backend first checks file ownership, supported type and size, then returns an extraction job ID. Extraction produces draft fields, uncertainty and source page references. Cache by file hash, profile and extractor version so repeated requests reuse the result. A normal supplier search never invokes it automatically. Failed/unreadable extraction permits manual entry while preserving the original file.

Availability, price arithmetic, currency/unit compatibility, hard requirements and approval execution live in normal Python functions. A model cannot turn 3,000 metres into a full 5,000-metre match or certify a document. Unknown freight means unknown landed cost. Required certification without evidence blocks confirmed eligibility. A stale observation prompts reconfirmation or a clearly provisional result.

The result might say: “A meets the stated quantity and base-price limit; freight is still unconfirmed. B is cheaper but its certification evidence is missing. C can supply only part of the order.” Each card links to the exact supplier revision used. We can demonstrate useful judgment without inventing an unexplained score out of 100.

## How the application fits together

```mermaid
flowchart TD
    B[Buyer browser: voice and comparison cards] --> A[Firebase Authentication]
    B <-->|Authenticated WebSocket: audio and UI events| R[Cloud Run: adapted ADK streaming application]
    R <-->|Cloud project credentials| G[Gemini Live conversation]
    R --> S[ADK manager and specialist tasks with Python decision tools]
    S --> F[Firestore: workspace supplier records and runs]
    U[Supplier upload and publish screen] --> R
    R --> O[Cloud Storage: source attachments]
    R --> L[Cloud Logging and application audit events]
    R --> P[Version-bound approval and draft RFQ]
    S --> E[Workspace-scoped activity events]
    E --> B
    R --> D[extract_document tool]
    D --> X[Separate document extraction agent]
    X --> O
```

The browser sends audio and receives speech, transcripts and structured screen updates. Gemini requests function calls; the backend checks arguments, executes permitted operations, and returns results. Typed objects carry `run_id`, `requirement_version`, record revision IDs and evidence references. The server derives workspace identity from authenticated membership, never from model-supplied arguments.

Specialists return structured reports to the manager. If another specialist needs that report, the manager forwards it with its evidence references and logs the handoff. Activity events carry an event ID, sequence number, run/task/parent IDs, agent, status, timestamp and a buyer-safe summary. Stream them over the existing UI connection and persist them in Firestore for reconnect/replay. Tool arguments/results are filtered before display; private documents and other workspaces never enter that feed. These recorded events drive the graph, timeline and elapsed times.

A sourcing job carries a deadline and a unique call ID. Duplicate calls reuse their result when the requirement revision is unchanged. Interrupting speech clears audio playback; changing a business requirement also cancels or supersedes the relevant work. Tool failures return “unavailable” rather than an empty result that could be mistaken for “no suppliers.”

Our application persists business state in Firestore. ADK's live session is temporary conversational state. On reconnect, we load the current requirement and run summary and establish/resume the supported Live session. Firestore is not assumed to be a built-in ADK session backend; our adapter owns those saved business objects.

Cloud Run supports WebSockets, but connections time out and remain billable while open. Use reconnection handling and application-level session IDs, close inactive conversations, and test reconnection to another instance. Start with minimum instances zero, maximum two and low measured concurrency. Keep a session under five minutes for initial demos, warm the service before presenting, and set its request timeout consistently with that limit. [Cloud Run WebSocket guidance](https://docs.cloud.google.com/run/docs/triggering/websockets)

## What we keep in Firestore

Firestore suits this small, document-oriented demo without requiring an always-running database instance. Its published free quota includes one eligible database per project, 1 GiB storage, 50,000 reads/day and 20,000 writes/day. Those are allowances, not promises that our entire deployment is free. [Firestore pricing](https://cloud.google.com/firestore/pricing)

| Collection / object | Minimum useful contents |
|---|---|
| `workspaces/{id}` | Business name, timezone, domain profile version |
| `memberships/{userId_workspaceId}` | User ID, workspace ID, role, allowed supplier IDs |
| `workspaces/{id}/suppliers` | Name, service areas, supplier user references |
| `.../offers` | Supplier ID, category, normalized attributes, quantity/unit, price/currency/basis, MOQ, delivery terms, certification references, source revision |
| `.../sources` | Upload reference/hash, supplier actor, received time, observed time, validity, publication status |
| `.../offerRevisions` | Immutable published facts, replaced revision, evidence references, supplier-reported/verified status |
| `.../runs` | Buyer ID, request, requirement version, status, deadline, selected evidence IDs, outcome |
| `.../approvals` | Buyer ID, exact proposed action, payload hash, requirement/evidence versions, expiry, decision |
| `.../actions` | Approval ID, idempotency key, draft RFQ content, status, result |
| `.../auditEvents` | Actor, action, affected record/revision, timestamp, run ID |
| `.../domainProfiles` | Versioned required fields, units, upload mappings and evidence requirements approved by workspace administrator |
| `.../documents` | Private file reference/hash, owner, linked supplier/product/batch, extracted fields, issuer, validity, review and verification states |
| `.../extractionJobs` | Document/profile/extractor versions, caller, status, source references, draft result or error |
| `.../activityEvents` | Ordered task assignments, agent status, tool activity, handoffs and buyer-safe reports for live display/replay |

Keep amounts as integer minor currency units and quantities with explicit decimal precision and units. Separate mandatory attributes from preferences. Use a versioned domain profile for required fields and allowed units, so textiles are a demonstration rather than hard-coded product boundaries.

Start with bounded indexed category/supplier queries and deterministic filtering over a few dozen offers. Full-text search, vector retrieval and a RAG service are unnecessary for this dataset. Firestore queries and composite indexes must be designed around those limited access patterns; it is not a general SQL engine.

Route product reads and writes through our backend for this prototype. Firestore server libraries bypass Firebase Security Rules, so backend membership checks and workspace-scoped repository methods are essential. Default-deny client database access does not enforce tenant isolation inside privileged server code. [Firestore access rules](https://firebase.google.com/docs/firestore/security/rules-conditions)

## The point where the buyer takes control

The buyer selects “Prepare RFQ for A.” An RFQ is a request for quotation; a saved draft does not contact a supplier or commit to a purchase. The card shows the supplier, specification, amount, unresolved terms and proposed request. The buyer explicitly approves that exact draft action.

The backend verifies the user, approval expiry and requirement version, then rechecks the supplier revision. If stock or terms changed, the earlier approval cannot authorize the new proposal. Otherwise a transaction records the approval and creates one draft action with a unique idempotency key. Retrying returns the existing draft. The screen shows “Draft created,” and Gemini reports the recorded outcome.

Sending an RFQ, reserving stock and placing an order require separate explicit approvals and actual supplier connectors. For this prototype, the observable outcome is a saved draft RFQ. This avoids claiming a local database write reserved a supplier's real inventory.

## Which services earn a place in the prototype

| Service | Decision and purpose |
|---|---|
| Gemini Live on Google Cloud | Core: native voice with tools; use credited project billing path |
| Google ADK | Core: reuse streaming, agent/tool execution and development inspection |
| Cloud Run | Core: one container serving the app and voice backend; [official ADK deployment](https://adk.dev/deploy/cloud-run/) |
| Firestore | Core: supplier revisions, run records and atomic approval/draft state |
| Firebase Authentication | Core: Google sign-in or email/password; avoid phone/SMS dependency for this demo; [pricing](https://firebase.google.com/pricing) |
| Cloud Storage | Core: private certificate PDFs/images and original supplier uploads |
| Cloud Logging / Monitoring | Initial operational logs and latency/error metrics; persist business audit events separately |
| Agent Runtime / Agent Engine | Conditional: deploy the sourcing agent here if Enterprise registration/access requirements call for it |
| Gemini Enterprise app | Confirm required integration and supplied entitlements; register the sourcing agent if required |
| Enterprise search / RAG services | Later, when a substantial supplier document corpus requires retrieval |
| Document AI | Later, if document parsing quality warrants a dedicated service |
| Cloud SQL, GKE, always-on VMs | Defer: the initial workload does not need their operational footprint |

The four vendor repositories remain useful references. Pipecat becomes an optional transport adapter if browser/WebSocket quality is insufficient or we add telephony. It can work with native audio; its presence does not require separate speech services. LangChain is an alternative orchestration framework, but ADK already covers our first workflow. Langfuse can add richer prompt/evaluation workflows later; initially use ADK inspection and Cloud logs without operating a separate Langfuse stack. The MCP catalogue helps when we have a specific ERP/calendar requirement. None needs to be installed merely to fulfill a diagram.

## Making $100 last

The credits are a development budget. Project-specific eligibility, expiry and covered SKUs must be checked in the credit grant/billing account. We have not inspected that account. Use the Google Cloud model endpoint attached to the credited project; do not assume an AI Studio API key, consumer subscription, third-party service or Enterprise seat is covered by the grant.

Current Cloud pricing lists 3.8 Live audio input at $3 and output at $12 per million tokens; text input/output are $0.75/$4.50. Context is billed across turns, so multiplying fresh audio minutes by a token rate understates some sessions. Transcription and tool-context text also contribute. For an illustrative billed usage total of 100,000 audio input tokens and 40,000 audio output tokens, audio cost is $0.30 + $0.48 = $0.78, before text and infrastructure. Measure actual usage over ten representative conversations before projecting demo capacity. [Cloud model pricing](https://cloud.google.com/model-garden/pricing)

These are proposed spending envelopes, not vendor quotes:

| Envelope | Allocation |
|---|---:|
| Live audio development and rehearsals | $35 |
| Sourcing calls and document experiments | $10 |
| Cloud Run, builds and container storage | $10 |
| Firestore, uploads, logging and network allowance | $5 |
| Integration/access contingency | $15 |
| Final demonstration reserve | $25 |
| Total | $100 |

Use short sessions, bounded tool output, low instance caps, upload limits and an authenticated tester allowlist. Stop the microphone connection on exit. Record per-session usage and limit retries. Review gross usage as well as remaining credit so a net-zero invoice does not hide consumption. Set alerts at $25/$50/$70/$85 and use an application stop switch before the reserve is consumed. Alerts-only budgets do not cap spend; Google's newer spend-cap option is service-dependent and must be checked for this project. [Billing controls](https://docs.cloud.google.com/billing/docs/how-to/budgets)

## The actual build order

1. **Prove the Google path.** Identify the credited project, allowed region/model and Enterprise requirement from the team's materials. Run the official voice example locally against that project with one fixed supplier lookup. Exit: spoken question, real tool invocation, spoken answer, visible usage.
2. **Make supplier data real.** Add templates, CSV/form publication, certificate attachments and the dedicated document-extraction tool. Exit: supplier reviews extracted fields and publishes; changing quantity updates the sourcing outcome.
3. **Make sourcing decisions reliable.** Add structured requirements, deterministic eligibility/price calculations and the ADK sourcing role. Exit: full match, short stock and no-match results carry correct source revisions.
4. **Make the buyer journey visible.** Add the live manager/specialist graph and activity timeline alongside requirement/comparison cards, interruption handling and approved draft RFQ creation. Exit: each displayed assignment/call/result corresponds to an actual event; changing quantity invalidates old results; duplicate approval creates one draft.
5. **Deploy and measure.** Deploy Cloud Run, verify authentication and two-workspace isolation, test reconnection, measure ten short voice sessions. Add Enterprise registration if required and available. Exit: deployed demo produces the same verified outcomes.
6. **Rehearse the evidence.** Demonstrate supplier upload, a mixed-language request, an interruption, a data-backed shortlist and one approved draft. Keep an actual captured run available if the network fails; label it recorded. Prepare the event's short demo video and build-journey material without claiming unimplemented integrations.

For the smallest credible version, use one full demo profile, three suppliers, CSV/form input, one certificate PDF/image and a draft RFQ output. Add a small second-domain template to demonstrate that fields vary by business. Keep the document agent and visible agent activity in scope; limit file sizes, page counts and concurrent specialist calls to preserve the budget. Extra connectors can wait.

## What the demo must prove

Use the team's actual target language pair, a quiet room and a reproducible moderate background-noise condition. Test “fifteen” versus “fifty,” product codes, units, dates and spoken corrections. The numeric requirement card must agree with what the buyer confirms. Set a provisional target of a spoken acknowledgement within two seconds and a small-catalogue result within five seconds under the demo network; report measurements, not promises.

The functional checks are: correct quantity/price eligibility; visible unknown freight; missing mandatory evidence rejected; stale stock disclosed; no-match explained; changed requirements supersede old results; cross-workspace requests rejected; expired or changed approvals rejected; repeated approvals create one draft; reconnect restores business state. A tool failure must be distinguishable from no suppliers found.

Also verify: certificates link to the correct supplier/product/batch; extracted text is never labelled independently verified; templates change fields without changing core code; document processing occurs only through its dedicated tool; unpublished extraction cannot alter supplier truth; the 6,000-to-3,000 stock change updates the buyer's result; and the activity feed displays actual events without leaking unauthorized details.

The architecture review deliberately concentrates custom code in those decision and authorization boundaries. Google supplies voice intelligence and managed infrastructure. Our work makes supplier information usable and turns a conversation into an explainable procurement decision.

## What remains unverified

Public documentation supports this proposed stack, but this turn did not log into GCP, test model calls, install dependencies or deploy services. We still need the credited project's model/region/quota, credit eligibility and expiry, the team's actual deadline/problem-statement assignment, and its Gemini Enterprise entitlements. These affect deployment details and compliance with the event; they do not prevent building the reusable sourcing tools and adapting the official voice example.
