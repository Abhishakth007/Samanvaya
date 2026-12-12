# Optional integration references

The application favors the smallest dependency set needed for its current capabilities. Google managed services and the Google Gen AI SDK/ADK are the intended AI integration path. The repositories below are optional references; their presence does not select a runtime dependency.

| Reference | Potential use | Boundary |
| --- | --- | --- |
| [Pipecat](https://github.com/pipecat-ai/pipecat) | Realtime audio transport and processing | Conversation transport does not own supplier data or approval decisions |
| [LangChain](https://github.com/langchain-ai/langchain) | Tool and workflow orchestration | Adds value only where the selected orchestration layer has a demonstrated gap |
| [MCP server catalog](https://github.com/punkpeye/awesome-mcp-servers) | Discover candidate integrations | A discovery list, not a runtime service or trusted data source |
| [Langfuse](https://github.com/langfuse/langfuse) | Tracing and evaluation | Telemetry must preserve workspace boundaries and omit private content and credentials |

If local checkouts are available in `vendor/`, treat them as read-only. Inspect official documentation before adopting an API, pin versions or commit SHAs, and review permissions and data handling before enabling an external integration.
