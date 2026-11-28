"""Exercise the production adapter, graph, model client and tools with HTTP fixtures."""
import json

import httpx
import httpx2
import pytest
from langchain_openai import ChatOpenAI

from backend import github_tools, live_agent
from backend.tests.test_api import client, events, payload


def model_stream(deltas, finish, *, coalesce_finish=False):
    frames = []
    if not coalesce_finish:
        deltas = [*deltas, {}]
    for index, delta in enumerate(deltas):
        frame = {
            "id": "test-model-turn", "created": 1, "model": "integration-fixture",
            "object": "chat.completion.chunk",
            "choices": [{
                "index": 0, "delta": delta,
                "finish_reason": finish if index == len(deltas) - 1 else None,
            }],
        }
        frames.append(f"data: {json.dumps(frame)}\n\n")
    return httpx2.Response(200, headers={"content-type": "text/event-stream"},
                           text="".join(frames) + "data: [DONE]\n\n")


def model_call(name, arguments, call_id):
    return model_stream([{"role": "assistant", "tool_calls": [{
        "index": 0, "id": call_id, "type": "function",
        "function": {"name": name, "arguments": json.dumps(arguments)},
    }]}], "tool_calls")


def install_provider(monkeypatch, handler):
    def model():
        return ChatOpenAI(
            model="integration-fixture", base_url="http://127.0.0.1:1234/v1",
            api_key="test-only", max_retries=0, streaming=True, stream_usage=False,
            use_responses_api=False,
            http_async_client=httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
        )
    monkeypatch.setattr(live_agent, "configured_model", model)


def install_github(monkeypatch, handler):
    monkeypatch.setattr(github_tools, "github_client", lambda: httpx.AsyncClient(
        base_url="https://api.github.com", transport=httpx.MockTransport(handler),
    ))


def post_live(data=None):
    response = client.post("/agent/live", json=data or payload(), headers={"accept": "text/event-stream"})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    return events(response)


def test_adapter_streams_model_selected_tools_results_state_and_answer(monkeypatch):
    github_paths = []
    model_turns = []

    def github(request):
        assert request.method == "GET" and request.url.host == "api.github.com"
        github_paths.append(request.url.path)
        repo = {
            "full_name": "sample/alpha", "private": False, "stargazers_count": 22,
            "description": "Repository-provided project description",
        }
        if request.url.path == "/search/repositories":
            assert request.url.params["q"] == "python web is:public"
            return httpx.Response(200, json={"items": [repo, {"full_name": "sample/private", "private": True}]})
        assert request.url.path == "/repos/sample/beta"
        return httpx.Response(200, json={**repo, "full_name": "sample/beta", "stargazers_count": 11})

    def provider(request):
        body = json.loads(request.content)
        assert request.url.path == "/v1/chat/completions" and body["stream"] is True
        assert {tool["function"]["name"] for tool in body["tools"]} == {
            "search_repositories", "get_repository_details",
        }
        messages = [entry for entry in body["messages"] if entry["role"] == "tool"]
        model_turns.append(len(messages))
        if len(messages) == 0:
            return model_call("search_repositories", {"query": "python web"}, "search-call")
        if len(messages) == 1:
            rows = json.loads(messages[0]["content"])["repositories"]
            assert [row["repository"] for row in rows] == ["sample/alpha"]
            assert rows[0]["description"] == "Repository-provided project description"
            return model_call("get_repository_details", {"owner": "sample", "repo": "beta"}, "detail-call")
        assert json.loads(messages[1]["content"])["repositories"][0]["stargazers_count"] == 11
        return model_stream([
            {"role": "assistant", "content": "Alpha has 22 stars (https://github.com/sample/alpha). "},
            {"content": "Beta has 11 (https://github.com/sample/beta)."},
        ], "stop", coalesce_finish=True)

    install_github(monkeypatch, github)
    install_provider(monkeypatch, provider)
    stream = post_live()
    kinds = [event["type"] for event in stream]
    print("Adapter event order:", kinds)
    assert kinds[0] == "RUN_STARTED" and kinds[-1] == "RUN_FINISHED", stream
    assert stream[-1]["threadId"] == "test-thread" and stream[-1]["runId"] == "test-run"
    snapshots = [event["snapshot"] for event in stream if event["type"] == "STATE_SNAPSHOT"]
    assert snapshots[0]["stage"] == "Choosing GitHub tools"
    assert any(state["stage"] == "Retrieving GitHub metadata" for state in snapshots)
    assert snapshots[-1]["status"] == "completed"
    assert all("progress" not in state for state in snapshots)
    assert "RAW" not in kinds
    assert model_turns == [0, 1, 2]
    assert github_paths == ["/search/repositories", "/repos/sample/beta"]
    starts = [event for event in stream if event["type"] == "TOOL_CALL_START"]
    assert [event["toolCallName"] for event in starts] == ["search_repositories", "get_repository_details"]
    for start, expected in zip(starts, [{"query": "python web"}, {"owner": "sample", "repo": "beta"}]):
        call_id = start["toolCallId"]
        same_call = [event for event in stream if event.get("toolCallId") == call_id]
        args = "".join(event["delta"] for event in same_call if event["type"] == "TOOL_CALL_ARGS")
        assert json.loads(args) == expected
        assert same_call[-1]["type"] == "TOOL_CALL_RESULT"
        assert json.loads(same_call[-1]["content"])["repositories"]
    chunks = [event["delta"] for event in stream if event["type"] == "TEXT_MESSAGE_CONTENT"]
    assert len(chunks) >= 2
    assert "".join(chunks) == "Alpha has 22 stars (https://github.com/sample/alpha). Beta has 11 (https://github.com/sample/beta)."
    # Reuse the same input IDs to verify the HTTP adapter does not share checkpoints.
    assert post_live()[-1]["type"] == "RUN_FINISHED"
    assert model_turns == [0, 1, 2, 0, 1, 2]
    print("Verified two model-selected GitHub tools, source text and isolated repeated runs")


