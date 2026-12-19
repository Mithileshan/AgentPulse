"""Check a real TCP stream disconnect, independent of browser availability."""
import socket
from threading import Thread
import time

from fastapi import FastAPI
import httpx
import uvicorn

from backend.main import emit_run
from backend.runs import run_routes


def test_disconnect_and_resume_event_stream(tmp_path):
    app = FastAPI()
    app.include_router(run_routes(emit_run, None, tmp_path / "network.db"))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
        worker = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        worker.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(.05)
            assert server.started
            with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=20) as client:
                job = client.post("/runs", json={"topic": "FastAPI", "approval": True}).json()
                path = "/runs/" + job["id"]
                assert job["status"] == "awaiting_approval"
                assert client.post(path + "/approve").json()["status"] == "running"
                with client.stream("GET", path + "/events") as response:
                    for line in response.iter_lines():
                        if line.startswith("data: "):
                            assert "RUN_STARTED" in line
                            break
                replay = client.get(path + "/events", headers={"Last-Event-ID": "1"})
                ids = [int(line[4:]) for line in replay.text.splitlines() if line.startswith("id: ")]
                row = client.get(path).json()
                assert row["status"] == "completed"
                assert ids == list(range(2, len(row["events"]) + 1))
                assert "RUN_FINISHED" in replay.text
                other = client.post("/runs", json={"topic": "Django"}).json()
                cancelled = client.post("/runs/" + other["id"] + "/cancel")
                assert cancelled.json()["status"] == "cancelled"
        finally:
            server.should_exit = True
            worker.join(5)
