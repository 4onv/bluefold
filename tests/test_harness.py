"""Trace evidence, experiment suggestions and the boundary with release scoring."""

import json

import pytest

from bluefold import api, traces

from .test_export_harness import CLAUDE_END, assistant, attribute, call, result
from .test_trace_readers import SECRET, otlp, span, stream


def labels(project, trace, actual="yes"):
    return api.label_trace(project, trace["id"], trace["revision"], "Same task", "yes", actual, "regression")


def calls(*errors):
    rows = []
    for i, error in enumerate(errors):
        key = f"tool-{i}"
        rows.extend([assistant(f"request-{i}", call(key), input_tokens=10, output_tokens=1), result(key, error)])
    return stream(*rows, CLAUDE_END)


def test_harness_follows_evidence_and_never_replaces_a_task_or_suite_score(tmp_path):
    trace = labels(tmp_path, api.import_trace(tmp_path, calls(True, True, False, False), "lookup", "base"))
    stats = trace["harnessDiagnostics"]["metrics"]
    assert (stats["retries"], stats["failedRetries"], stats["afterSuccess"]) == (2, 1, 1)
    duplicate, retry = trace["harnessDiagnostics"]["findings"]
    assert duplicate["steps"] == [2, 3] and retry["steps"] == [0, 1, 2]
    assert trace["outcome"] == "pass"
    assert duplicate["proposal"]["kind"] == "tools" and duplicate["proposal"]["metric"] == "tokens"
    assert retry["proposal"]["kind"] == "workflow"
    plan = api.plan_trace_change(tmp_path, trace["id"], trace["revision"], threshold=10, **duplicate["proposal"])
    new = labels(tmp_path, api.import_trace(tmp_path, calls(False), "lookup", "new"), actual="no")
    card = api.agent_scorecard(tmp_path, "base", "new", plan_id=plan["id"])
    comparison = card["rows"][0]["harnessComparison"]
    assert comparison["afterSuccess"] == [1, 0] and comparison["retries"] == [2, 0]
    assert card["goal"]["reason"] == "regression" and card["evidence"]["status"] == "blocked"
    assert "harnessComparison" not in json.dumps(api.decision_report(tmp_path, "base", "new", plan["id"]))
    assert not api.monitor_insights(tmp_path, [{"id": new["id"], "revision": new["revision"]}])["harness"]
    groups = api.monitor_insights(tmp_path)["harness"]
    assert {g["code"] for g in groups} == {"repeated_success", "retry"}
    assert all([r["id"] for r in g["cases"]] == [plan["id"]] for g in groups)
    assert SECRET not in json.dumps(groups)
    assert "harness" not in json.dumps(api.traces(tmp_path))
    assert "harness" not in api.trace_message(tmp_path, plan["id"])
    assert "harness" not in api.diagnosis_preview(tmp_path, "Review reliability")["message"]


def test_parallel_calls_are_not_classified_as_retries_or_unnecessary_work(tmp_path):
    text = stream(assistant("a", call("a"), call("b")), result("a", True), result("b"), CLAUDE_END)
    trace = api.import_trace(tmp_path, text, "lookup", "base")
    stats = trace["harnessDiagnostics"]["metrics"]
    assert stats["uncertain"] == 1 and stats["retries"] == stats["afterSuccess"] == 0
    finding, = trace["harnessDiagnostics"]["findings"]
    assert finding["proposal"] is None
    assert "harness" not in api.preview_trace(text)


@pytest.mark.parametrize(("start", "peak", "growth"), [(1000, 2024, True), (1000, 2023, False),
                                                      (2000, 3999, False), (0, 5000, False)])
def test_input_growth_needs_both_thresholds_and_includes_cache_once(tmp_path, start, peak, growth):
    reply = dict(type="text")
    text = stream(assistant("1", reply, input_tokens=start, cache_read_input_tokens=0),
                  assistant("2", reply, input_tokens=peak - 100, cache_read_input_tokens=100), CLAUDE_END)
    trace = labels(tmp_path, api.import_trace(tmp_path, text, "test", "base"))
    data = trace["harnessDiagnostics"]
    assert data["metrics"]["peakInput"] == peak and data["metrics"]["cachedTokens"] == 12
    assert bool(data["findings"]) == growth
    if growth:
        item, = data["findings"]
        assert item["steps"] == [0, 1] and item["proposal"]["kind"] == "context"
        assert "Cache reads · 0 → 100" in item["detail"]


