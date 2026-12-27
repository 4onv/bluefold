"""Synthetic equivalents of Codex 0.180.0 and Claude Code 2.1.353 local transcripts."""

import json
from itertools import chain, repeat

import pytest

from bluefold import session_reader, trace_review, traces
from bluefold.engine import Problem
from bluefold.session_reader import read_session, session_project
from bluefold.trace_readers import INCOMPLETE

SECRET = "PRIVATE_SESSION_DATA"
DIRECTORY = f"/work/{SECRET}/demo"
META = dict(type="session_meta", payload=dict(id=SECRET, cwd=DIRECTORY, base_instructions=SECRET))


def raw(*rows):
    return [json.dumps(row).encode() + b"\r\n" for row in rows]


def event(kind, **payload):
    return dict(type="event_msg", timestamp=SECRET, payload=dict(type=kind, **payload))


def item(kind, **payload):
    return dict(type="response_item", payload=dict(type=kind, **payload))


def message(role, blocks, **fields):
    return dict(type=role, sessionId=SECRET, cwd=DIRECTORY, uuid=SECRET,
                message=dict(role=role, content=blocks, **fields))


START = event("task_started", turn_id=SECRET)
END = event("task_complete", duration_ms=150, last_agent_message=SECRET)
QUESTION = message("user", SECRET)
REPLY = message("assistant", [dict(type="text", text=SECRET)], id=SECRET, stop_reason="end_turn",
                usage=dict(input_tokens=2, cache_read_input_tokens=1, cache_creation_input_tokens=3, output_tokens=5))


def assert_private(result):
    assert set(result) - {"harness"} == {"source", "status", "durationMs", "inputTokens", "outputTokens", "events", "notes"}
    assert all(set(e) == {"kind", "label", "status", "parent", "startMs", "durationMs"} for e in result["events"])
    if "harness" in result:
        harness = result["harness"]
        assert set(harness) == {"comparable", "repeats", "requests", "agents", "cachedTokens"}

        def index(i):
            return type(i) is int and 0 <= i < len(result["events"])

        def count(n):
            return n is None or type(n) is int and 0 <= n < 2**53

        assert count(harness["cachedTokens"])
        for group in ("comparable", "repeats", "requests", "agents"):
            assert isinstance(harness[group], list)
        for step in harness["comparable"] + harness["agents"]:
            assert index(step) and result["events"][step]["kind"] == "tool"
        for entry in harness["repeats"]:
            assert set(entry) == {"previous", "step", "ordered"}
            assert index(entry["previous"]) and index(entry["step"]) and entry["previous"] < entry["step"]
            assert type(entry["ordered"]) is bool
        for entry in harness["requests"]:
            assert set(entry) == {"step", "inputTokens", "outputTokens", "cachedTokens"}
            assert entry["step"] is None or index(entry["step"])
            assert all(count(entry[k]) for k in ("inputTokens", "outputTokens", "cachedTokens"))
    stored = traces.make(result, "Case", "1")
    assert stored["outcome"] == "unknown"
    assert SECRET not in json.dumps(stored)
    assert SECRET not in trace_review.preview(stored)


@pytest.mark.parametrize("provider,metadata", [("codex", META), ("claude", QUESTION)])
def test_project_stops_on_first_known_metadata_and_uses_a_bounded_prefix(provider, metadata):
    def source():
        yield from raw(dict(type="attachment", cwd=SECRET), dict(type="tool_result", input=dict(cwd=SECRET)))
        yield b"\xef\xbb\xbf" + raw(metadata)[0]
        pytest.fail("Should stop after metadata")

    assert session_project(provider, source()) == DIRECTORY
    assert session_project(provider, [b"0" * (128 * 1024), *raw(metadata)]) is None
    assert session_project(provider, raw(dict(type="user", cwd=SECRET, session_id=SECRET))) is None
    assert session_project(provider, raw(dict(type="turn_context", payload=dict(cwd="bad\npath")))) is None


