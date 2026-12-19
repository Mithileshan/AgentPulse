"""Managed-run failure states, safe execution metadata and bounded GitHub retries."""
import asyncio
import json
import time

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from backend import github_tools, live_agent
from backend.main import emit_run
from backend.runs import run_routes
from backend.tests.test_api import payload
from backend.tests.test_live_agent import install_github, install_provider, model_call, model_stream


def wait_terminal(client, path, timeout=10):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        row = client.get(path).json()
        if row["status"] not in ("running", "awaiting_approval"):
            return row
        time.sleep(0.05)
    raise AssertionError("run did not reach a terminal state")


def routed(simulate=emit_run, agent=None, tmp=None):
    app = FastAPI()
    app.include_router(run_routes(simulate, agent, tmp / "runs.db"))
    return TestClient(app)


def failing_simulation(data, encoder, speed, failure):
    return emit_run(data, encoder, speed, True)


def frame(event):
    return "data: " + json.dumps(event) + "\n\n"


def test_managed_run_fails_after_provider_exception(tmp_path, monkeypatch):
    def provider(_request):
        raise httpx.ConnectError("private provider diagnostic")

    install_provider(monkeypatch, provider)
    monkeypatch.setenv("AGENTPULSE_LLM_API_KEY", "super-secret-key")
    monkeypatch.setenv("AGENTPULSE_LLM_MODEL", "integration-fixture")
    monkeypatch.setenv("AGENTPULSE_LLM_BASE_URL", "http://127.0.0.1:11434/v1")
    agent = live_agent.ResearchAgent(
        name="github-research", graph=live_agent.build_graph(),
        config={"recursion_limit": 18}, emit_raw_events=False,
    )
    with routed(agent=agent, tmp=tmp_path) as client:
        job = client.post("/runs", json={"topic": "FastAPI", "mode": "live"}).json()
        path = "/runs/" + job["id"]
        assert job["status"] == "awaiting_approval"
        assert client.post(path + "/approve").status_code == 200
        row = wait_terminal(client, path)
        assert row["status"] == "failed"
        assert row["error"]
        assert row["started"] and row["finished"] and row["duration_ms"] >= 0
        assert row["provider"] == "ollama" and row["model"] == "integration-fixture"
        kinds = [e["event"]["type"] for e in row["events"]]
        assert kinds[-1] == "RUN_ERROR" and "RUN_FINISHED" not in kinds
        assert "super-secret-key" not in json.dumps(row)
        # Replay after failure returns the same numbered frames and terminal event.
        stream = client.get(path + "/events").text
        ids = [int(line[4:]) for line in stream.splitlines() if line.startswith("id: ")]
        assert ids == [e["id"] for e in row["events"]]
        assert '"type": "RUN_ERROR"' in stream or '"type":"RUN_ERROR"' in stream
        assert "failed" in stream


def test_managed_run_fails_on_explicit_run_error_and_replays(tmp_path):
    with routed(simulate=failing_simulation, tmp=tmp_path) as client:
        job = client.post("/runs", json={"topic": "FastAPI"}).json()
        path = "/runs/" + job["id"]
        row = wait_terminal(client, path)
        assert row["status"] == "failed"
        assert row["error"] == "Intentional demo failure in compare_options. Disable 'Inject failure' and retry."
        assert row["provider"] == "offline" and row["model"] == "curated-demo"
        assert row["tool_calls"] == 2  # second tool started, then failed
        types = [e["event"]["type"] for e in row["events"]]
        assert types[-1] == "RUN_ERROR" and "RUN_FINISHED" not in types
        replay = client.get(path + "/events", headers={"Last-Event-ID": "1"}).text
        ids = [int(line[4:]) for line in replay.splitlines() if line.startswith("id: ")]
        assert ids == list(range(2, len(row["events"]) + 1))
        assert '"type":"RUN_ERROR"' in replay.replace(" ", "")
        assert "RUN_FINISHED" not in replay


def test_completed_run_records_tool_calls_and_duration(tmp_path):
    with routed(tmp=tmp_path) as client:
        job = client.post("/runs", json={"topic": "FastAPI"}).json()
        path = "/runs/" + job["id"]
        row = wait_terminal(client, path)
        assert row["status"] == "completed"
        assert row["provider"] == "offline" and row["model"] == "curated-demo"
        assert row["tool_calls"] == 3
        assert row["error"] is None
        assert row["started"] and row["finished"] and row["duration_ms"] >= 0


