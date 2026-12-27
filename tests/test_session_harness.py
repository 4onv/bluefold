"""Structural diagnostics in synthetic native session logs."""

import json

import pytest

from bluefold.session_reader import read_session

from .test_session_reader import (
    END,
    META,
    QUESTION,
    REPLY,
    SECRET,
    START,
    assert_private,
    event,
    item,
    message,
    raw,
)


def read(provider, *rows):
    result = read_session(provider, raw(*rows))
    assert_private(result)
    return result


def test_codex_repeats_need_identical_arguments_and_the_same_turn():
    def call(key, arguments, tool=SECRET):
        return item("function_call", name=tool, call_id=key, arguments=json.dumps(arguments))

    def done(key, code=0):
        return event("exec_command_end", call_id=key, exit_code=code)

    a = {"path": SECRET, "limit": 3}
    b = {"limit": 3, "path": SECRET}
    trace = read("codex", META, START, call("a", a), done("a", 1), call("b", b), done("b"),
                 call("c", dict(a, limit=2)), done("c"), call("d", b, "other"), done("d"), END,
                 START, call("a", a), done("a"), END)
    assert trace["harness"]["repeats"] == [dict(previous=1, step=2, ordered=True)]
    assert trace["events"][1]["status"] == "error"


def test_codex_cumulative_counts_and_repeated_snapshots_are_not_requests():
    def counts(i, o, cached):
        return dict(input_tokens=i, output_tokens=o, cached_input_tokens=cached)

    a, b, total = counts(100, 5, 40), counts(200, 3, 120), counts(300, 8, 160)
    duplicate = event("token_count", info=dict(total_token_usage=total, last_token_usage=b))
    trace = read("codex", META, START, event("token_count", info=dict(total_token_usage=a, last_token_usage=a)),
                 dict(type="token_usage_record", payload=dict(thread_token_usage=total, usage=b)), duplicate, duplicate, END)
    assert trace["inputTokens"] == 300 and trace["outputTokens"] == 8
    assert trace["harness"]["cachedTokens"] == 160
    assert trace["harness"]["requests"] == [dict(step=0, inputTokens=100, outputTokens=5, cachedTokens=40),
                                            dict(step=0, inputTokens=200, outputTokens=3, cachedTokens=120)]
    trace = read("codex", META, START, event("token_count", info=dict(total_token_usage=total)), END)
    assert trace["harness"]["cachedTokens"] == 160
    assert trace["harness"]["requests"] == []


def test_codex_delegation_and_missing_or_ambiguous_arguments():
    rows = [META, START]
    for key, options in [
        ("1", {}), ("2", {}), ("3", dict(arguments="not-json")), ("4", dict(arguments="not-json")),
        ("5", dict(arguments="{}")), ("6", dict(namespace="other", arguments="{}")),
    ]:
        rows.extend([item("function_call", name=SECRET, call_id=key, **options),
                     item("function_call_output", call_id=key, status="completed")])
    trace = read("codex", *rows, event("user_message"),
                 item("function_call", name=SECRET, call_id="7", arguments="{}"),
                 item("function_call_output", call_id="7", status="completed"),
                 item("function_call", name="spawn_agent", call_id="8"),
                 item("function_call_output", call_id="8", status="completed"), END)
    assert trace["harness"]["comparable"] == [5, 6, 8]
    assert trace["harness"]["agents"] == [9]
    assert trace["harness"]["repeats"] == []


def test_codex_no_last_known_cache_total_for_a_new_or_unfinished_turn():
    stats = dict(input_tokens=12, output_tokens=6, cached_input_tokens=5)
    usage = event("token_count", info=dict(total_token_usage=stats, last_token_usage=stats))
    for tail in [(START, END), (START,)]:
        trace = read("codex", META, START, usage, END, *tail)
        assert trace["inputTokens"] is None
        assert trace.get("harness", {}).get("cachedTokens") is None


def test_claude_duplicate_snapshots_differ_from_repeated_and_concurrent_calls():
    def call(key):
        return message("assistant", [dict(type="tool_use", id=key, name=SECRET, input={"q": SECRET})], id=key)

    def done(key):
        return message("user", [dict(type="tool_result", tool_use_id=key, content=SECRET)])

    trace = read("claude", QUESTION, call("a"), call("a"), call("b"), done("a"), done("b"),
                 call("c"), done("c"), QUESTION, call("d"), done("d"), REPLY)
    assert trace["harness"]["comparable"] == [1, 2, 3, 5]
    assert trace["harness"]["repeats"] == [dict(previous=1, step=2, ordered=False),
                                          dict(previous=2, step=3, ordered=True)]


def test_claude_links_child_request_only_with_a_recorded_parent():
    request = message("assistant", [dict(type="tool_use", name="Agent", id=SECRET, input={"prompt": SECRET})],
                      id="run", usage=dict(input_tokens=20, output_tokens=1))
    child = message("assistant", SECRET, id="child", usage=dict(input_tokens=200, output_tokens=5))
    answer = message("user", [dict(type="tool_result", tool_use_id=SECRET, content=SECRET)])
    for parent, anchor in ((SECRET, 2), ("different", None)):
        trace = read("claude", QUESTION, request, dict(child, parent_tool_use_id=parent), answer, REPLY)
        assert trace["events"][2]["parent"] == (1 if anchor is not None else None)
        assert trace["harness"]["requests"][1]["step"] == anchor


@pytest.mark.parametrize("tool", ["Task", "Agent"])
def test_claude_request_uses_last_counters_first_step_and_explicit_cache_only(tool):
    usage = dict(input_tokens=10, cache_creation_input_tokens=5, cache_read_input_tokens=20, output_tokens=2)
    thinking = message("assistant", [dict(type="thinking", thinking=SECRET)], id="same", usage=usage)
    request = message("assistant", [dict(type="tool_use", name=tool, id=SECRET, input={"prompt": SECRET})],
                      id="same", usage=dict(usage, output_tokens=7))
    answer = message("user", [dict(type="tool_result", tool_use_id=SECRET, content=SECRET)])
    trace = read("claude", QUESTION, thinking, request, request, answer, REPLY)
    assert trace["inputTokens"] == 41 and trace["outputTokens"] == 12
    assert trace["harness"]["cachedTokens"] == 21
    assert trace["harness"]["agents"] == [2]
    assert trace["harness"]["requests"] == [dict(step=1, inputTokens=35, outputTokens=7, cachedTokens=20),
                                            dict(step=3, inputTokens=6, outputTokens=5, cachedTokens=1)]
    missing = message("assistant", SECRET, id="no-cache", usage=dict(input_tokens=1, output_tokens=1))
    incomplete = read("claude", QUESTION, missing, REPLY)["harness"]
    assert incomplete["cachedTokens"] is None and incomplete["requests"][0]["cachedTokens"] is None
