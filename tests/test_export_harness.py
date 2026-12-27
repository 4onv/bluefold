"""Exercise diagnostics through actual CLI and OTLP export imports."""

import json

import pytest

from bluefold import api, traces
from bluefold.trace_readers import parse_trace

from .test_trace_readers import END, SECRET, TRACE_ID, TURN, otlp, span, stream


def codex(tag, key, kind="command_execution", **fields):
    return dict(type="item." + tag, item=dict(id=key, type=kind, **fields))


def test_exec_tracks_start_order_and_counts_cached_tokens_only_once(tmp_path):
    args = dict(command=SECRET)
    export = stream(
        TURN, codex("started", "a", **args), codex("updated", "a", **args),
        codex("started", "b", **args), codex("completed", "a", exit_code=1),
        codex("completed", "b", exit_code=1), codex("started", "c", **args),
        codex("completed", "c", exit_code=0), codex("completed", "d", **args, exit_code=0),
        codex("completed", "e", "collab_tool_call", tool="spawn_agent", prompt=SECRET),
        codex("completed", "f", "collab_tool_call", tool="wait"), END,
        TURN, codex("completed", "a", **args, exit_code=0), END,
    )
    parsed = parse_trace(export)
    data = parsed["harness"]
    assert data["repeats"] == [
        dict(previous=1, step=2, ordered=False),  # Started concurrently.
        dict(previous=2, step=3, ordered=True),
        dict(previous=3, step=4, ordered=False),  # Only the end was logged.
    ]
    assert data["comparable"] == [1, 2, 3, 4, 9]
    assert data["agents"] == [5]
    assert data["requests"] == []  # Turn totals do not represent individual requests.
    assert data["cachedTokens"] == 12 and parsed["inputTokens"] == 20
    saved = api.import_trace(tmp_path, export, "Commands", "v1")
    with traces.store(tmp_path) as db:
        assert traces.read(db, saved["id"])["harness"] == data
    assert "harness" not in saved and "harnessDiagnostics" in saved
    assert "harness" not in api.traces(tmp_path)[0] and SECRET not in json.dumps(saved)
    assert SECRET not in json.dumps(parsed)
    assert all(SECRET.encode() not in path.read_bytes() for path in tmp_path.rglob("*") if path.is_file())


def test_exec_mcp_calls_need_matching_servers_and_complete_arguments():
    def mcp(key, server=SECRET, **fields):
        return codex("completed", key, "mcp_tool_call", server=server, tool=SECRET, **fields)

    args = {"x": 0, "y": [1, 2]}
    parsed = parse_trace(stream(TURN,
        mcp("1", arguments=args), mcp("2", server="other", arguments=args),
        mcp("3", arguments='{"y":[1,2], "x": 0}'), mcp("4", arguments={"x": 0, "y": [2, 1]}),
        mcp("5"), mcp("6", arguments="redacted"), mcp("7", arguments=args), mcp("7", arguments=args), END))
    data = parsed["harness"]
    assert data["comparable"] == [1, 2, 3, 4]
    assert data["repeats"] == [dict(previous=1, step=3, ordered=False)]
    assert SECRET not in json.dumps(parsed)


@pytest.mark.parametrize("usage", [
    {"input_tokens": 100}, {"input_tokens": 1, "cached_input_tokens": 2},
    {"input_tokens": 100, "cached_input_tokens": False},
])
def test_exec_missing_or_invalid_cache_count_in_any_turn_is_unknown(usage):
    parsed = parse_trace(stream(TURN, END, TURN, {"type": "turn.completed", "usage": usage}))
    assert parsed.get("harness", {}).get("cachedTokens") is None
    partial = parse_trace(stream(TURN, END) + '{"type":')
    assert partial.get("harness", {}).get("cachedTokens") is None


def assistant(key, *blocks, parent=None, **usage):
    return dict(type="assistant", parent_tool_use_id=parent, message=dict(id=key, content=blocks, usage=usage))


def call(key, name=SECRET):
    return dict(type="tool_use", name=name, id=key, input={"hidden": SECRET})


def result(key, error=False):
    return dict(type="user", message=dict(content=[dict(type="tool_result", tool_use_id=key,
                                                        is_error=error, content=SECRET)]))


