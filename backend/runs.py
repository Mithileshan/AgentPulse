"""Single-worker execution journal. Disconnecting an observer never cancels a producer."""
import asyncio
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
from typing import Literal
from uuid import uuid4

from ag_ui.core import RunAgentInput
from ag_ui.encoder import EventEncoder
from fastapi import APIRouter, Header, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field


class Job(BaseModel):
    topic: str = Field(min_length=1, max_length=220, pattern=r"\S")
    mode: Literal["offline", "live"] = "offline"
    approval: bool = False


def run_routes(simulate, live, filename=None):
    router = APIRouter(prefix="/runs")
    tasks = {}
    path = Path(filename or os.getenv("AGENTPULSE_DB", ".local-agent/runs.sqlite"))
    path.parent.mkdir(parents=True, exist_ok=True)

    def connect():
        db = sqlite3.connect(path)
        db.row_factory = sqlite3.Row
        return db

    with closing(connect()) as db, db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY, topic TEXT, mode TEXT,
            status TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS events(run TEXT, seq INTEGER, body TEXT, PRIMARY KEY(run,seq));
        UPDATE runs SET status='interrupted' WHERE status='running';
        """)

    def get(run_id):
        with closing(connect()) as db:
            row = db.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
            if not row:
                raise HTTPException(404, "Unknown run")
            return dict(row)

    def transition(run_id, old, new):
        with closing(connect()) as db, db:
            return db.execute("UPDATE runs SET status=? WHERE id=? AND status=?",
                              (new, run_id, old)).rowcount

    def append(run_id, body):
        with closing(connect()) as db, db:
            db.execute("""INSERT INTO events SELECT ?, COALESCE(MAX(seq),0)+1, ?
                FROM events WHERE run=?""", (run_id, json.dumps(body), run_id))

    async def produce(row):
        key = row["id"]
        data = RunAgentInput.model_validate({
            "runId": key, "threadId": key, "state": {}, "context": [], "tools": [],
            "forwardedProps": {}, "messages": [{"role": "user", "id": key, "content": row["topic"]}]
        })
        encoder = EventEncoder(accept="text/event-stream")
        if row["mode"] == "live":
            async for event in live.clone().run(data):
                yield event.model_dump(mode="json", by_alias=True, exclude_none=True)
        else:
            async for frame in simulate(data, encoder, 4, False):
                yield json.loads(frame.split("data:", 1)[1])

    async def execute(row):
        key = row["id"]
        async def consume():
            async for event in produce(row):
                if get(key)["status"] != "running":
                    return
                append(key, event)
                if event["type"] in ("RUN_ERROR", "RUN_FINISHED"):
                    state = "completed" if event["type"] == "RUN_FINISHED" else "failed"
                    transition(key, "running", state)
                    return
            transition(key, "running", "interrupted")

        try:
            await asyncio.wait_for(consume(), timeout=300)
        except asyncio.CancelledError:
            transition(key, "running", "interrupted")
            raise
        except Exception:
            if transition(key, "running", "failed"):
                append(key, {"type": "RUN_ERROR", "message": "Execution failed or timed out."})

    def start(row):
        key = row["id"]
        tasks[key] = asyncio.create_task(execute(row))
        tasks[key].add_done_callback(lambda _: tasks.pop(key, None))

    @router.post("", status_code=202)
    async def create(job: Job):
        key = uuid4().hex
        status = "awaiting_approval" if job.approval or job.mode == "live" else "running"
        with closing(connect()) as db, db:
            db.execute("INSERT INTO runs(id,topic,mode,status) VALUES(?,?,?,?)",
                       (key, job.topic, job.mode, status))
        row = get(key)
        if status == "running":
            start(row)
        return row

    @router.get("")
    async def history():
        with closing(connect()) as db:
            return [dict(r) for r in db.execute("SELECT * FROM runs ORDER BY rowid DESC LIMIT 100")]

    @router.get("/{run_id}")
    async def inspect(run_id: str):
        row = get(run_id)
        with closing(connect()) as db:
            row["events"] = [dict(id=n, event=json.loads(body)) for n, body in db.execute(
                "SELECT seq,body FROM events WHERE run=? ORDER BY seq", (run_id,))]
        return row

    @router.post("/{run_id}/approve")
    async def approve(run_id: str):
        if not transition(run_id, "awaiting_approval", "running"):
            raise HTTPException(409, "Run is not awaiting approval")
        row = get(run_id)
        start(row)
        return row

    @router.post("/{run_id}/cancel")
    async def cancel(run_id: str):
        status = get(run_id)["status"]
        if status not in ("running", "awaiting_approval") or not transition(run_id, status, "cancelled"):
            raise HTTPException(409, "Run already ended")
        if run_id in tasks:
            tasks[run_id].cancel()
        return get(run_id)

    @router.get("/{run_id}/events")
    async def events(run_id: str, after: int = Query(0, ge=0),
                     last_event_id: int = Header(0, ge=0)):
        get(run_id)
        async def frames():
            cursor = max(after, last_event_id)
            while True:
                status = get(run_id)["status"]
                with closing(connect()) as db:
                    rows = db.execute("SELECT seq,body FROM events WHERE run=? AND seq>? ORDER BY seq",
                                      (run_id, cursor)).fetchall()
                for cursor, body in rows:
                    yield f"id: {cursor}\ndata: {body}\n\n"
                if status not in ("running", "awaiting_approval"):
                    yield f"event: status\ndata: {json.dumps(status)}\n\n"
                    return
                await asyncio.sleep(.15)
        return StreamingResponse(frames(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
    return router
