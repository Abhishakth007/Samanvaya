"""Build the standalone architecture story with Python's standard library."""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent

def node(title, plain, backend, google, detail, kind='custom', status='Planned'):
    return dict(title=title, plain=plain, backend=backend, google=google, detail=detail, kind=kind, status=status)

def group(label, *nodes, arrow=''):
    return dict(label=label, nodes=nodes, arrow=arrow)

def chapter(key, short, title, story, groups, remember, **extra):
    return dict(key=key, short=short, title=title, story=story, groups=groups, remember=remember, **extra)

chapters = [
chapter('map', 'The whole picture', 'A supplier shares facts. A buyer makes the decision.',
    'Imagine a school needs 5,000 cotton bags. A supplier tells Samanvaya what is available. A team of software helpers checks those facts, explains the options and waits for the buyer to approve a draft.', [
    group('1 · Supplier journey — make trustworthy working records',
        node('Supplier adds information', '“I have 6,000 bags, and here is the certificate.”', 'UI delivery endpoint; React supplier area runs in browser', 'Cloud Run serves our browser app', 'Forms, file uploads and reviewed imports are entry routes. A business profile defines the right fields and units. The supplier owns the publication decision.', 'human'),
        node('The application checks it', 'Check who sent it, what it means and who can see it.', 'API + authorization · FastAPI', 'Our code runs on Cloud Run; Firebase Auth identifies the user', 'Identity comes from a verified token. Our backend loads workspace membership and supplier permissions before accepting an operation.'),
        node('Facts and files are kept', 'Small facts go in a notebook; original documents go in a cupboard.', 'Document database + object storage', 'Firestore + private Cloud Storage', 'Published facts have versions. Original files stay private. File metadata links each original to its owner and the facts it supports.', 'google')),
    group('2 · Buyer journey — ask, investigate, explain',
        node('Buyer asks for help', '“Find 5,000 bags.” Type it or say it.', 'UI delivery + voice adapter; input runs in browser', 'Cloud Run serves the UI; Gemini Live handles voice', 'Buyer and supplier have different authorized areas of the same app. Voice goes through an authenticated backend connection. The buyer checks the interpreted requirement.', 'human'),
        node('Manager assigns helpers', '“Check suppliers. Check evidence. Find an alternative if needed.”', 'Agent orchestration + tool gateway', 'ADK in Cloud Run + Gemini on Vertex AI', 'The manager and specialists are logical jobs in one backend process. Our gateway restricts their data access. They read the published supplier facts above.'),
        node('A sourced proposal appears', 'Show suitable choices, the evidence and what is still unknown.', 'Validation + recommendation response', 'Python on Cloud Run; snapshots in Firestore', 'Ordinary code checks quantities and costs. Gemini helps interpret and explain. The UI displays actual task events and source versions. A proposal is not an order.')),
    group('3 · Decision journey — the human stays in charge',
        node('Buyer reviews the exact draft', '“This is the supplier and quantity I want to ask about.”', 'Approval endpoint + browser review screen', 'Our React UI, served by Cloud Run', 'Show the action and unresolved terms before the buyer clicks. A spoken yes, an animation or a model answer cannot replace this approval.', 'human'),
        node('Check that nothing changed', 'If the stock changed, stop and ask the buyer to review again.', 'Atomic transaction + version check', 'Firestore transaction + our Cloud Run rules', 'The backend rechecks the current requirement, supplier revisions, approval expiry and retry key together. An outdated approval cannot create a draft.', 'gate'),
        node('Save one quotation-request draft', 'The draft is saved. Nothing has been bought or sent.', 'Idempotent RFQ draft persistence', 'Firestore', 'RFQ means request for quotation. Repeating the same approved request returns the same saved draft. Sending, reserving or purchasing is outside this first version.', 'google'))
    ], 'One web app, one application service, several managed Google services. The next chapters open each box.',
    note='Architecture target, not a live-system report. The UI/API skeleton and deployment pipeline exist; authentication and business workflows shown here still need implementation.'),
chapter('entry', 'Open the right door', 'Signing in proves who you are. Our rules decide what you may do.',
    'A school ID tells the receptionist your name. It does not give you the key to every classroom. Samanvaya treats identity and access in the same way.', [
    group('Start in the browser',
        node('Open buyer or supplier area', 'Different doors in the same building.', 'UI routes · /buyer, /supplier, /admin; React runs in browser', 'React files served by Cloud Run', 'The browser runs React. Cloud Run delivers its files and also hosts the API. Changing a URL does not change a person’s permission.', 'human'),
        node('Sign in', 'Receive a signed proof of identity.', 'Authentication · ID token', 'Firebase Authentication', 'The browser signs in using the configured provider. It sends a Firebase ID token with API requests; the server verifies it.', 'google'), arrow='The backend receives the request and verifies the token ↓'),
    group('Check permission before reading or changing anything',
        node('Find the permitted workspace', 'Which business do you belong to, and which suppliers can you manage?', 'Authorization · workspace membership · RequestContext', 'Custom FastAPI code on Cloud Run + Firestore memberships', 'A workspace is one business’s data area. The server loads trusted roles and allowed supplier IDs. It never trusts a role or workspace permission invented by the browser or model.'),
        node('Allow the correct operation', 'Buyer: compare. Supplier: publish own facts. Admin: manage allowed settings.', 'Role and record-level access checks', 'Our Cloud Run code; workload access governed by IAM', 'Apply checks to every record, file, event stream and agent tool. Firebase proves identity; our code enforces business permissions. The Cloud Run IAM access gate is a separate deployment setting.', 'gate'))
    ], 'The planned public demo needs working app login and permissions. The current private Cloud Run service also requires an authorized Cloud Run caller.'),
chapter('supplier', 'Bring in supplier facts', 'A document becomes useful only after someone checks its meaning.',
    'The supplier has a catalogue and a certificate. Samanvaya helps turn them into clear fields, but the supplier reviews those fields before publishing them.', [
    group('Inputs may be combined — form, file and optional import share permission checks',
        node('Fill a simple form', 'Enter product, quantity, price and unit.', 'Validation API + schema-driven browser form', 'Our React/FastAPI code on Cloud Run', 'A versioned business profile defines required fields. Bags might need material and pieces; food might need allergens and kilograms. Begin with fixed profile files; a visual profile editor can come later.', 'human'),
        node('Attach a certificate', 'Choose the company, product or batch that the file describes.', 'Private multipart upload + evidence scope', 'Cloud Storage for bytes; Firestore for metadata', 'The backend checks ownership, file content and configured limits. Planned demo caps: 5 MB and five PDF pages. Uploading does not start extraction automatically.', 'google'),
        node('Import a connected catalogue', 'Read a supplier-selected spreadsheet.', 'MCP import adapter · reviewed draft', 'Google Sheets MCP + ADK client; integration code on Cloud Run', 'An optional extension after the core flow works. Verify account access and compatibility first. Imported rows are drafts until reviewed; no silent replacement of published facts.', 'optional', 'Optional')),
    group('For uploaded documents, extraction is a separate, explicit choice',
        node('Press “Extract fields”', 'Ask the document helper to read this file.', 'Authorized extraction endpoint → AgentService.extract_document', 'Custom Cloud Run tool + Gemini document understanding on Vertex AI', 'This dedicated operation reads the allowed file through the gateway. Normal sourcing never wakes the document helper. It returns proposed fields, page references and uncertainty.'),
        node('Review the suggested fields', '“The expiry date is right. That batch number needs correcting.”', 'Human review + extraction draft', 'Our UI/API + Firestore draft records', 'The supplier can correct fields or enter them manually. The original stays attached. Reading text from a certificate does not prove that the certificate is genuine.', 'human'), arrow='Manual form entry and reviewed imports join here too ↓'),
    group('Publish a version that the buyer’s agents can use',
        node('Publish supplier facts', 'Save revision 1: “6,000 pieces available.”', 'Immutable revision + current-version pointer', 'Firestore transaction', 'Keep who supplied it, who reviewed it, when it was observed/published, expiry if supplied, the profile version and evidence references. Later edits create a new revision.', 'google'))
    ], 'Only published supplier facts feed recommendations. Unpublished imports and extraction suggestions stay drafts.'),
chapter('request', 'Listen to the buyer', 'The buyer can talk naturally, then check what the app understood.',
    'The buyer says, “I need five thousand bags.” Samanvaya listens and writes a small requirement card. The buyer can correct it before the team starts searching.', [
    group('Voice route — a two-way conversation',
        node('Capture microphone audio', 'The browser listens only while the microphone is on.', 'Audio relay; capture/playback run in browser AudioWorklet', 'Browser code we build/reuse; UI served by Cloud Run', 'Reuse reviewed audio plumbing from Google’s sample. Start/stop controls, permission states and playback cleanup are still application work.', 'human'),
        node('Open an authorized voice connection', 'Check the person before opening a paid AI session.', 'WebSocket adapter · /ws/v1/live', 'FastAPI WebSocket on Cloud Run', 'Allowlisted Origin and first-message token verification come before connecting to Gemini. Bound audio buffers, session time and reconnect attempts. Credentials never go in the URL.'),
        node('Listen and speak naturally', 'Understand speech and produce a spoken response.', 'Realtime multimodal model session', 'Gemini Live API on Vertex AI', 'Gemini supplies the audio model. Configure transcripts and test language switching and interruption. Supported models and locations must be tested in the project; do not promise perfect noise removal.', 'google')),
    group('Text route skips the audio boxes; both routes meet here',
        node('Check the requirement card', 'Product: cotton bags · quantity: 5,000 pieces · destination and date.', 'Structured input + human confirmation', 'Our UI/API on Cloud Run', 'Typed input can fill this same card. The app asks for missing units or dates instead of guessing. Voice corrections update the card; speech alone cannot approve a purchase or draft.', 'human'),
        node('Save the request and start a run', 'Give this exact request a version number.', 'Versioned requirement + persisted run', 'Firestore + Cloud Run execution', 'Save the requirement, create a planned run, open its progress stream, then execute. Text work is awaited in the active request with a proposed 60-second limit. Changes supersede old runs.', 'google'))
    ], 'The browser, voice session and text request all use the same permissions, supplier data and approval rules. The planned voice demo lasts about three minutes, with a five-minute application cap.'),
chapter('agents', 'Meet the helper team', 'One manager coordinates a few specific jobs.',
    'Think of a helpful teacher assigning work. One helper finds suppliers. Another reads evidence. If there is a shortage, a third checks alternatives. Each reports facts back to the manager.', [
    group('The manager receives a checked request',
        node('Manager assigns small jobs', '“Find enough bags and show the supporting evidence.”', 'Orchestrator · AgentService.run_sourcing', 'Google ADK library inside Cloud Run + Gemini on Vertex AI', 'ADK is a library, not another server to create. Samanvaya supplies the roles, tool permissions and task limits. Multiple jobs do not require multiple deployed machines.'), arrow='Assign tasks to the relevant specialists ↓'),
    group('Specialists — run only when their inputs and tasks are ready',
        node('Supplier helper', 'Find published offers that could fit.', 'Catalogue search task', 'Our ADK task on Cloud Run; Firestore through the gateway', 'Reads permitted, published supplier facts and returns offer IDs, source versions, quantities and unknowns. It does not discover stock by searching the public web.'),
        node('Evidence helper', 'Check what the attached evidence actually covers.', 'Evidence evaluation task', 'Our ADK task + Gemini when needed; authorized storage reads', 'Checks scope, dates, missing fields and cited pages. Supplier-confirmed evidence is not independent certification. It cannot see another workspace’s documents.'),
        node('Alternatives helper', 'If the first supplier cannot meet the need, check another option.', 'Conditional alternative-search task', 'Our ADK task on Cloud Run + Gemini when useful', 'Uses the same constraints and sources. Proposed substitutions must be shown to the buyer. If no acceptable choice exists, return “no match,” not an invented supplier.'), arrow='A specialist requests data; it cannot bypass the gate ↓'),
    group('Every data tool passes through the same gate',
        node('Permission-aware tool gateway', 'Check permission before every data read.', 'ToolGateway · search_offers / read_evidence / read_document', 'Our Python code on Cloud Run → Firestore / Cloud Storage', 'The server injects a verified RequestContext. The model cannot choose its own tenant. This is our Python interface, not Google Cloud API Gateway or an MCP server.', 'gate'), arrow='Only an allowed read reaches these stores ↓'),
    group('Data stores — use whichever source the permitted tool needs',
        node('Read published facts', 'Fetch the exact supplier revision and evidence labels.', 'Authorized record read', 'Firestore through our gateway', 'Only published records in the permitted workspace are eligible. Preserve the source IDs, revisions, timestamps and uncertainty in the returned result.', 'google'),
        node('Read permitted originals', 'Fetch a specific certificate only when needed.', 'Authorized object read', 'Cloud Storage through our gateway', 'File IDs resolve to server-chosen paths. The tool returns allowed content to its caller; it does not hand the model unrestricted bucket access.', 'google'), arrow='Results return: store → gateway → requesting specialist → manager ↑'),
    group('After the manager receives the specialist reports',
        node('Check numbers and return the proposal', '3,000 pieces cannot satisfy a request for 5,000.', 'Deterministic validation + SourcingProposal', 'Python Decimal/integer arithmetic on Cloud Run; Gemini explains', 'Code checks quantities, compatible units, money and mandatory constraints. Missing freight or delivery remains unknown. The manager assembles the results and speaks politely to the buyer.'))
    ], 'The document helper is separate: it runs only after an explicit extraction request in the supplier journey. No purchase, reservation or publication tool is given to the sourcing team.',
    note='Arrows show delegation and tool requests. Each tool returns its result to its caller; specialist reports return to the manager. Independent tasks may run concurrently within configured limits.'),
chapter('activity', 'Show the real work', 'The buyer sees a scoreboard of actions, not the model’s private thoughts.',
    'When a helper starts checking a supplier, the app records that fact. When it finishes, the app records the result. Those records make the visible bots move and update the activity list.', [
    group('From real work to a visible update',
        node('Record a task fact', '“Supplier check started.” Later: “3,000 pieces found.”', 'Structured event · EventDraft', 'Our agent code on Cloud Run', 'Events describe assignments, starts, filtered tool calls, handoffs, results and failures. No hidden prompts, private reasoning, credentials or raw documents go into the buyer feed.'),
        node('Save the event first', 'Number the update so it can be found again.', 'Durable event log · per-run sequence', 'Firestore run/events records', 'The product module adds workspace, event ID, timestamp and sequence. A refresh can read saved events. Only authorized workspace users can see them.', 'google'),
        node('Send it to the browser', 'Deliver each update as it happens.', 'Server-Sent Events · authenticated fetch stream', 'Our FastAPI stream on Cloud Run', 'SSE is a one-way stream of updates. The browser reconnects after the last sequence and ignores duplicates. Replaying events does not run tools again.'),
        node('Update the bot and task card', 'The bot works, reports, waits or shows a retry button.', 'Event API; browser maps events to visible states', 'Our React UI served by Cloud Run; pre-rendered local assets', 'Show task title, parent/recipient, source references and safe result summary. Planned is different from started. Reduced-motion users get the same information as text. No cloud GPU is required.', 'human'))
    ], 'The task record is the truth. Animation reflects that record; it never invents a successful “swarm.” Operational logs are separate from this buyer-facing feed.'),
chapter('approval', 'Handle change and approval', 'A decision is safe only if the facts are still current.',
    'The first supplier had 6,000 bags. Now they publish 3,000. The old recommendation is out of date. Samanvaya must show the shortage and check another option before the buyer approves a fresh draft.', [
    group('A supplier changes the source',
        node('Publish a new stock revision', '6,000 → 3,000 pieces.', 'Source version update', 'Firestore publication transaction', 'Keep revision 1 as history and point to revision 2 as current. Source changes make affected proposals stale. Requirement edits have the same superseding effect.', 'google'),
        node('Stop the old approval', '“This result changed. Please review again.”', 'Invalidation + optimistic concurrency check', 'Our Cloud Run rules + Firestore current-version reads', 'Emit visible stale/invalidation events. Even if a UI misses an event, the final transaction must reject the old versions. A recheck uses the agents from the previous chapter.', 'gate')),
    group('After a fresh comparison',
        node('Review the precise draft', 'See supplier, quantity, evidence, changes and unknown terms.', 'Approval review bound to proposal hash + versions', 'Our React/FastAPI code + Firestore approval record', 'Prepare an approval with a five-minute proposed expiry. The buyer explicitly clicks to confirm this specific saved draft. A suggestion from an agent is not approval.', 'human'),
        node('Check and save together', 'Either all checks pass, or nothing is saved.', 'Atomic transaction + scoped idempotency key', 'Firestore transaction, executed by our backend', 'Re-read mutable current-version pointers, membership, expiry and the exact approved payload. Concurrent changes cause rejection/retry under the rules. The same valid retry key cannot create a second draft.', 'gate')),
    group('Two possible outcomes',
        node('Changed or expired: ask again', 'Show the changed facts and prepare a fresh review.', '409 stale conflict / 410 expired approval', 'Our API on Cloud Run', 'Do not silently substitute a supplier or save a draft. A previously saved historical draft can become stale; it stays marked as history.', 'gate'),
        node('Valid: one draft is saved', 'A quotation request is ready for later use.', 'RFQ draft persistence', 'Firestore', 'Nothing is sent, reserved or bought. This demonstration ends at a buyer-approved saved draft. Consequential actions would need their own explicit approval flow.', 'google'))
    ], 'Try the teaching example below. It is a local illustration of the intended checks, not a connection to live data.', simulation=True),
chapter('storage', 'Look inside the cupboards', 'Firestore keeps organized facts. Cloud Storage keeps the actual files.',
    'Imagine a notebook with labelled drawers, plus a locked cupboard for large documents. Every drawer belongs to a particular business workspace.', [
    group('Record groups — these are drawers, not a sequence of operations',
        node('People and businesses', 'Who belongs here? Which supplier can each person manage?', 'members · suppliers · workspace ownership', 'Firestore', 'Planned paths: workspaces/{wid}/members/{uid} and suppliers/{sid}. Membership stores trusted roles and permitted supplier IDs. One business’s records stay separate from another’s.', 'google'),
        node('Published catalogue', 'What is available, in what unit, according to which revision?', 'offers + immutable revisions + profile version', 'Firestore', 'Store product attributes, decimal quantity, unit, integer minor-unit price, currency and price basis; preserve unknown delivery/freight/tax. Include source times, reviewer and evidence references. Some fields need agreed extensions to today’s minimal Offer type.', 'google'),
        node('Document labels', 'Who owns this file, and which product or batch does it support?', 'File metadata + extraction draft', 'Firestore', 'Store private object reference, hash, content type, supplier, scope, receipt time and source revision. Extraction drafts add suggested fields, source pages and uncertainty. Metadata is not the file itself.', 'google'),
        node('Original documents', 'The actual PDF or image, kept private.', 'Object storage · authorized byte reads', 'Cloud Storage', 'File bytes live here. The backend selects workspace/supplier object paths and checks access before returning a file. A raw storage URL is not a public evidence link.', 'google'),
        node('Requests and task history', 'What was asked? What did each helper do?', 'requests · runs · runs/{id}/events', 'Firestore', 'Requirements have versions. Runs link to one requirement version. Events have sequence numbers and source revisions so the UI can replay actual activity without repeating actions.', 'google'),
        node('Reviews and saved drafts', 'What exact decision did the buyer approve?', 'approvals · drafts · idempotency records', 'Firestore', 'Store the approved snapshot, payload hash, current-source bindings, expiry and outcome. Keep the saved draft distinct from any future sent request or order.', 'google'))
    ], 'Browser clients do not get unrestricted database access. The backend checks tenant permissions even though it uses Google IAM to reach the database.'),
chapter('mcp', 'Connect a supplier’s tools', 'MCP is a standard plug for reading another system’s tools.',
    'A supplier may already keep their catalogue in Google Sheets. An optional connector can bring selected rows into the same review-and-publish flow, so they do not have to type everything again.', [
    group('Optional route — evaluate after the core workflow works',
        node('Connect an allowed source', 'The supplier authorizes a specific account and catalogue.', 'Connector authorization + source allowlist', 'Google OAuth / Workspace controls + our connection records', 'Verify available account access, scopes and setup requirements. Bind the connection and selected sources to the correct supplier/workspace. A connection alone does not grant publication permission.', 'optional', 'Optional'),
        node('Read the selected catalogue', 'Use the standard plug to ask for the permitted rows.', 'MCP client → MCP server', 'ADK McpToolset → managed Google Sheets MCP', 'Prefer Google’s managed connector over writing a new server. Test client/server compatibility and only enable the read operations needed. MCP is not required for our internal agent-to-agent calls.', 'optional', 'Optional'),
        node('Make an import draft', 'Map columns, check units, keep the source and show errors.', 'Import mapping + validation + provenance', 'Our Cloud Run code + Firestore drafts', 'MCP provides connectivity. We build the business mapping and permission rules. External content remains untrusted input. Source changes do not silently overwrite published records.', 'optional', 'Optional'),
        node('Supplier reviews and publishes', 'The same final check as a manual upload.', 'Human publication + revision creation', 'Our UI/API + Firestore transaction', 'Once published, these facts enter the normal sourcing flow. Google Drive certificate import is a possible later connector. Manual form/file entry remains available if MCP setup is blocked.', 'optional', 'Optional'))
    ], 'The current plan has no implemented MCP connection. Google Sheets is the first candidate; it must pass access, scope, compatibility and cost checks. The vendor catalogue is only a discovery list.',
    note='Google Workspace and ADK are in the Google ecosystem, but neither should be described as another Cloud Run service we must deploy.'),
chapter('delivery', 'Get the app onto the internet', 'Build the app once, put it in a box, and let Google run that box.',
    'Development is like writing and checking a recipe. Deployment is delivering that checked recipe as a ready-to-run package. It is separate from a buyer’s sourcing request.', [
    group('Development and checks',
        node('Write and test locally', 'Change a small piece and check that it works.', 'Local development · React/Vite + FastAPI', 'No GCP service required for scaffold tests', 'The frontend and backend run in separate local terminals. Fake model/data adapters keep ordinary tests offline. Real model smoke tests are separately invoked and may cost money.', 'custom', 'Foundation exists'),
        node('Review the code change', 'Save the change and let someone check it.', 'Git branch + pull request + CI', 'GitHub + GitHub Actions; not a Google service', 'CI runs frontend and backend checks. A merge/push to the configured main branch can trigger deployment. GitHub CI and Cloud Build are separate systems.', 'custom', 'Foundation exists'),
        node('Test and build the package', 'Run checks, then package the app.', 'Container build · continuous delivery trigger', 'Cloud Build', 'The configured GitHub connection triggers Cloud Build. The Docker build repeats application tests and creates one image containing the built React UI and FastAPI backend.', 'google', 'Foundation exists')),
    group('Store and run the package',
        node('Store the exact package', 'Give each build its own identifiable box.', 'Container image registry', 'Artifact Registry', 'A versioned image identifies what was built. It can be deployed without rebuilding unrelated parts of the application.', 'google', 'Foundation exists'),
        node('Run the application', 'Serve the website and answer API requests.', 'Managed container hosting + service revision', 'Cloud Run', 'One service hosts the web files, product API, agent code and voice adapter. Firestore, Storage, Firebase and Gemini are separate services it calls. The app skeleton is deployed; planned workflows are not.', 'google', 'Foundation exists'),
        node('Check it and recover if needed', 'Try the changed journey; return to a known-good version if it fails.', 'Smoke test + revision rollback', 'Cloud Run revisions + Cloud Logging', 'Ping proves basic routing; it does not prove auth, tenant isolation, voice or approvals. Test the actual journey. Rollback must also respect any data changes.', 'custom', 'Partly configured'))
    ], 'No new server per agent, and no cloud GPU for the cute bots. Render visual assets locally and deliver the lightweight results as application files.'),
chapter('operations', 'Keep it reliable and affordable', 'Give the app a small keyring, a diary and sensible limits.',
    'A good helper has only the keys it needs, tells you when something went wrong, and stops when its allowance is used. These are operating rules around every journey.', [
    group('Four controls around the application',
        node('Use the right service identity', 'The app gets a small keyring; the build system gets a different one.', 'Workload identity + least-privilege IAM', 'Cloud Run / Cloud Build service accounts + Google IAM', 'Runtime reads/writes permitted data and calls allowed models. Build identity builds/deploys. Do not give agents deployment or project-admin tools. Never put private credentials in browser code.', 'gate'),
        node('Record useful diagnostics', 'Know which operation failed and how long it took.', 'Structured operational logs', 'Cloud Logging', 'Log operation, opaque request/run ID, duration, status and safe usage counts. Exclude tokens, private documents, raw audio and full transcripts. This is different from the buyer’s public task timeline.', 'google'),
        node('Bound work and spending', 'Do a small amount of work, then stop or ask to retry.', 'Timeouts + quotas + concurrency + usage controls', 'Our Cloud Run code + service scaling + Cloud Billing budgets', 'Initial design: min instances 0/max 2; text/extraction 60 seconds; voice capped at five minutes; four model calls/eight data-tool calls per text run and task concurrency two. These are app limits to implement, not free Google allowances. Budget alerts do not stop spending.', 'gate'),
        node('Recover honestly', 'Show “unavailable” when a dependency fails, and preserve completed work.', 'Cancellation + persisted status + replay', 'Our Cloud Run code + Firestore', 'Await bounded work within the active request. Do not start an in-memory job and assume it will finish after the response. A longer durable job would need an explicit queue/worker design, such as Cloud Tasks, later.', 'custom'))
    ], 'The first release does not need Kubernetes, five agent servers, a cloud rendering GPU or an extra orchestration framework alongside ADK.'),
]