CLAUDE_END = dict(type="result", subtype="success", is_error=False,
                  usage=dict(input_tokens=30, output_tokens=10, cache_read_input_tokens=12, cache_creation_input_tokens=4))


@pytest.mark.parametrize("boundary", [CLAUDE_END, dict(type="system", subtype="init")])
def test_claude_top_level_run_boundaries_separate_calls_without_user_text(boundary):
    parsed = parse_trace(stream(
        assistant("first", call("a"), call("agent", "Agent")), result("a", True), boundary,
        assistant("next", call("b")), result("b"),
        assistant("late", call("c"), parent="agent"), CLAUDE_END,
    ))
    assert parsed["harness"]["repeats"] == []
    assert parsed["harness"]["comparable"] == [0, 1, 3]
    assert parsed["events"][4]["parent"] is None


def test_claude_first_matching_result_survives_duplicates_and_nested_boundaries():
    parsed = parse_trace(stream(
        assistant("first", call("a"), call("agent", "Agent")),
        dict(result("a"), parent_tool_use_id="agent"), result("a", True), result("a"),
        dict(type="system", subtype="init", parent_tool_use_id="agent"),
        assistant("child", call("c"), parent="agent"), result("c"),
        dict(result("c", True), parent_tool_use_id="agent"), dict(CLAUDE_END, parent_tool_use_id="agent"),
        assistant("retry", call("b")), result("b"), CLAUDE_END,
    ))
    assert [e["status"] for e in parsed["events"] if e["kind"] == "tool"] == ["error", "unknown", "error", "ok"]
    assert parsed["events"][3]["parent"] == 1
    assert parsed["harness"]["repeats"] == [dict(previous=0, step=5, ordered=True)]
    assert SECRET not in json.dumps(parsed)


def test_claude_request_fragments_parent_scopes_and_cache_accounting():
    export = stream(
        assistant("message-" + SECRET, call("a"), call("b", "Agent"), input_tokens=1, output_tokens=1),
        assistant("message-" + SECRET, {"type": "text", "text": SECRET},
                  input_tokens=10, cache_creation_input_tokens=4, cache_read_input_tokens=8, output_tokens=6),
        result("a", error=True),
        assistant("child", call("c"), parent="b", input_tokens=10, output_tokens=3, cache_read_input_tokens=4),
        assistant("other", call("d"), input_tokens=10, output_tokens=1), CLAUDE_END,
    )
    parsed = parse_trace(export)
    data = parsed["harness"]
    assert data["comparable"] == [0, 1, 3, 4]
    assert data["repeats"] == [dict(previous=0, step=4, ordered=True)]
    assert data["agents"] == [1] and parsed["events"][3]["parent"] == 1
    assert data["requests"] == [
        dict(step=0, inputTokens=22, outputTokens=6, cachedTokens=8),
        dict(step=3, inputTokens=14, outputTokens=3, cachedTokens=4),
        dict(step=4, inputTokens=10, outputTokens=1, cachedTokens=None),
    ]
    assert parsed["inputTokens"] == 46 and parsed["outputTokens"] == 10 and data["cachedTokens"] == 12
    assert SECRET not in json.dumps(parsed)


def test_claude_missing_inputs_duplicate_ids_or_unresolved_parents_cannot_establish_repeats():
    parsed = parse_trace(stream(
        assistant(None, call("a"), input_tokens=100),
        assistant("orphan", call("b"), parent="unknown", input_tokens=20),
        assistant("dup", call("c"), call("c")),
        assistant("redacted", dict(type="tool_use", id="d", name=SECRET)),
        assistant("nested", call("e"), parent="c"), CLAUDE_END,
    ))
    assert parsed["harness"]["comparable"] == [0]
    assert parsed["harness"]["repeats"] == []
    assert all(request["inputTokens"] is None for request in parsed["harness"]["requests"])


def attribute(name, value):
    return dict(key="gen_ai." + name, value=value)


