# Live AI verification

The supplied LinkedIn screenshots are from a browser run in Live AI agent mode. The saved capture notes identify local Ollama and Qwen3 4B Instruct as the model environment. The FastAPI and Flask comparison used two model-selected public GitHub repository lookups and produced a response with links to both repositories. The [dashboard](linkedin-assets/01-agentpulse-dashboard.png), [tool result](linkedin-assets/02-agui-event-inspector.png), and [streamed response](linkedin-assets/03-live-ai-response.png) are original captures.

Earlier recorded live runs also exercised search for Rich and Textual and exact repository lookups for LangGraph, CrewAI, and PydanticAI. Verification matched the tool-call IDs to the returned payloads, checked cited repository URLs against those payloads, and checked the final AG-UI lifecycle event. These are recorded demonstrations of the live path. They do not measure model accuracy or establish expected latency.

The automated live-path suite uses repeatable HTTP fixtures. A model configuration error, provider timeout, or missing supporting evidence can end a real run with RUN_ERROR. The service does not silently replace a failed live run with a simulated report. Repository metadata and model summaries should be reviewed before relying on them.
