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
    Gateway --> Files
    Gateway --> Events[Persisted activity events]
    Events --> UI
```

## Product module

The product module verifies identity and membership, validates business inputs, publishes immutable supplier revisions, stores requests and activity, and handles approval transactions. Firestore server access uses IAM, so application authorization remains required even when client database rules deny access.

The `ToolGateway` exposes authorized search, evidence/document reads and public event publication. The intelligence module receives verified context rather than constructing authorization from a model response.

## Intelligence module

The intended manager coordinates supplier search, evidence checks and alternatives. A separate document operation produces extraction drafts only when explicitly invoked. These are logical tasks within the service, not separate cloud deployments.

Python coordinates tasks within each run. The Google Gen AI SDK connects to Gemini for language, document and live audio capabilities. ADK and MCP remain optional extensions. Deterministic application code checks quantities, prices, evidence requirements and source versions. Models return proposals, never purchase authorization.

The direct SDK choice and model authority boundary are recorded in [ADR 0001](decisions/0001-gemini-integration-boundary.md).

The exact model, SDK versions and model location must be validated in the deployment project before enabling paid calls. Documented capabilities are not proof of project access or application correctness.

## Data and provenance

Records are scoped under a workspace. Core collections include memberships, supplier profiles, offers and immutable revisions, private file metadata, extraction drafts, buyer requests, runs/events, approvals and saved drafts. File bytes reside in Cloud Storage rather than Firestore.

Every published offer carries its supplier identity, profile version, source revision and relevant timestamps. Missing costs and evidence remain unknown. Updated requirements or supplier revisions invalidate dependent proposals and approvals.

## Integration and lifecycle

The typed interfaces and proposed HTTP endpoints are defined in [contracts](../contracts/README.md). Text execution and extraction are initially bounded to 60 seconds while the request remains active. Events are persisted before streaming and can be replayed without repeating tool actions. Longer durable work requires a separate task/worker design.

The live channel authenticates the session before opening a paid model connection. Voice input uses the same authorized tools and approval rules as text input. Public events contain task facts and result references, not private reasoning.

## Deployment

GitHub CI checks the applications. Cloud Build repeats the tests inside the container build, publishes an immutable image and deploys it to Cloud Run. Configuration uses environment variables and workload identities. Repository examples contain placeholders rather than live account identifiers.

The infrastructure defaults to a private service. Public demo access requires implemented authentication, authorization and usage controls. See [deployment](../infra/README.md) and [security](../SECURITY.md).
