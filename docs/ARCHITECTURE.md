# Architecture and event lifecycle

## Why AG-UI?

Before AG-UI, an agent developer might stream JSON lines or SSE messages like `{event: "searching"}` and `{event: "done"}`, defining custom frontend/backend conventions. SSE and WebSockets are transports. AG-UI standardizes **semantic events** for agent lifecycle, text, tools, and state, making compatible clients and agent servers more reusable.

## Components

- **React UI (`frontend/src/App.tsx`)**: handles input, renders the timeline, report, event log, state, and trace export.
- **HttpAgent (`@ag-ui/client`)**: manages the AG-UI request/response and consumes protocol events.
- **FastAPI (`backend/main.py`)**: accepts `RunAgentInput` and emits streamed `EventEncoder` frames.
- **Deterministic workflow**: intentionally uses *local, curated examples*, performs simulated tool operations, and streams a sample report. This is not AI inference or web research.

## Wire lifecycle

```mermaid
sequenceDiagram
    actor User
    participant UI as React UI
    participant Client as @ag-ui/client
    participant Server as FastAPI
    User->>UI: Enter comparison topic
    UI->>Client: Run with user message
    Client->>Server: POST /agent (RunAgentInput)
    Server-->>Client: RUN_STARTED
    Server-->>Client: STATE_SNAPSHOT
    loop Three simulated tools
      Server-->>Client: STATE_DELTA
      Server-->>Client: TOOL_CALL_START
      Server-->>Client: TOOL_CALL_ARGS (two chunks)
      Server-->>Client: TOOL_CALL_END
      Server-->>Client: TOOL_CALL_RESULT
      Server-->>Client: STATE_DELTA
    end
    Server-->>Client: TEXT_MESSAGE_START
    loop Many text deltas
      Server-->>Client: TEXT_MESSAGE_CONTENT
    end
    Server-->>Client: TEXT_MESSAGE_END
    Server-->>Client: STATE_DELTA (100%)
    Server-->>Client: RUN_FINISHED
    Client-->>UI: Display results and metrics
```

### Failure mode

Set Inject failure to ON. The `compare_options` step emits a state failure update followed by `RUN_ERROR`, and **never** emits `RUN_FINISHED`. The UI exposes the protocol error. This makes a good LinkedIn demo of the importance of terminal lifecycle events.

### State update example

Initially the server emits:

```json
{"type":"STATE_SNAPSHOT","snapshot":{"topic":"Compare FastAPI, Flask and Django","stage":"Preparing research","progress":0,"status":"running","sources":0,"demoMode":true}}
```

Later it emits:

```json
{"type":"STATE_DELTA","delta":[{"op":"replace","path":"/progress","value":30},{"op":"replace","path":"/sources","value":1}]}
```

The frontend applies relevant patches to its progress and stage indicators.

### Security and honesty

Offline simulation uses local data. Live mode sends the topic to the configured provider and uses read-only public GitHub metadata. Do not expose it publicly without authentication, rate limiting, transport security, production CORS settings, and safeguards for real tools. The current demo is deliberately localhost-only.

## Live workflow

The frontend selects the FastAPI /agent/live endpoint for Live AI agent mode. The AG-UI LangGraph adapter streams lifecycle, state, tool and text events. The graph checks returned repository evidence and citations before ending in RUN_FINISHED. See the [live setup](LIVE_AGENT.md) and [verification report](LIVE_LLM_TEST_REPORT.md).
