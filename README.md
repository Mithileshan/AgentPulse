# AgentPulse

AgentPulse is a local dashboard for inspecting the [Agent–User Interaction Protocol (AG-UI)](https://docs.ag-ui.com/). It shows what an agent did, what each tool returned, and how the final answer arrived. A React client consumes typed AG-UI events streamed by FastAPI over Server-Sent Events (SSE).

| Mode | What runs |
| --- | --- |
| **Offline simulation** | A deterministic workflow streams tool events, JSON Patch state updates, and a report from curated examples. It runs without model credentials or live search. |
| **Live AI agent** | A LangGraph workflow uses a configured, tool-capable OpenAI-compatible model to search for or look up public GitHub repositories. It streams a comparison with citations checked against the retrieved repository URLs. |

## Run locally

Use **Python 3.10+** and **Node.js 20.19+ or 22.12+** with npm. From the repository root:

```bash
python launch.py
```

On Windows, use `py launch.py` if `python` is unavailable. The launcher installs dependencies in `.venv` and `frontend/node_modules`, starts both loopback services, and opens [the dashboard](http://127.0.0.1:5173). The first install requires internet access. Use `python launch.py --skip-install` on subsequent runs and Ctrl+C to stop both services.

1. In **Offline simulation**, choose **Compare FastAPI, Flask and Django** and run the workflow.
2. Open a tool result in **Event stream inspector** to inspect the actual event JSON. Use **Export trace** to save the run.
3. Toggle **Inject failure** and rerun to see a deliberate tool failure terminate with `RUN_ERROR`.

For a real comparison, configure a model using the [live setup guide](docs/LIVE_AGENT.md). Select **Live AI agent** and ask it to look up `fastapi/fastapi` and `pallets/flask`, compare them for a small API, and cite both. This mode sends your topic to the configured provider and uses public GitHub metadata. Results and latency vary across models and runs.

## Architecture

```mermaid
flowchart LR
    UI["React dashboard / HttpAgent"]
    API["FastAPI / AG-UI SSE"]
    Offline["Curated offline workflow"]
    Live["LangGraph live workflow"]
    Model["OpenAI-compatible model"]
    GitHub["Public GitHub REST metadata"]
    UI -->|RunAgentInput| API
    API --> Offline
    API --> Live
    Live --> Model
    Live --> GitHub
    API -->|Lifecycle, tool, state, and text events| UI
```

- `backend/` contains the FastAPI service, deterministic scenarios, live graph, read-only GitHub tools, and Python tests.
- `frontend/` contains the React dashboard, AG-UI client integration, and Playwright tests.
- `docs/` contains the [architecture](docs/ARCHITECTURE.md), [live setup](docs/LIVE_AGENT.md), [verification evidence](docs/LIVE_LLM_TEST_REPORT.md), and original screenshots.

## Tests

After dependencies are installed, run the backend suite from the repository root:

```powershell
.\.venv\Scripts\python.exe -m pytest backend/tests -q
```

On macOS and Linux, use `.venv/bin/python`. In a second terminal with both services running, run the frontend checks:

```bash
cd frontend
npm run build
npx playwright install chromium
npm run test:e2e
```

Verified on November 28, 2026: 22 backend tests, 8 Playwright tests, and a successful production frontend build. The browser suite covers streamed success, an injected failure, navigation, and recovery after reconnecting. It uses fixtures for live-mode behavior.

## Results

These original LinkedIn captures show a completed **Live AI agent** run comparing FastAPI and Flask through two public GitHub lookups. The inspector displays the tool result payload, and the response cites both repositories. The counts, timing, and GitHub statistics shown belong to the captured run. See the [live verification report](docs/LIVE_LLM_TEST_REPORT.md) for the local model and verification method.

### Completed dashboard

![AgentPulse dashboard after a completed live comparison, showing the execution timeline, telemetry, and terminal RUN_FINISHED event](docs/linkedin-assets/01-agentpulse-dashboard.png)

### Event inspector

![AG-UI tool lifecycle events and the JSON payload for a public Flask repository lookup](docs/linkedin-assets/02-agui-event-inspector.png)

### Streamed answer

![AgentPulse live answer comparing FastAPI and Flask with both GitHub repository URLs](docs/linkedin-assets/03-live-ai-response.png)

### Architecture view

![AgentPulse architecture view showing how the dashboard, server, and agent communicate](docs/linkedin-assets/04-architecture.png)

## Managed executions

Run one local Uvicorn worker. Open **Managed runs** below the dashboard to queue the current topic, approve, inspect or cancel. The existing direct AG-UI demo and live endpoints remain independent and do not require approval. Use the managed API for history.

POST /runs with {"topic":"Compare FastAPI and Flask","mode":"offline","approval":true}. Live jobs always wait for approval. POST /runs/{id}/approve or /cancel under the same run. GET /runs lists the last 100 jobs. GET /runs/{id} returns the ordered event log, including state changes and tool results. GET /runs/{id}/events streams SSE. Send Last-Event-ID to replay only later frames. The final status notification is separate from numbered AG-UI frames.

SQLite defaults to .local-agent/runs.sqlite (override AGENTPULSE_DB). Treat this as private local data. No multi-user authorization is provided. Restart marks abandoned running jobs interrupted. Pending approvals survive restart. LangGraph checkpoints remain in memory and do not resume interrupted workflows. GitHub reads retry transient transport errors and 502/503/504 up to twice. Managed execution has a five-minute deadline.

Build the backend with docker build -t agentpulse . and run docker run --rm -p 127.0.0.1:8000:8000 -v agentpulse-data:/data agentpulse. Run the frontend separately as above.

## Windows verification

All 25 backend tests passed, including the HTTP disconnect and replay test. EvalBench matched the expected answer and tool sequence for the frameworks case against the running offline simulation. A separate live request to `/agent/live` used llama.cpp with local Qwen3 4B. It made two GitHub tool calls and emitted `RUN_FINISHED` with citations to fastapi/fastapi and pallets/flask.

The production build and all 10 Chromium tests passed on Windows. The managed run tests cover approval, reconnecting after a numbered event, and cancellation.

![Completed managed run and event history](docs/managed-completed.png)

## Approval boundary

Set AGENTPULSE_MANAGED_ONLY=1 before starting the backend to omit direct POST /agent/live. Use the managed runs API for live research in this mode. The direct live tab requires the default configuration. Offline simulation remains available. A live job waits for approval before provider or tool execution. Approval is a workflow control, not user authentication. Use one worker on a trusted loopback network. Do not expose history, cancellation or approval publicly. Restart marks unfinished computation interrupted. Numbered events remain available for replay.
