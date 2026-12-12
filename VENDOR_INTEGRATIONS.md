# Samanvaya vendor integrations

These repositories are read-only references for coding agents. The current starter uses React + FastAPI, with Google managed services planned in the [build guides](docs/guides/00-start-here.md). None of these vendor repositories is a mandatory runtime dependency.

| Repository | Role in Samanvaya | Initial boundary |
|---|---|---|
| [Pipecat](https://github.com/pipecat-ai/pipecat) | Voice-first and realtime interaction pipeline: audio input/output, turn handling and transport integrations. | It handles conversation transport; it does not own supplier truth or procurement decisions. |
| [LangChain](https://github.com/langchain-ai/langchain) | Agent and tool orchestration: structured inputs/outputs, tool calls, routing and workflow composition. | It coordinates work; it does not make unverified supplier data trustworthy. |
| [awesome-mcp-servers](https://github.com/punkpeye/awesome-mcp-servers) | Discovery catalog for possible MCP tools and integrations. | Every candidate server must be reviewed for maintainer trust, permissions, data handling and fit before adoption. The catalog itself is not a server and is not a source of supplier data. |
| [Langfuse](https://github.com/langfuse/langfuse) | Observability and evaluation: traces, costs, latency, agent runs, prompts and quality evaluation. | It observes Samanvaya; it must not become a tenant data bypass or a place to expose secrets. |

## Intended first architecture mapping

> Revision, 2026-12-11: the diagram below is historical. For the Google Hack2skill prototype, use the proposal in `GOOGLE_HACKATHON_ARCHITECTURE.md`: Gemini Live + Google ADK on Cloud Run, with Firestore and Firebase Authentication. Pipecat, LangChain and Langfuse remain optional references, not mandatory dependencies. Their repositories remain read-only.

```text
Buyer voice/message
        ↓
Pipecat interaction pipeline
        ↓
LangChain-based orchestration
        ↓
Supplier-provided data and approved tenant tools
        ↓
Recommendation + provenance + approval gate
        ↓
Langfuse traces/evaluations
```

This is a starting map, not a final architecture. The supplier-provided data layer remains the system of record. MCP may provide a standard tool boundary, but MCP is not the data source.

## Current setup status

- The four repositories have been cloned shallowly under `vendor/` for agent access.
- The workspace does not yet have an application runtime or package manifest, so no framework has been installed as a product dependency yet.
- Langfuse's working tree was narrowed to avoid Windows path-length failures in its large web frontend; its Git repository reference remains available.
- Before implementation, agents should choose the runtime, add only the required packages, and record exact versions/commits here.
