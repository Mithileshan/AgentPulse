import json
from fastapi.testclient import TestClient
from backend.main import app, output_text
from backend.scenarios import match_research

client = TestClient(app)


def payload(topic="Compare FastAPI, Flask and Django"):
    return {
        "threadId": "test-thread", "runId": "test-run",
        "state": {}, "context": [], "tools": [], "forwardedProps": {},
        "messages": [{"id": "test-message", "role": "user", "content": topic}],
    }


def events(response):
    return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]


def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["mode"] == "offline-simulation"


def test_valid_agui_event_lifecycle():
    r = client.post("/agent?speed=4", json=payload(), headers={"accept": "text/event-stream"})
    assert r.status_code == 200
    assert "text/event-stream" in r.headers["content-type"]
    ev = events(r)
    kinds = [e["type"] for e in ev]
    assert kinds[0] == "RUN_STARTED"
    assert kinds[-1] == "RUN_FINISHED"
    assert kinds.count("TOOL_CALL_START") == 3
    assert kinds.count("TOOL_CALL_ARGS") == 6
    assert kinds.count("TOOL_CALL_END") == 3
    assert kinds.count("TOOL_CALL_RESULT") == 3
    assert kinds.count("STATE_SNAPSHOT") == 1
    assert "STATE_DELTA" in kinds
    assert kinds.count("TEXT_MESSAGE_START") == 1
    assert kinds.count("TEXT_MESSAGE_END") == 1
    assert "curated examples" in "".join(e["delta"] for e in ev if e["type"] == "TEXT_MESSAGE_CONTENT")
    assert ev[0]["runId"] == "test-run"


def test_simulated_error_terminates_with_run_error():
    r = client.post("/agent?speed=4&failure=true", json=payload())
    assert r.status_code == 200
    ev = events(r)
    kinds = [e["type"] for e in ev]
    assert kinds[-1] == "RUN_ERROR"
    assert "RUN_FINISHED" not in kinds
    assert ev[-1]["code"] == "DEMO_TOOL_FAILURE"


def test_unknown_topic_does_not_invent_research():
    r = client.post("/agent?speed=4", json=payload("New imaginary quantum toolbox"))
    assert r.status_code == 200
    stream = "".join(e.get("delta", "") for e in events(r) if e["type"] == "TEXT_MESSAGE_CONTENT")
    assert "NOT a live web search" in stream
    assert "protocol demonstration" in stream.lower()


def test_input_validation():
    assert client.post("/agent", json={"messages": []}).status_code == 422
    assert client.post("/agent?speed=99", json=payload()).status_code == 422


def test_curation():
    assert match_research("BM25 retrieval")[0] == "retrieval"
    assert match_research("Some random thing")[0] == "custom"
    assert "FastAPI" in output_text("Django vs FastAPI")
