"""Contract checks on real SSE events emitted by the official Python SDK."""
import json
from copy import deepcopy

import pytest

from backend.main import output_text
from backend.tests.test_api import client, events, payload


@pytest.fixture(scope="module")
def successful_events():
    response = client.post("/agent?speed=4", json=payload())
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    return events(response)


def test_exact_success_event_order(successful_events):
    kinds = [event["type"] for event in successful_events]
    tool = [
        "STATE_DELTA", "TOOL_CALL_START", "TOOL_CALL_ARGS", "TOOL_CALL_ARGS",
        "TOOL_CALL_END", "TOOL_CALL_RESULT", "STATE_DELTA",
    ]
    chunks = kinds.count("TEXT_MESSAGE_CONTENT")
    assert chunks > 1
    assert kinds == (
        ["RUN_STARTED", "STATE_SNAPSHOT"] + tool * 3
        + ["STATE_DELTA", "TEXT_MESSAGE_START"] + ["TEXT_MESSAGE_CONTENT"] * chunks
        + ["TEXT_MESSAGE_END", "STATE_DELTA", "RUN_FINISHED"]
    )
    for event in (successful_events[0], successful_events[-1]):
        assert (event["threadId"], event["runId"]) == ("test-thread", "test-run")
    print(f"Observed {len(kinds)} ordered events, including {chunks} text chunks")


def test_tool_ids_and_split_json_arguments(successful_events):
    tool_events = [event for event in successful_events if event["type"].startswith("TOOL_CALL_")]
    expected = [
        ("gather_examples", {"topic": payload()["messages"][0]["content"], "category": "PYTHON WEB FRAMEWORKS"}),
        ("compare_options", {"options": 3}),
        ("draft_takeaway", {"format": "brief"}),
    ]
    ids = set()
    assert len(tool_events) == 15
    for index, (name, expected_args) in enumerate(expected):
        start, first, second, end, result = tool_events[index * 5:index * 5 + 5]
        call_id = start["toolCallId"]
        assert call_id and call_id not in ids
        ids.add(call_id)
        assert start["toolCallName"] == name
        assert all(event["toolCallId"] == call_id for event in (first, second, end, result))
        assert first["delta"] and second["delta"]
        arguments = json.loads(first["delta"] + second["delta"])
        assert arguments == expected_args
        assert json.loads(result["content"])["offline"] is True
        print(f"{name}: consistent call ID, reconstructed arguments {arguments}")


def apply_state(stream):
    snapshots = [event["snapshot"] for event in stream if event["type"] == "STATE_SNAPSHOT"]
    assert len(snapshots) == 1
    state = deepcopy(snapshots[0])
    history = [state.copy()]
    for event in stream:
        if event["type"] != "STATE_DELTA":
            continue
        for patch in event["delta"]:
            assert patch["op"] == "replace"
            assert patch["path"].count("/") == 1
            key = patch["path"][1:]
            assert key in state
            state[key] = patch["value"]
        history.append(state.copy())
    return history


def test_snapshot_and_delta_application(successful_events):
    history = apply_state(successful_events)
    assert history[0] == {
        "topic": payload()["messages"][0]["content"], "stage": "Preparing research",
        "progress": 0, "status": "running", "sources": 0, "demoMode": True,
    }
    progress = [state["progress"] for state in history]
    assert progress == [0, 15, 30, 45, 55, 75, 80, 96, 100]
    assert [state["sources"] for state in history] == [0, 0, 1, 1, 2, 2, 3, 3, 3]
    assert history[-1]["status"] == "completed"
    assert history[-1]["stage"] == "Complete"
    print(f"Applied progress patches {progress}; final state {history[-1]}")


def reconstruct_text(stream):
    text_events = [event for event in stream if event["type"].startswith("TEXT_MESSAGE_")]
    assert text_events[0]["type"] == "TEXT_MESSAGE_START"
    assert text_events[0]["role"] == "assistant"
    assert text_events[-1]["type"] == "TEXT_MESSAGE_END"
    assert all(event["messageId"] == text_events[0]["messageId"] for event in text_events)
    chunks = text_events[1:-1]
    assert len(chunks) > 1 and all(event["type"] == "TEXT_MESSAGE_CONTENT" for event in chunks)
    return "".join(event["delta"] for event in chunks)


def test_streamed_text_reconstructs_exact_report(successful_events):
    topic = payload()["messages"][0]["content"]
    report = reconstruct_text(successful_events)
    assert report == output_text(topic)
    assert "TAKEAWAY" in report
    print(f"Reconstructed the complete {len(report)}-character report")


def test_custom_topic_preserves_special_characters():
    topic = 'Caf\u00e9 \u6771\u4eac \U0001f680 "quotes" \\\\ <tag> &\nsecond line'
    stream = events(client.post("/agent?speed=4", json=payload(topic)))
    assert stream[1]["snapshot"]["topic"] == topic
    assert stream[-1]["type"] == "RUN_FINISHED"
    args = json.loads("".join(event["delta"] for event in stream
                              if event["type"] == "TOOL_CALL_ARGS"
                              and event["toolCallId"] == stream[3]["toolCallId"]))
    assert args["topic"] == topic
    report = reconstruct_text(stream)
    assert f"Research question: {topic}" in report
    assert "protocol demonstration" in report.lower()
    print(f"Preserved special characters in state, arguments and report: {ascii(topic)}")


def test_repeated_runs_recover_on_same_thread():
    seen_tool_ids = set()
    for run_id, failure in [("first", False), ("injected", True), ("retry", False)]:
        data = {**payload(), "runId": run_id}
        stream = events(client.post("/agent", params={"speed": 4, "failure": failure}, json=data))
        history = apply_state(stream)
        initial, final = history[0], history[-1]
        assert initial["progress"] == initial["sources"] == 0
        assert stream[0]["runId"] == run_id
        assert stream[0]["threadId"] == "test-thread"
        terminals = [event["type"] for event in stream if event["type"] in {"RUN_ERROR", "RUN_FINISHED"}]
        if failure:
            assert terminals == ["RUN_ERROR"]
            assert stream[-1]["code"] == "DEMO_TOOL_FAILURE"
            assert final["status"] == "failed" and final["sources"] == 1
            assert not any(event["type"].startswith("TEXT_MESSAGE_") for event in stream)
        else:
            assert terminals == ["RUN_FINISHED"]
            assert stream[-1]["runId"] == run_id
            assert final["progress"] == 100 and final["sources"] == 3
        tool_ids = {event["toolCallId"] for event in stream if event["type"] == "TOOL_CALL_START"}
        assert seen_tool_ids.isdisjoint(tool_ids)
        seen_tool_ids.update(tool_ids)
        print(f"{run_id}: {stream[-1]['type']}, progress={final['progress']}, results={final['sources']}")
