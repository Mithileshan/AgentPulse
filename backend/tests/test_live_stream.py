"""Loopback HTTP integration checks for concurrency and partial-stream disconnects."""
import json
import socket
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Thread
from time import monotonic, sleep

import httpx
import pytest
import uvicorn

from backend.main import app
from backend.tests.test_api import payload
from backend.tests.test_protocol import reconstruct_text


@pytest.fixture(scope="module")
def live_api():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
        worker = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        worker.start()
        try:
            deadline = monotonic() + 5
            while not server.started and worker.is_alive() and monotonic() < deadline:
                sleep(0.01)
            assert server.started, "Uvicorn did not start"
            yield f"http://127.0.0.1:{port}"
        finally:
            server.should_exit = True
            worker.join(timeout=5)
            assert not worker.is_alive(), "Uvicorn did not stop"


def wire_events(response):
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    return (json.loads(line[6:]) for line in response.iter_lines() if line.startswith("data: "))


def test_concurrent_threads_are_isolated(live_api):
    both_started = Barrier(2, timeout=5)

    def run(index):
        topic = f"Custom topic unique to thread marker [{index}]"
        data = {**payload(topic), "threadId": f"thread-{index}", "runId": f"run-{index}"}
        with httpx.stream("POST", f"{live_api}/agent?speed=2", json=data) as response:
            stream = wire_events(response)
            first = next(stream)
            assert first["type"] == "RUN_STARTED"
            both_started.wait()
            rest = list(stream)
        assert rest[0]["snapshot"]["topic"] == topic
        assert rest[-1]["type"] == "RUN_FINISHED"
        for event in (first, rest[-1]):
            assert (event["threadId"], event["runId"]) == (data["threadId"], data["runId"])
        text = reconstruct_text(rest)
        assert topic in text and f"thread marker [{1 - index}]" not in text
        ids = {event["toolCallId"] for event in rest if event["type"] == "TOOL_CALL_START"}
        assert len(ids) == 3
        print(f"{data['threadId']}: synchronized RUN_STARTED, isolated topic and RUN_FINISHED")
        return ids

    with ThreadPoolExecutor(2) as pool:
        first, second = pool.map(run, range(2))
    assert first.isdisjoint(second)


def test_disconnect_after_first_event_then_reconnect(live_api):
    with httpx.Client(base_url=live_api) as client:
        with client.stream("POST", "/agent?speed=0.5", json=payload()) as response:
            partial = wire_events(response)
            assert next(partial)["type"] == "RUN_STARTED"
            assert next(partial)["type"] == "STATE_SNAPSHOT"
        assert response.is_closed
        print("Closed the first HTTP response after RUN_STARTED and STATE_SNAPSHOT")
        assert client.get("/health").json()["status"] == "ok"
        with client.stream("POST", "/agent?speed=4", json={**payload(), "runId": "recovery"}) as retry:
            complete = list(wire_events(retry))
        assert complete[0]["runId"] == "recovery"
        assert complete[1]["snapshot"]["progress"] == 0
        assert complete[-1]["type"] == "RUN_FINISHED"
        assert complete[-1]["runId"] == "recovery"
        assert len([event for event in complete if event["type"] == "TOOL_CALL_RESULT"]) == 3
        print("Health remained OK and fresh request completed all three tools")
