# Live AI verification

The supplied LinkedIn screenshots are from a browser run in Live AI agent mode. The saved capture notes identify local Ollama and Qwen3 4B Instruct as the model environment. The FastAPI and Flask comparison used two model-selected public GitHub repository lookups and produced a response with links to both repositories. The [dashboard](linkedin-assets/01-agentpulse-dashboard.png), [tool result](linkedin-assets/02-agui-event-inspector.png), and [streamed response](linkedin-assets/03-live-ai-response.png) are original captures.

Earlier recorded live runs also exercised search for Rich and Textual and exact repository lookups for LangGraph, CrewAI, and PydanticAI. Verification matched the tool-call IDs to the returned payloads, checked cited repository URLs against those payloads, and checked the final AG-UI lifecycle event. These are recorded demonstrations of the live path. They do not measure model accuracy or establish expected latency.

The automated live-path suite uses repeatable HTTP fixtures. A model configuration error, provider timeout, or missing supporting evidence can end a real run with RUN_ERROR. The service does not silently replace a failed live run with a simulated report. Repository metadata and model summaries should be reviewed before relying on them.

## Managed live run metadata (19 December 2026)

A managed live run was executed on Windows with local Ollama and model `qwen3.5:9b-unsloth-iq2-m`. The managed runner stored only safe metadata; no API key or request body was recorded. Summary in [live-run-metadata.json](live-run-metadata.json):

| Field | Value |
|---|---|
| Run ID | `9c11e392b9c44919b95b1f635d9bc074` |
| Mode | live |
| Provider / model | ollama / qwen3.5:9b-unsloth-iq2-m |
| Started (UTC) | 2026-12-19T23:22:17Z |
| Finished (UTC) | 2026-12-19T23:26:03Z |
| Duration | 226039 ms (226.0 s wall clock) |
| Tool calls | 1 (`get_repository_details`) |
| Final status | completed |
| Terminal event | RUN_FINISHED |
| Stored events / replayed events | 177 / 177 |
| Citation `https://github.com/fastapi/fastapi` present | yes |

This is a single local trust-boundary run, not a latency or accuracy benchmark. A cold local reasoning model took about four minutes on this hardware. The model identity comes from the configured alias and the local Ollama model list; the provider field is derived from the loopback base URL (`/v1`).

## Failure states, retries and replay

`backend/tests/test_reliability.py` adds 16 tests. They cover a provider exception during a managed live run, an explicit RUN_ERROR event, transition to the terminal `failed` state, persisted error text and timestamps, terminal SSE output, numbered event replay after failure, safe metadata fields with secret exclusion, and bounded GitHub retries: transient 502/503/504, transport failure and timeout recovery before the limit, termination after exactly three attempts (one initial request plus two retries), and no retry for 401/403/404/429.

The managed status values are `awaiting_approval`, `running`, `completed`, `failed`, `cancelled` and `interrupted`. **Durable event replay is separate from durable workflow computation resumption:** completed and failed numbered events can be replayed after disconnect, and pending approvals survive restart, but LangGraph checkpoints stay in memory, so an interrupted model workflow is marked `interrupted` on restart and does not resume its interrupted computation.
