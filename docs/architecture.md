# Architecture

This document describes the intended product architecture. The current implementation and its limits are described in the [README](../README.md).

## Runtime

One Cloud Run service hosts the built React interface and FastAPI. Buyer and supplier areas share the application but have separately authorized capabilities. URL paths and hidden controls do not establish permission.

```mermaid
flowchart LR
    UI[Buyer and supplier interface] --> API[Product API]
    API --> Auth[Firebase Authentication]
    API --> DB[Firestore]
    API --> Files[Private Cloud Storage]
    API --> Intelligence[Intelligence module]
    Intelligence --> Gemini[Gemini on Vertex AI]
    Intelligence --> Gateway[Authorized tool gateway]
    Gateway --> DB
    API -->|List, update or hide| Market[Marketplace listings in Firestore]
    Gateway -->|Buyer discovery| Market
    Gateway --> Files
    Gateway --> Events[Persisted activity events]
    Events --> UI
```

## Product module

The product module verifies identity and membership, validates business inputs, publishes immutable supplier revisions, stores requests and activity, and handles approval transactions. Firestore server access uses IAM, so application authorization remains required even when client database rules deny access.

The `ToolGateway` exposes authorized search, evidence/document reads and public event publication. The product module supplies the intelligence module with the caller’s verified context.

## Private workspaces and marketplace discovery

An offer belongs to its supplier in one workspace. Publishing a new offer makes it available to authorized buyers there. Existing offers without a listing flag remain private. Owners can grant workspace roles for private collaboration. A verified buyer can search the global marketplace from their own workspace without joining any supplier’s workspace.

**Supplier publication.** A supplier with access to the published offer explicitly lists or hides it in a separate revision-checked operation. Listing creates a limited copy in the marketplace index. Later published edits refresh that copy, including price and stock. Hiding removes it while leaving the workspace offer published. The service updates the index and supplier revision in the same transaction. Neither drafting by voice nor publishing a new product grants marketplace visibility.

**Buyer discovery.** The catalogue picker, conversational preview and sourcing runs combine authorized workspace offers with eligible marketplace entries. The service removes the buyer’s own supply and duplicates, keeping the workspace view when the same offer is listed. It uses supplier affiliations and record provenance for exclusions. Switching roles or workspaces does not turn the caller’s own stock into a recommendation.

**Disclosure.** Marketplace buyers see supplier and product names, profile, stock and unit, price and currency, lead time and dates. The index uses opaque references for identity and revision checks. The buyer view excludes private workspace identifiers, attributes, contact details, evidence and documents. A listing grants no access to the supplier’s workspace or files. Marketplace offers cannot satisfy requirements for linked evidence.

## Intelligence module

The intended manager coordinates supplier search, evidence checks and alternatives. A separate document operation produces extraction drafts only when explicitly invoked. These are logical tasks within the service, not separate cloud deployments.

Python coordinates tasks within each run. The Google Gen AI SDK connects to Gemini for language, document and live audio capabilities. ADK remains an optional extension. The product module reads a supplier's own inventory over MCP as a deterministic data source: application code makes one read-only tool call, validates the result and returns unsaved rows for supplier review. Models do not call MCP tools. Deterministic application code checks quantities, prices, evidence requirements and source versions. Models return proposals, never purchase authorization.

The direct SDK choice and model authority boundary are recorded in [ADR 0001](decisions/0001-gemini-integration-boundary.md).

The exact model, SDK versions and model location must be validated in the deployment project before enabling paid calls. Documented capabilities are not proof of project access or application correctness.

## Data and provenance

Records are scoped under a workspace. Core collections include memberships, supplier profiles, offers and immutable revisions, private file metadata, extraction drafts, buyer requests, runs/events, approvals and saved drafts. File bytes reside in Cloud Storage rather than Firestore.

Every published offer carries its supplier identity, profile version, source revision and relevant timestamps. Missing costs and evidence remain unknown. Updated requirements or supplier revisions invalidate dependent proposals and approvals. The service rechecks a marketplace listing’s visibility, eligibility and revision at review and confirmation. Withdrawing a listing prevents a stale marketplace review from creating a new draft. Explicit approval saves an unsent draft in the buyer’s workspace.

## Integration and lifecycle

The typed interfaces and proposed HTTP endpoints are defined in [contracts](../contracts/README.md). Text execution and extraction are initially bounded to 60 seconds while the request remains active. Events are persisted before streaming and can be replayed without repeating tool actions. Longer durable work requires a separate task/worker design.

The live channel authenticates the session before opening a paid model connection. Voice input uses the same authorized tools and approval rules as text input. Public events contain task facts and result references, not private reasoning.

## Deployment

GitHub CI checks the applications. Cloud Build repeats the tests inside the container build, publishes an immutable image and deploys it to Cloud Run. Configuration uses environment variables and workload identities. Repository examples contain placeholders rather than live account identifiers.

The infrastructure defaults to a private service. Public demo access requires implemented authentication, authorization and usage controls. See [deployment](../infra/README.md) and [security](../SECURITY.md).
