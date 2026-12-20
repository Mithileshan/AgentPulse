"""Single-worker execution journal. Disconnecting an observer never cancels a producer."""
import asyncio
from contextlib import closing
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
from typing import Literal
from urllib.parse import urlsplit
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


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def run_metadata(mode):
    """Safe execution metadata: provider host and model id only, never credentials."""
    if mode != "live":
        return "offline", "curated-demo"
    url = os.getenv("AGENTPULSE_LLM_BASE_URL", "https://api.openai.com/v1").strip()
    model = os.getenv("AGENTPULSE_LLM_MODEL", "").strip() or "unset"
    host = urlsplit(url).hostname or "unknown"
    provider = "ollama" if host in {"localhost", "127.0.0.1", "::1"} and \
        urlsplit(url).port == 11434 else ("loopback" if host in {"localhost", "127.0.0.1", "::1"} else "openai-compatible")
    return provider, model


RUN_COLUMNS = {
    "provider": "TEXT",
    "model": "TEXT",
    "started": "TEXT",
    "finished": "TEXT",
    "duration_ms": "INTEGER",
    "tool_calls": "INTEGER DEFAULT 0",
    "error": "TEXT",
}


def run_routes(simulate, live, filename=None):
    router = APIRouter(prefix="/runs")
    tasks = {}
    path = Path(filename or os.getenv("AGENTPULSE_DB", ".local-agent/runs.sqlite"))
    path.parent.mkdir(parents=True, exist_ok=True)

    def connect():
        db = sqlite3.connect(path, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA busy_timeout=5000")
        return db

    with closing(connect()) as db, db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript("""
        CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY, topic TEXT, mode TEXT,
            status TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS events(run TEXT, seq INTEGER, body TEXT, PRIMARY KEY(run,seq));
        UPDATE runs SET status='interrupted' WHERE status='running';
        """)
        existing = {row["name"] for row in db.execute("PRAGMA table_info(runs)")}
        for name, kind in RUN_COLUMNS.items():
            if name not in existing:
                db.execute(f"ALTER TABLE runs ADD COLUMN {name} {kind}")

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

    def start_clock(run_id, mode):
        provider, model = run_metadata(mode)
        with closing(connect()) as db, db:
            db.execute("UPDATE runs SET started=COALESCE(started,?), provider=?, model=? WHERE id=?",
                       (utc_now(), provider, model, run_id))

    def finish(run_id, old, new, *, tool_calls=None, error=None):
        """Move a running job to a terminal state and persist safe failure metadata."""
        finished = utc_now()
        with closing(connect()) as db, db:
            row = db.execute("SELECT started FROM runs WHERE id=? AND status=?",
                             (run_id, old)).fetchone()
            if not row:
                return 0
            duration = None
            if row["started"]:
                try:
                    duration = int((datetime.fromisoformat(finished) -
                                    datetime.fromisoformat(row["started"])).total_seconds() * 1000)
                except ValueError:
                    duration = None
            changed = db.execute(
                "UPDATE runs SET status=?, finished=?, duration_ms=?, tool_calls=?, error=? "
                "WHERE id=? AND status=?",
                (new, finished, duration, tool_calls, error, run_id, old)).rowcount
            if changed and new not in ("running", "awaiting_approval"):
                try:
                    keep = max(1, int(os.getenv("AGENTPULSE_MAX_RUNS", "500")))
                    db.execute(
                        "DELETE FROM runs WHERE status NOT IN ('running','awaiting_approval') "
                        "AND rowid NOT IN (SELECT rowid FROM runs "
                        "WHERE status NOT IN ('running','awaiting_approval') "
                        "ORDER BY rowid DESC LIMIT ?)", (keep,))
                    db.execute(
                        "DELETE FROM events WHERE run NOT IN (SELECT id FROM runs)")
                except (ValueError, sqlite3.Error):
                    pass
            return changed

    def append(run_id, body):
        """Append an event unless cancel has already moved the run to cancelled.

        Status check and insert share one SQLite write transaction, closing the
        cancel/append window; terminal completed/failed events remain allowed.
        """
        with closing(connect()) as db, db:
            row = db.execute("SELECT status FROM runs WHERE id=?", (run_id,)).fetchone()
            if not row or row["status"] in ("cancelled", "interrupted"):
                return False
            db.execute("""INSERT INTO events SELECT ?, COALESCE(MAX(seq),0)+1, ?
                FROM events WHERE run=?""", (run_id, json.dumps(body), run_id))
            return True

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
        start_clock(key, row["mode"])
        tool_calls = 0

        async def consume():
            nonlocal tool_calls
            async for event in produce(row):
                if get(key)["status"] != "running":
                    return
                append(key, event)
                if event["type"] == "TOOL_CALL_START":
                    tool_calls += 1
                if event["type"] in ("RUN_ERROR", "RUN_FINISHED"):
                    state = "completed" if event["type"] == "RUN_FINISHED" else "failed"
                    message = event.get("message") if state == "failed" else None
                    finish(key, "running", state, tool_calls=tool_calls, error=message)
                    return
            finish(key, "running", "interrupted", tool_calls=tool_calls)

        try:
            await asyncio.wait_for(consume(), timeout=300)
        except asyncio.CancelledError:
            finish(key, "running", "interrupted", tool_calls=tool_calls)
            raise
        except Exception:
            if finish(key, "running", "failed", tool_calls=tool_calls,
                      error="Execution failed or timed out."):
                append(key, {"type": "RUN_ERROR", "message": "Execution failed or timed out."})

    def start(row):
        key = row["id"]
        tasks[key] = asyncio.create_task(execute(row))
        tasks[key].add_done_callback(lambda _: tasks.pop(key, None))

    @router.post("", status_code=202)
    async def create(job: Job):
        key = uuid4().hex
        provider, model = run_metadata(job.mode)
        status = "awaiting_approval" if job.approval or job.mode == "live" else "running"
        with closing(connect()) as db, db:
            db.execute("INSERT INTO runs(id,topic,mode,status,provider,model) VALUES(?,?,?,?,?,?)",
                       (key, job.topic, job.mode, status, provider, model))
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
        if status not in ("running", "awaiting_approval") or not finish(run_id, status, "cancelled"):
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