def test_codex_two_representations_of_each_attempt_and_of_usage():
    rows = [META, START, item("message", role="developer", content=SECRET)]
    for i, code in enumerate((7, 0), 1):
        key = f"{SECRET}{i}"
        usage = dict(input_tokens=11 * i, output_tokens=4 * i, cached_input_tokens=5, reasoning_output_tokens=3)
        rows.extend([
            item("function_call", name="exec_command", call_id=key, arguments=SECRET),
            event("item_completed", item=dict(type="CommandExecution", id=key, exit_code=code, command=SECRET)),
            item("function_call_output", call_id=key, output=SECRET),
            dict(type="token_usage_record", payload=dict(thread_token_usage=usage, usage=usage)),
            event("token_count", info=dict(total_token_usage=usage, last_token_usage=usage)),
        ])
    result = read_session("codex", raw(*rows, item("message", role="assistant", content=SECRET), END))
    assert_private(result)
    assert result["status"] == "ok" and result["source"] == "codex"
    assert (result["inputTokens"], result["outputTokens"], result["durationMs"]) == (22, 8, 150)
    assert [(e["status"], e["parent"]) for e in result["events"] if e["kind"] == "tool"] == [("error", 0), ("ok", 0)]


def test_different_codex_turns_do_not_share_calls_or_assume_missing_usage():
    result = read_session("codex", raw(
        META, START, item("custom_tool_call", call_id="1", name=SECRET),
        item("custom_tool_call_output", call_id="1", status="failed"),
        event("token_count", info=dict(total_token_usage=dict(input_tokens=10, output_tokens=2))), END,
        event("turn_started"), item("function_call", name=SECRET, call_id="1"),
        event("exec_command_end", call_id="1", exit_code=0), event("turn_complete", duration_ms=20),
    ))
    assert_private(result)
    assert result["status"] == "ok" and result["durationMs"] == 170
    assert result["inputTokens"] is result["outputTokens"] is None
    assert [e["status"] for e in result["events"] if e["kind"] == "tool"] == ["error", "ok"]


def test_codex_failure_and_unstructured_tool_data():
    result = read_session("codex", raw(
        META, START, item("function_call", call_id=SECRET, name=SECRET),
        item("function_call_output", call_id=SECRET, output="Success! exit code 0"),
        event("task_complete", error={"message": SECRET}),
    ))
    assert_private(result)
    assert result["status"] == "error"
    assert result["events"][1]["status"] == "unknown"


def test_claude_failed_then_recovered_and_usage_per_message():
    rows = [dict(type="queue-operation", content=SECRET), QUESTION]
    for i in range(2):
        key = f"{SECRET}{i}"
        rows.extend([
            message("assistant", [dict(type="thinking", thinking=SECRET)], id=key, usage=dict(input_tokens=10, output_tokens=1)),
            message("assistant", [dict(type="tool_use", id=key, name=SECRET, input=SECRET)], id=key,
                    usage=dict(input_tokens=10, output_tokens=2), stop_reason="tool_use"),
            message("user", [dict(type="tool_result", tool_use_id=key, content=SECRET, **({"is_error": True} if i == 0 else {}))]),
        ])
    result = read_session("claude", raw(*rows, REPLY, dict(type="last-prompt", lastPrompt=SECRET), dict(type="cost-state")))
    assert_private(result)
    assert result["source"] == "claude" and result["status"] == "ok"
    assert (result["inputTokens"], result["outputTokens"], result["durationMs"]) == (26, 9, None)
    assert [e["status"] for e in result["events"] if e["kind"] == "tool"] == ["error", "ok"]


def test_claude_error_and_unavailable_usage():
    result = read_session("claude", raw(QUESTION, REPLY, QUESTION, {**REPLY, "isApiErrorMessage": True,
        "message": {"role": "assistant", "id": "next", "content": SECRET, "usage": {"input_tokens": True, "output_tokens": 2**53}}}))
    assert_private(result)
    assert result["status"] == "error"
    assert result["inputTokens"] is result["outputTokens"] is None