def test_otlp_model_spans_use_cache_subsets_and_only_link_explicit_agents():
    outer = span(1, "invoke_agent", end=50)
    child = span(2, "invoke_agent", start=2, end=37, parentSpanId=outer["spanId"])
    model = span(3, "chat", start=3, end=30, parentSpanId=child["spanId"])
    orphan = span(4, "invoke_agent", start=4, end=6, parentSpanId="e" * 16)
    model["attributes"].extend([
        attribute("usage.input_tokens", {"intValue": "15"}),
        attribute("usage.cache_read.input_tokens", {"intValue": 12}),
        attribute("usage.output_tokens", {"intValue": 5}),
    ])
    parsed = parse_trace(otlp([model, outer, orphan, child]))
    assert parsed["harness"]["agents"] == [1]
    assert parsed["harness"]["requests"] == [dict(step=2, inputTokens=15, outputTokens=5, cachedTokens=12)]
    assert parsed["inputTokens"] == 15 and parsed["harness"]["cachedTokens"] == 12
    model["attributes"][-2]["value"] = {"intValue": 16}
    data = parse_trace(otlp([outer, child, model]))["harness"]
    assert data["cachedTokens"] is data["requests"][0]["cachedTokens"] is None


@pytest.mark.parametrize("arguments", [
    {"stringValue": json.dumps({"user": SECRET})},
    {"kvlistValue": {"values": [{"key": "user", "value": {"stringValue": SECRET}}]}},
])
def test_otlp_repeated_tool_links_depend_on_parent_arguments_and_timing(arguments):
    root = span(1, "invoke_agent", end=30)
    failed = span(2, start=1, end=5, status=2, parentSpanId=root["spanId"])
    concurrent = span(3, start=3, end=6, parentSpanId=root["spanId"])
    later = span(4, start=8, end=9, parentSpanId=root["spanId"])
    orphan = span(5, start=12, end=16, parentSpanId="f" * 16)
    for tool in (failed, concurrent, later, orphan):
        tool["attributes"].extend([attribute("tool.name", {"stringValue": SECRET}),
                                  attribute("tool.call.arguments", arguments)])
    parsed = parse_trace(otlp([root, later, failed], [concurrent, orphan]))
    data = parsed["harness"]
    assert data["comparable"] == [1, 2, 3]
    assert data["repeats"] == [dict(previous=1, step=2, ordered=False), dict(previous=2, step=3, ordered=True)]
    for raw in (SECRET, TRACE_ID, failed["spanId"]):
        assert raw not in json.dumps(parsed)
    later.pop("startTimeUnixNano")
    assert not parse_trace(otlp([root, failed, later]))["harness"]["repeats"][0]["ordered"]


def test_conflicting_codex_item_ids_do_not_bind_a_tool_to_a_message():
    parsed = parse_trace(stream(TURN, codex("started", "a", command=SECRET), codex("completed", "a", "agent_message"),
                                codex("started", "b", command=SECRET), codex("completed", "b", exit_code=0), END))
    assert parsed["harness"]["comparable"] == [2] and not parsed["harness"]["repeats"]


def test_claude_reused_message_ids_and_orphan_descendants_do_not_claim_context_growth():
    parsed = parse_trace(stream(assistant("start", call("agent", "Task")),
                                assistant("same", {"type": "text"}, input_tokens=1),
                                assistant("same", {"type": "text"}, parent="agent", input_tokens=4000),
                                assistant("same", {"type": "text"}, input_tokens=8000),
                                assistant("lost", call("lost"), parent="missing"),
                                assistant("descendant", {"type": "text"}, parent="lost", input_tokens=9000),
                                CLAUDE_END))
    assert [r["step"] for r in parsed["harness"]["requests"]] == [0]
    assert parsed["harness"]["agents"] == [0]


def test_orphan_model_usage_still_counts_toward_totals_without_implying_a_shared_context():
    root = span(1, "invoke_agent", end=100)
    first = span(2, "chat", start=1, end=10, parentSpanId=root["spanId"])
    orphan = span(3, "chat", start=11, end=20, parentSpanId="e" * 16)
    for model, inputs in ((first, 50), (orphan, 3000)):
        model["attributes"].append(attribute("usage.input_tokens", {"intValue": inputs}))
    first["attributes"].append(attribute("usage.cache_read.input_tokens", {"intValue": 5}))
    parsed = parse_trace(otlp([root, first, orphan]))
    assert parsed["inputTokens"] == 3050 and parsed["harness"]["cachedTokens"] is None
    assert [r["step"] for r in parsed["harness"]["requests"]] == [1]
