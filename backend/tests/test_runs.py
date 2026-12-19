from fastapi import FastAPI
from fastapi.testclient import TestClient
from backend.runs import run_routes
from backend.main import emit_run


def test_managed(tmp_path):
    app = FastAPI()
    app.include_router(run_routes(emit_run, None, tmp_path / "runs.db"))
    with TestClient(app) as client:
        def submit(topic, approval=False):
            result = client.post("/runs", json=dict(topic=topic, approval=approval))
            assert result.status_code == 202
            return "/runs/" + result.json()["id"]

        first = submit("FastAPI", True)
        assert client.get(first).json()["status"] == "awaiting_approval"
        assert client.post(first + "/approve").status_code == 200
        assert client.post(first + "/approve").status_code == 409
        second = submit("Django")
        third = submit("React")
        assert client.post(third + "/cancel").json()["status"] == "cancelled"
        assert len({first, second, third}) == 3
        stream = client.get(first + "/events").text
        replay = client.get(first + "/events", headers={"Last-Event-ID": "3"}).text
        assert stream[stream.index("id: 4\n"):] == replay
        for path, topic in [(first, "FastAPI"), (second, "Django")]:
            client.get(path + "/events")
            row = client.get(path).json()
            assert row["status"] == "completed"
            assert row["events"][1]["event"]["snapshot"]["topic"] == topic
            assert any(e["event"]["type"] == "TOOL_CALL_RESULT" for e in row["events"])


def test_restart_marks_interrupted(tmp_path):
    import sqlite3
    path = tmp_path / "runs.db"
    run_routes(emit_run, None, path)
    with sqlite3.connect(path) as db:
        db.execute("INSERT INTO runs(id,status) VALUES('unfinished','running')")
    app = FastAPI()
    app.include_router(run_routes(emit_run, None, path))
    assert TestClient(app).get("/runs/unfinished").json()["status"] == "interrupted"

def test_managed_only_requires_live_approval(tmp_path, monkeypatch):
    from backend.live_agent import register_live_agent

    monkeypatch.setenv("AGENTPULSE_MANAGED_ONLY", "1")
    app = FastAPI()
    app.include_router(run_routes(emit_run, register_live_agent(app), tmp_path / "runs.db"))
    with TestClient(app) as client:
        assert client.post("/agent/live", json={}).status_code == 404
        job = client.post("/runs", json={"topic": "FastAPI", "mode": "live"}).json()
        path = "/runs/" + job["id"]
        assert client.get(path).json()["status"] == "awaiting_approval"
        assert client.post(path + "/cancel").json()["status"] == "cancelled"
        assert client.post(path + "/approve").status_code == 409
        assert client.get(path).json()["events"] == []