@pytest.mark.parametrize("status, expected", [
    (429, "rate limit was reached"), (401, "provider rejected the request"),
])
def test_provider_errors_end_in_sanitized_run_error(monkeypatch, status, expected):
    def provider(_request):
        return httpx2.Response(status, json={"error": {"message": "fixture-secret"}})

    install_provider(monkeypatch, provider)
    stream = post_live()
    assert stream[0]["type"] == "RUN_STARTED"
    assert stream[-1]["type"] == "RUN_ERROR" and expected in stream[-1]["message"]
    assert "fixture-secret" not in json.dumps(stream)
    assert all(event["type"] != "RUN_FINISHED" for event in stream)
    print(stream[-1]["message"])


def test_github_rate_limit_is_a_tool_result_and_terminal_error(monkeypatch):
    def github(_request):
        return httpx.Response(403, headers={"x-ratelimit-remaining": "0"})

    def provider(request):
        if any(entry["role"] == "tool" for entry in json.loads(request.content)["messages"]):
            return model_stream([{"role": "assistant", "content": "The source was unavailable."}], "stop")
        return model_call("search_repositories", {"query": "python web"}, "limited-call")

    install_github(monkeypatch, github)
    install_provider(monkeypatch, provider)
    stream = post_live()
    assert any(event["type"] == "TOOL_CALL_RESULT" and "rate limit" in event["content"] for event in stream)
    assert stream[-1]["type"] == "RUN_ERROR" and "GitHub rate limit" in stream[-1]["message"]


def test_live_mode_requires_provider_configuration(monkeypatch):
    monkeypatch.delenv("AGENTPULSE_LLM_MODEL", raising=False)
    stream = post_live()
    assert stream[-1]["type"] == "RUN_ERROR"
    assert "not configured" in stream[-1]["message"]


def test_live_rejects_external_state_and_tools():
    response = client.post("/agent/live", json={**payload(), "state": {"progress": 100}})
    assert response.status_code == 422


def test_live_agent_does_not_finish_without_retrieved_evidence(monkeypatch):
    install_provider(monkeypatch, lambda _request: model_stream(
        [{"role": "assistant", "content": "A guess without data."}], "stop",
    ))
    stream = post_live()
    assert stream[-1]["type"] == "RUN_ERROR"
    assert "did not retrieve" in stream[-1]["message"]


def test_github_timeout_returns_a_safe_tool_result(monkeypatch):
    import asyncio

    def github(request):
        raise httpx.ReadTimeout("private diagnostic", request=request)

    install_github(monkeypatch, github)
    result = asyncio.run(github_tools.get_repository_details.ainvoke({
        "owner": "sample", "repo": "alpha",
    }))
    assert json.loads(result) == {"repositories": [], "error": "GitHub request timed out. Try again later."}
