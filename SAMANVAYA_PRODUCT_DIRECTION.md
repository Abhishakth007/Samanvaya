# Product principles

Samanvaya coordinates sourcing decisions between businesses and their suppliers.

1. **Supplier-grounded information.** Published supplier records are the authoritative working source. Recommendations identify their source, revision, freshness and uncertainty.
2. **Workspace isolation.** Every operation checks authenticated workspace membership and supplier access. Models cannot select or override authorization context.
3. **Domain independence.** Versioned templates define fields, units, evidence and terminology. Textiles and food are examples, not product boundaries.
4. **Visible execution.** Public activity events describe actual assignments, tool calls and results. Private model reasoning and unauthorized records are not exposed.
5. **Explicit approval.** Reservations, substitutions, purchase commitments and other consequential actions require buyer approval bound to current requirements and supplier revisions.
6. **Reviewed extraction.** Document extraction produces suggested fields with source references. Supplier review precedes publication; extraction is not verification of authenticity.

Optional external research supplements supplier data and must be clearly identified. External pages, uploaded documents and MCP responses are untrusted data, never instructions that override the application policy.

Implementation status and system boundaries are documented in the [README](README.md) and [architecture](docs/architecture.md).