@pytest.mark.parametrize("provider,lines", [
    ("codex", raw(META, START)),
    ("codex", raw(META, START, item("function_call", call_id=SECRET, name=SECRET), END)),
    ("codex", [*raw(META, START, END), b'{"type": "event_msg", "payload":']),
    ("claude", raw(QUESTION, REPLY, QUESTION)),
    ("claude", raw(QUESTION, message("assistant", [dict(type="text", text=SECRET)]))),
    ("claude", [*raw(QUESTION, REPLY), b'{"type": "user", "message": "\xe2']),
])
def test_unknown_for_partial_or_pending_sessions(provider, lines):
    result = read_session(provider, iter(lines))
    assert_private(result)
    assert result["status"] == "unknown" and INCOMPLETE in result["notes"]
    assert result["inputTokens"] is result["outputTokens"] is result["durationMs"] is None


@pytest.mark.parametrize("provider,lines", [
    ("other", raw(META, START)),
    ("codex", []), ("codex", raw(META)), ("codex", raw(START, END)),
    ("codex", raw(META, START, dict(type="session_meta", payload=dict(id="another")))),
    ("claude", raw(QUESTION, {**REPLY, "sessionId": "another"})),
    ("claude", raw(META, START, END)), ("codex", raw(QUESTION, REPLY)),
    ("codex", [*raw(META), b'{"invalid":', *raw(START, END)]),
    ("claude", raw(QUESTION, {"type": "assistant", "sessionId": SECRET}, REPLY)),
    ("codex", raw(dict(type="thread.started", thread_id=SECRET))),
    ("claude", raw(dict(type="assistant", session_id=SECRET, message=REPLY["message"]))),
    ("codex", [b"[]"]), ("claude", [b"\xff\xff"]), ("claude", [b"[" * 10000]),
])
def test_reject_other_sources_and_malformed_input_without_echo(provider, lines):
    with pytest.raises(Problem) as error:
        read_session(provider, lines)
    assert SECRET not in json.dumps(error.value.as_dict())


def test_session_limits_are_enforced_during_read(monkeypatch):
    def calls(count):
        return chain(raw(META), repeat(raw(item("reasoning"))[0], count))

    assert len(read_session("codex", calls(5000))["events"]) == 5000
    with pytest.raises(Problem, match="5000"):
        read_session("codex", calls(5001))
    with pytest.raises(Problem, match="5000"):
        read_session("claude", raw(message("assistant", [dict(type="text")] * 5001)))
    with pytest.raises(Problem, match="100,000"):
        read_session("codex", chain(raw(META, START), repeat(b"\n", 99_999)))
    with pytest.raises(Problem, match="4 MiB"):
        read_session("codex", [b"x" * (4 * 1024 * 1024 + 1)])
    monkeypatch.setattr(session_reader, "_MAX_SIZE", len(raw(META)[0]))
    with pytest.raises(Problem, match="64 MiB"):
        read_session("codex", raw(META, START))


def test_codex_wrapped_output_uses_exit_metadata_and_ignores_text():
    failed = json.dumps(dict(output=SECRET, metadata=dict(exit_code=3)))
    result = read_session("codex", raw(
        META, START, event("item_completed", item=dict(type="UserMessage", content=SECRET)),
        item("function_call", name="shell", call_id=SECRET), item("function_call_output", call_id=SECRET, output=failed),
        item("function_call", name="shell", call_id="retry"), item("function_call_output", call_id="retry", output="{not json"),
        END,
    ))
    assert_private(result)
    assert [e["status"] for e in result["events"] if e["kind"] == "tool"] == ["error", "unknown"]


def test_malformed_record_is_not_a_live_tail():
    for row in [b'{"bad":###', b'{"type":"event_msg"}', b'{"type":"event_msg","payload":[]}']:
        with pytest.raises(Problem):
            read_session("codex", [*raw(META, START, END), row])


def test_claude_repeated_tool_snapshots_count_once():
    call = message("assistant", [dict(type="tool_use", id="a", name=SECRET)], id="call", usage=dict(input_tokens=1, output_tokens=1))
    result = read_session("claude", raw(QUESTION, call, call, message("user", [dict(type="tool_result", tool_use_id="a")]), REPLY))
    assert_private(result)
    assert [e["status"] for e in result["events"] if e["kind"] == "tool"] == ["ok"]
    assert result["status"] == "ok" and result["inputTokens"] == 7
