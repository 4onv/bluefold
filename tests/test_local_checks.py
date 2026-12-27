"""Per-trace checks only link to recorded steps and never rewrite a task score."""

import json
from copy import deepcopy

import pytest

from bluefold import traces
from bluefold.local_checks import findings
from bluefold.session_reader import read_session
from bluefold.trace_readers import parse_trace


def evidence(trace):
    before = deepcopy(trace)
    results = findings(trace)
    assert before == trace and results == findings(trace)
    assert len(results) == len({r["code"] for r in results})
    for row in results:
        assert set(row) == {"code", "title", "detail", "nextCheck", "kind", "steps"}
        assert row["kind"] in traces.CHANGE_KINDS
        assert row["title"] and row["detail"] and row["nextCheck"]
        assert row["steps"] == sorted(set(row["steps"])) and len(row["steps"]) <= 5
        assert all(type(n) is int and 0 <= n < len(trace["events"]) for n in row["steps"])
    return {r["code"]: r["steps"] for r in results}


def test_sample_error_reply_recovery_and_verified_task_are_independent(tmp_path):
    traces.examples(tmp_path)
    with traces.store(tmp_path) as db:
        cases = {(t["name"], t["version"]): t for t in traces.records(db)}
    errors = dict(reply_after_error=[3, 5], repeated_errors=[2, 3])
    assert evidence(cases["RF-018", "1.7"]) == dict(task_mismatch=[5], **errors)
    assert evidence(cases["RF-018", "1.8"]) == errors
    assert evidence(cases["RF-016", "1.7"]) == dict(tool_recovery=[2, 3])
    assert evidence(cases["RF-014", "1.7"]) == dict(task_mismatch=[4])
    assert evidence(cases["RF-011", "1.8"]) == {}


def test_only_structural_metadata_changes_findings():
    secret = "PRIVATE_quoted_error"
    tool = dict(kind="tool", status="error", label=secret)
    run = dict(name=secret, version=secret, notes=[secret], review={"finding": secret}, prompt=secret, expected=secret,
               actual=secret, status="ok", outcome="unknown", events=[tool] * 40)
    assert evidence(run) == dict(repeated_errors=[35, 36, 37, 38, 39])
    row, = findings(run)
    assert secret not in json.dumps(row) and "40 of 40" in row["detail"]
    assert row["title"] == findings(dict(run, events=[tool] * 2))[0]["title"]
    assert evidence(dict(run, events=[dict(tool, status="ok")])) == {}


def test_answer_only_can_fail_a_check_but_has_no_runtime_findings():
    answer = dict(answerOnly=True, status="unknown", outcome="pass", events=[
        dict(kind="message", status="unknown", label="Recorded answer")])
    assert evidence(answer) == {}
    assert evidence(dict(answer, verdict="unknown")) == {}
    assert evidence(dict(answer, verdict="fail")) == dict(failed_task=[])
    assert evidence(dict(answer, outcome="fail", verdict="pass")) == dict(failed_task=[])


def test_codex_runtime_error_separate_from_task_score_and_next_turn():
    failed = parse_trace("""{"type":"turn.started"}
{"type":"item.completed","item":{"type":"command_execution","exit_code":2}}
{"type":"turn.failed"}""")
    assert evidence(failed) == dict(runtime_error=[0, 2], tool_error=[1])
    assert evidence(dict(failed, outcome="fail")) == dict(failed_task=[], runtime_error=[0, 2], tool_error=[1])
    next_turn = parse_trace("""{"type":"turn.started"}
{"type":"item.completed","item":{"type":"command_execution","exit_code":2}}
{"type":"turn.completed"}
{"type":"turn.started"}
{"type":"item.completed","item":{"type":"agent_message","text":"PRIVATE"}}
{"type":"turn.completed"}""")
    assert evidence(next_turn) == dict(tool_error=[1])