sources = [
    ('Application baseline and planned scope', '../../README.md'),
    ('Product architecture', '../../docs/architecture.md'),
    ('API and event contracts', '../../contracts/README.md'),
    ('Firebase: verify identity tokens', 'https://firebase.google.com/docs/auth/admin/verify-id-tokens'),
    ('Firestore: server access uses IAM', 'https://docs.cloud.google.com/firestore/native/docs/security/iam'),
    ('Gemini Live: audio capabilities', 'https://docs.cloud.google.com/gemini/platform/models/live-api'),
    ('Gemini: document understanding', 'https://docs.cloud.google.com/gemini/platform/models/capabilities/document-understanding'),
    ('Google ADK: MCP integration', 'https://adk.dev/mcp/'),
    ('Google: supported managed MCP servers', 'https://docs.cloud.google.com/mcp/supported-products'),
    ('Cloud Run: WebSocket request lifecycle', 'https://docs.cloud.google.com/run/docs/triggering/websockets'),
    ('Cloud Billing: budgets and alerts', 'https://docs.cloud.google.com/billing/docs/how-to/budgets'),
]

glossary = [
    ('Frontend', 'The screens and buttons a person uses.', 'React in the browser; files served by Cloud Run'),
    ('Backend / API', 'The application’s service desk: checks and handles requests.', 'Our FastAPI code on Cloud Run'),
    ('Authentication', 'Prove who signed in.', 'Firebase Authentication'),
    ('Authorization', 'Decide what that person may access.', 'Our backend rules + Firestore membership records'),
    ('Tenant / workspace', 'One business’s separate data area.', 'Our record structure and checks in Firestore / Cloud Run'),
    ('Database', 'An organized notebook of small records.', 'Firestore'),
    ('Object storage', 'A cupboard for the actual PDF/image files.', 'Cloud Storage'),
    ('Agent', 'A software helper with a task, instructions and allowed tools.', 'Our ADK code + Gemini; not a separate server by default'),
    ('Orchestrator', 'The manager that assigns jobs and combines their results.', 'ADK library inside our Cloud Run app'),
    ('Tool gateway', 'The controlled doorway from an agent to business data.', 'Custom Python code on Cloud Run'),
    ('Model inference', 'Ask an AI model to interpret, extract or explain.', 'Gemini on Vertex AI'),
    ('WebSocket', 'A connection that carries audio/messages in both directions.', 'Our Cloud Run adapter connects the browser to Gemini Live'),
    ('SSE / event stream', 'A one-way stream of progress updates to the screen.', 'Our FastAPI stream on Cloud Run; events stored in Firestore'),
    ('Revision / version', 'A label for the exact set of facts used.', 'Our versioned records in Firestore'),
    ('Transaction', 'Save related changes together only if all checks pass.', 'Firestore transaction + our validation code'),
    ('Idempotency', 'A retry does not accidentally create a second draft.', 'Our retry-key rules + Firestore transaction'),
    ('MCP', 'A standard way for agents to use external tools.', 'ADK client + optional Google Sheets MCP server'),
    ('Container', 'A package holding the app and what it needs to run.', 'Built by Cloud Build, stored in Artifact Registry, run by Cloud Run'),
    ('CI / CD', 'Automatically check code and deliver an application version.', 'GitHub Actions checks; Cloud Build builds/deploys'),
    ('Observability', 'See failures, timing and resource use.', 'Cloud Logging and optional Cloud Monitoring'),
]

payload = dict(chapters=chapters, sources=sources, glossary=glossary)
(HERE / 'architecture.json').write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
template = (HERE / 'template.html').read_text(encoding='utf-8')
data = json.dumps(payload, ensure_ascii=False).replace('</', '<\\/')
(HERE / 'index.html').write_text(template.replace('/*ARCHITECTURE_DATA*/', data), encoding='utf-8')
print(f'Built {len(chapters)} chapters, {sum(len(g["nodes"]) for c in chapters for g in c["groups"])} labelled stages.')
