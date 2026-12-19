"""Official AG-UI 1.0 events over FastAPI SSE, with offline deterministic demo workflows."""
from __future__ import annotations

import asyncio
import json
import uuid
from typing import AsyncIterator

from fastapi import FastAPI, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from ag_ui.core import (
    PROTOCOL_VERSION,
    RunAgentInput,
    RunStartedEvent,
    RunFinishedEvent,
    RunErrorEvent,
    ToolCallStartEvent,
    ToolCallArgsEvent,
    ToolCallEndEvent,
    ToolCallResultEvent,
    TextMessageStartEvent,
    TextMessageContentEvent,
    TextMessageEndEvent,
    StateSnapshotEvent,
    StateDeltaEvent,
)
from ag_ui.encoder import EventEncoder

from .live_agent import register_live_agent
from .scenarios import example_for, match_research

app = FastAPI(title="AG-UI Live Lab", version="1.0.0", description="Offline scenarios and model-driven GitHub research with managed AG-UI runs")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "protocol": "AG-UI 1.0", "mode": "offline-simulation"}


def topic_from_request(data: RunAgentInput) -> str:
    for msg in reversed(data.messages):
        content = getattr(msg, "content", None)
        if isinstance(content, str) and content.strip():
            return content.strip()[:220]
    return "Compare FastAPI, Flask and Django"


def output_text(topic: str) -> str:
    category, intro, observations, recommendation = example_for(topic)
    items = "\n".join(f"{i}. {statement}" for i, statement in enumerate(observations, 1))
    return (
        f"{category}\n\n"
        f"Research question: {topic}\n\n"
        f"{intro}\n\n"
        f"DEMO OBSERVATIONS\n{items}\n\n"
        f"TAKEAWAY\n{recommendation}\n\n"
        "Note: This answer uses local, curated examples; it is NOT a live web search or an LLM-generated research report."
    )


async def emit_run(
    data: RunAgentInput, encoder: EventEncoder, speed: float, failure: bool
) -> AsyncIterator[str]:
    """Yield schema-validated 1.0 event models encoded by the official SDK."""
    def encode(event: object) -> str:
        return encoder.encode(event)

    try:
        topic = topic_from_request(data)
        category, _, observations, _ = example_for(topic)
        yield encode(RunStartedEvent(thread_id=data.thread_id, run_id=data.run_id,
                                     protocol_version=PROTOCOL_VERSION))
        yield encode(StateSnapshotEvent(snapshot={
            "topic": topic, "stage": "Preparing research", "progress": 0,
            "status": "running", "sources": 0, "demoMode": True,
        }))
        tools = [
            ("gather_examples", "Collecting curated local examples", {"topic": topic, "category": category}),
            ("compare_options", "Comparing strengths and tradeoffs", {"options": 3}),
            ("draft_takeaway", "Preparing an actionable takeaway", {"format": "brief"}),
        ]
        for i, (name, label, params) in enumerate(tools):
            tool_id = str(uuid.uuid4())
            yield encode(StateDeltaEvent(delta=[
                {"op": "replace", "path": "/stage", "value": label},
                {"op": "replace", "path": "/progress", "value": 15 + i * 30},
            ]))
            yield encode(ToolCallStartEvent(tool_call_id=tool_id, tool_call_name=name))
            args_json = json.dumps(params, ensure_ascii=False)
            # Split tool arguments to demonstrate genuine incremental TOOL_CALL_ARGS deltas.
            midpoint = max(1, len(args_json) // 2)
            for fragment in (args_json[:midpoint], args_json[midpoint:]):
                yield encode(ToolCallArgsEvent(tool_call_id=tool_id, delta=fragment))
                await asyncio.sleep(0.13 / speed)
            yield encode(ToolCallEndEvent(tool_call_id=tool_id))
            await asyncio.sleep(0.55 / speed)
            if failure and i == 1:
                yield encode(StateDeltaEvent(delta=[
                    {"op": "replace", "path": "/status", "value": "failed"},
                    {"op": "replace", "path": "/stage", "value": "Simulated tool failure"},
                ]))
                yield encode(RunErrorEvent(
                    message="Intentional demo failure in compare_options. Disable 'Inject failure' and retry.",
                    code="DEMO_TOOL_FAILURE",
                ))
                return
            result = {"status": "ok", "summary": observations[i], "offline": True}
            yield encode(ToolCallResultEvent(
                message_id=str(uuid.uuid4()), tool_call_id=tool_id,
                content=json.dumps(result, ensure_ascii=False),
            ))
            yield encode(StateDeltaEvent(delta=[
                {"op": "replace", "path": "/progress", "value": 30 + i * 25},
                {"op": "replace", "path": "/sources", "value": i + 1},
            ]))
        yield encode(StateDeltaEvent(delta=[
            {"op": "replace", "path": "/stage", "value": "Streaming final report"},
            {"op": "replace", "path": "/progress", "value": 96},
        ]))
        message_id = str(uuid.uuid4())
        yield encode(TextMessageStartEvent(message_id=message_id, role="assistant"))
        body = output_text(topic)
        # 6–12 characters at a time makes streaming visible on-screen.
        for pos in range(0, len(body), 14):
            yield encode(TextMessageContentEvent(message_id=message_id, delta=body[pos:pos + 14]))
            await asyncio.sleep(0.025 / speed)
        yield encode(TextMessageEndEvent(message_id=message_id))
        yield encode(StateDeltaEvent(delta=[
            {"op": "replace", "path": "/progress", "value": 100},
            {"op": "replace", "path": "/stage", "value": "Complete"},
            {"op": "replace", "path": "/status", "value": "completed"},
        ]))
        yield encode(RunFinishedEvent(thread_id=data.thread_id, run_id=data.run_id))
    except asyncio.CancelledError:
        # Connection closed by client; don't attempt to send data over the broken connection.
        raise
    except Exception:
        # Don't leak stack traces in public-facing events.
        yield encode(RunErrorEvent(message="Unexpected server error. Check backend logs.",
                                  code="INTERNAL_DEMO_ERROR"))
        raise


@app.post("/agent")
async def agent(
    data: RunAgentInput,
    request: Request,
    speed: float = Query(default=1.0, ge=0.5, le=4.0),
    failure: bool = Query(default=False),
):
    encoder = EventEncoder(accept=request.headers.get("accept"))
    return StreamingResponse(
        emit_run(data, encoder, speed, failure),
        media_type=encoder.get_content_type(),
        headers={"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"},
    )

from .runs import run_routes

app.include_router(run_routes(emit_run, register_live_agent(app)))