def claude(*messages):
    def line(role, content):
        message = dict(content=content, stop_reason="end_turn" if role == "assistant" else None)
        return json.dumps(dict(type=role, sessionId="PRIVATE", message=message)).encode()

    return read_session("claude", [
        line("assistant", [dict(type="tool_use", id="a")]),
        line("user", [dict(type="tool_result", tool_use_id="a", is_error=True)]),
        *(line(role, content) for role, content in messages),
    ])


def test_claude_user_input_cannot_be_mistaken_for_a_reply():
    reply = ("assistant", "PRIVATE")
    user = ("user", "Agent reply")
    assert evidence(claude(reply)) == dict(reply_after_error=[0, 1])
    assert evidence(claude(user)) == dict(tool_error=[0], incomplete=[])
    assert evidence(claude(user, reply)) == dict(tool_error=[0])
    assert evidence(claude(user, ("assistant", [dict(type="tool_use", id="b")]),
                           ("user", [dict(type="tool_result", tool_use_id="b")]), reply)) == dict(tool_error=[0])


def test_missing_tool_result_can_coexist_with_a_completed_stream():
    trace = parse_trace("""{"type":"assistant","parent_tool_use_id":null,"message":{"content":[{"type":"tool_use","id":"x"}]}}
{"type":"result","subtype":"success","is_error":false}""")
    assert trace["status"] == "ok"
    assert evidence(trace) == dict(incomplete=[0])
    assert evidence(parse_trace('{"type":"turn.started"}')) == dict(incomplete=[])


def test_claude_stream_keeps_both_calls_without_assuming_the_answer_is_correct():
    trace = parse_trace("""{"type":"assistant","parent_tool_use_id":null,"message":{"content":[{"type":"tool_use","id":"x","name":"PRIVATE"}]}}
{"type":"user","message":{"content":[{"type":"tool_result","tool_use_id":"x","is_error":true,"content":"PRIVATE"}]}}
{"type":"assistant","message":{"content":[{"type":"tool_use","id":"y","name":"PRIVATE"}]}}
{"type":"user","message":{"content":[{"type":"tool_result","tool_use_id":"y","is_error":false}]}}
{"type":"assistant","message":{"content":[{"type":"text","text":"PRIVATE"}]}}
{"type":"result","subtype":"success","is_error":false}""")
    assert trace["status"] == "ok"
    assert evidence(trace) == dict(tool_recovery=[0, 1])
    assert "PRIVATE" not in json.dumps([trace, findings(trace)])


@pytest.mark.parametrize("duration,span,slow", [
    (None, 1000, False), (1000, None, False), (999, 999, False),
    (1000, 499.99, False), (1000, 500, True), (2000, 1000.5, True),
])
def test_long_tool_duration_threshold_is_per_call(duration, span, slow):
    events = [dict(kind="agent", status="ok", durationMs=duration),
              dict(kind="tool", status="ok", durationMs=span),
              dict(kind="tool", status="ok", durationMs=300)]
    assert evidence(dict(status="ok", durationMs=duration, events=events)) == (dict(slow_tool=[1]) if slow else {})


@pytest.mark.parametrize("start", [None, 0, 20, 99, 100])
def test_otlp_success_requires_clear_order_and_a_shared_parent(start):
    events = [dict(kind="tool", status="error", startMs=0, durationMs=100),
              dict(kind="tool", status="ok", startMs=start, durationMs=50)]
    trace = dict(source="otlp", status="ok", events=events)
    assert evidence(trace) == (dict(tool_recovery=[0, 1]) if start == 100 else dict(tool_error=[0]))
    events[1]["parent"] = 0
    assert evidence(trace) == dict(tool_error=[0])


def test_successful_parent_does_not_hide_failed_child_steps():
    trace = dict(status="ok", outcome="pass", events=[
        dict(kind="agent", status="ok"), dict(kind="retrieval", status="error"),
        dict(kind="model", status="error"), dict(kind="model", status="ok"),
    ])
    assert evidence(trace) == dict(retrieval_error=[1], step_error=[2])
    assert findings(trace)[0]["kind"] == "context"