def test_managed_live_run_records_provider_and_model_without_secrets(tmp_path, monkeypatch):
    def provider(request):
        body = json.loads(request.content)
        if any(entry["role"] == "tool" for entry in body["messages"]):
            return model_stream([{"role": "assistant", "content":
                "FastAPI has 1 star (https://github.com/sample/alpha)."}], "stop")
        return model_call("search_repositories", {"query": "python web"}, "search-call")

    def github(_request):
        repo = {"full_name": "sample/alpha", "private": False,
                "stargazers_count": 1, "description": "fixture"}
        return httpx.Response(200, json={"items": [repo]})

    install_github(monkeypatch, github)
    install_provider(monkeypatch, provider)
    monkeypatch.setenv("AGENTPULSE_LLM_MODEL", "qwen3-test")
    monkeypatch.setenv("AGENTPULSE_LLM_BASE_URL", "http://127.0.0.1:11434/v1")
    monkeypatch.setenv("AGENTPULSE_LLM_API_KEY", "secret-api-key-value")
    agent = live_agent.ResearchAgent(
        name="github-research", graph=live_agent.build_graph(),
        config={"recursion_limit": 18}, emit_raw_events=False,
    )
    with routed(agent=agent, tmp=tmp_path) as client:
        job = client.post("/runs", json={"topic": "FastAPI", "mode": "live"}).json()
        path = "/runs/" + job["id"]
        client.post(path + "/approve")
        row = wait_terminal(client, path)
        assert row["status"] == "completed"
        assert row["provider"] == "ollama" and row["model"] == "qwen3-test"
        assert row["tool_calls"] == 1
        assert row["started"] and row["finished"] and row["duration_ms"] >= 0
        assert "secret-api-key-value" not in json.dumps(row)


def github_result(monkeypatch, responses):
    calls = []

    def handler(request):
        calls.append(request)
        outcome = responses[min(len(calls) - 1, len(responses) - 1)]
        if isinstance(outcome, Exception):
            raise outcome
        if callable(outcome):
            return outcome(request)
        return httpx.Response(outcome, json={"full_name": "sample/alpha", "private": False})

    install_github(monkeypatch, handler)
    monkeypatch.setattr(github_tools, "RETRY_BACKOFF", 0)
    return calls


def recover(monkeypatch):
    return asyncio.run(github_tools.get_repository_details.ainvoke({
        "owner": "sample", "repo": "alpha",
    }))


@pytest.mark.parametrize("status", [502, 503, 504])
def test_github_transient_status_recovers_before_limit(monkeypatch, status):
    calls = github_result(monkeypatch, [status, 200])
    result = json.loads(recover(monkeypatch))
    assert result["repositories"][0]["repository"] == "sample/alpha"
    assert len(calls) == 2


@pytest.mark.parametrize("status", [502, 503, 504])
def test_github_transient_status_stops_after_exact_attempt_limit(monkeypatch, status):
    calls = github_result(monkeypatch, [status])
    result = json.loads(recover(monkeypatch))
    assert result == {"repositories": [], "error": f"GitHub request failed (HTTP {status})."}
    assert len(calls) == github_tools.MAX_ATTEMPTS == 3


def test_github_transport_failure_retries_to_limit_and_recovers(monkeypatch):
    request = httpx.Request("GET", "https://api.github.com/repos/sample/alpha")
    calls = github_result(monkeypatch, [httpx.ConnectError("x", request=request), 200])
    result = json.loads(recover(monkeypatch))
    assert result["repositories"][0]["repository"] == "sample/alpha"
    assert len(calls) == 2

    calls = github_result(monkeypatch, [httpx.ConnectError("x", request=request)])
    result = json.loads(recover(monkeypatch))
    assert result == {"repositories": [], "error": "GitHub could not be reached. Try again later."}
    assert len(calls) == 3


def test_github_timeout_retries_to_limit(monkeypatch):
    request = httpx.Request("GET", "https://api.github.com/repos/sample/alpha")
    calls = github_result(monkeypatch, [httpx.ReadTimeout("slow", request=request)])
    result = json.loads(recover(monkeypatch))
    assert result == {"repositories": [], "error": "GitHub request timed out. Try again later."}
    assert len(calls) == 3


@pytest.mark.parametrize("status", [404, 401, 403])
def test_github_permanent_errors_are_not_retried(monkeypatch, status):
    calls = github_result(monkeypatch, [status, 200])
    result = json.loads(recover(monkeypatch))
    assert result == {"repositories": [], "error": f"GitHub request failed (HTTP {status})."}
    assert len(calls) == 1


def test_github_rate_limit_is_not_retried(monkeypatch):
    calls = github_result(monkeypatch, [
        lambda _request: httpx.Response(403, headers={"x-ratelimit-remaining": "0"}), 200,
    ])
    result = json.loads(recover(monkeypatch))
    assert result == {"repositories": [], "error": "GitHub rate limit reached. Try again later."}
    assert len(calls) == 1
