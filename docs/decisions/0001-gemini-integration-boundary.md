# ADR 0001: Gemini integration boundary

## Status

Accepted.

## Context

Samanvaya needs model support for natural-language input, reviewed document extraction and optional live dictation. Supplier eligibility, quantities, prices, evidence requirements, source versions and approval rules affect business decisions and must remain deterministic and testable.

The application already runs one FastAPI service and coordinates manager and specialist activity in Python. The Google Gen AI SDK provides the model calls currently needed. Adding another orchestration framework would increase dependencies and introduce a second workflow abstraction without solving a demonstrated requirement.

## Decision

1. Use the pinned Google Gen AI SDK directly through `intelligence/adapters/gemini.py`.
2. Do not add Google ADK now. Logical manager and specialist tasks remain Python application code.
3. Limit Gemini to these bounded capabilities:
   - extracting a literal product phrase from buyer-provided wording;
   - extracting review suggestions from an explicitly authorized document;
   - optional live dictation through the separately authenticated live channel.
4. Do not give Gemini authority over authentication, workspace selection, supplier access, stock arithmetic, price calculations, unit conversion, eligibility, ranking constraints, approvals, reservations or purchases.
5. Access supplier information only through the server-authorized `ToolGateway`. Model output cannot construct or replace `RequestContext`.
6. Configure project, model and model location explicitly through environment variables. No model call occurs when required configuration is incomplete.
7. Keep normal tests offline with fakes or mocks. Real Vertex AI smoke tests are manual, opt-in and run only after explicit authorization because they require credentials and may consume project credit.
8. Select production model IDs and locations only after a successful smoke test in the intended GCP project.

## Consequences

- The application has one workflow implementation and a small model boundary.
- Deterministic sourcing behavior remains testable without credentials or paid calls.
- Text interpretation can fall back to the original buyer wording when the model is unavailable or returns unusable output.
- Document extraction can fail safely and direct the supplier to manual review.
- A real-project smoke test remains required before model configuration can be considered deployable.

## Revisit when

Reconsider ADK or another orchestration framework only when a measured requirement cannot be met cleanly by the current Python workflow, such as durable multi-process agent execution, framework-specific managed deployment, or an interoperability requirement imposed by the target platform. Any change must preserve the authorization, provenance and approval boundaries above.