def test_nested_delegation_uses_only_linked_requests_and_union_of_timed_spans(tmp_path):
    def event(i, op, start, end, parent=None, tokens=None):
        record = span(i, op, start=start * 10**6, end=end * 10**6)
        if parent:
            record["parentSpanId"] = parent["spanId"]
        if tokens is not None:
            for key, amount in (("input", tokens), ("output", 1)):
                record["attributes"].append(attribute(f"usage.{key}_tokens", {"intValue": str(amount)}))
        return record

    root = event(1, "invoke_agent", 0, 1000)
    first = event(2, "invoke_agent", 100, 500, root)
    nested = event(3, "invoke_agent", 200, 300, first)
    parallel = event(4, "invoke_agent", 400, 700, root)
    model = event(5, "chat", 220, 270, nested, 3000)
    records = [root, first, nested, parallel, event(6, "chat", 10, 40, root, 25), model,
               event(7, "chat", 310, 350, first, 200), event(8, "chat", 440, 470, parallel, 10)]
    trace = api.import_trace(tmp_path, otlp(records), "delegation", "base")
    data = trace["harnessDiagnostics"]
    assert [f["code"] for f in data["findings"]] == ["delegation"]  # No growth between distinct branches.
    metrics = data["metrics"]
    assert metrics["agents"] == 3 and metrics["childTimeMs"] == 600
    assert metrics["childRequests"] == metrics["childMeasured"] == 3
    assert metrics["childTokens"] == 3213
    assert trace["inputTokens"] + trace["outputTokens"] == 3239
    model["attributes"].pop()
    parallel.pop("startTimeUnixNano")
    partial = api.import_trace(tmp_path, otlp(records), "delegation", "partial")["harnessDiagnostics"]["metrics"]
    assert partial["childMeasured"] == 2 and partial["childTokens"] is partial["childTimeMs"] is None


def test_missing_and_legacy_evidence_remains_unknown(tmp_path):
    trace = api.import_trace(tmp_path, calls(False, False), "lookup", "base")
    with traces.store(tmp_path, writing=True) as db:
        old = traces.read(db, trace["id"])
        old.pop("harness")
        revision = traces.persist(db, old)["revision"]
    legacy = api.trace(tmp_path, trace["id"])
    assert legacy["revision"] == revision and legacy["harnessDiagnostics"]["findings"] == []
    assert legacy["harnessDiagnostics"]["metrics"]["comparable"] == 0
    api.import_agent_run(tmp_path, "answers", [dict(id="case", prompt="test", expected="a", response="a")])
    answer = api.traces(tmp_path)[0]
    assert "harnessDiagnostics" not in api.trace(tmp_path, answer["id"])


def test_live_snapshot_uses_same_sanitized_evidence(tmp_path):
    path = tmp_path / "raw.jsonl"
    path.write_text(calls(True, False))
    preview = api.poll_trace(str(path))
    assert "harness" not in preview["trace"] and SECRET not in json.dumps(preview)
    saved = api.save_trace_snapshot(tmp_path / "project", str(path), preview["cursor"], "case", "v1")
    assert saved["harnessDiagnostics"]["metrics"]["retries"] == 1
    assert SECRET not in json.dumps(saved)


def test_distinct_user_turns_and_parallel_root_agents_are_not_one_scope(tmp_path):
    next_task = dict(type="user", message=dict(content=[dict(type="text", text=SECRET)]))
    text = stream(assistant("1", call("a")), result("a", True), next_task, assistant("2", call("b")), result("b"), CLAUDE_END)
    trace = api.import_trace(tmp_path, text, "turns", "base")
    assert trace["harnessDiagnostics"]["findings"] == []
    wrapper = span(1, "invoke_workflow", end=100)
    agents = [span(i, "invoke_agent", start=i, end=95, parentSpanId=wrapper["spanId"]) for i in (2, 3)]
    prompts = [span(i, "chat", start=i * 10, end=i * 10 + 1, parentSpanId=agent["spanId"]) for i, agent in enumerate(agents, 4)]
    for model, size in zip(prompts, (30, 4000), strict=True):
        model["attributes"].append(attribute("usage.input_tokens", {"intValue": size}))
    data = api.import_trace(tmp_path, otlp([wrapper, *agents, *prompts]), "roots", "base")["harnessDiagnostics"]
    assert data["metrics"]["agents"] == 0 and data["findings"] == []
