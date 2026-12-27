"""Evidence for single-version efficiency experiments stays local to the selected traces."""

import json
from copy import deepcopy

import pytest

from bluefold import agent_metrics, api, efficiency, traces
from bluefold.engine import Problem


def case(name, **fields):
    return dict(id=name, name=name, version="v1", outcome="pass", use="regression") | fields


def test_missing_workflow_error_count_does_not_imply_zero_errors():
    row = case("a", toolCalls=2, toolErrors=0, toolErrorsReported=False)
    report = efficiency.analyze([row])
    assert report["toolCalls"] == 2 and report["toolErrors"] is None
    assert report["top"][0]["toolErrors"] is None


def test_refund_summary_links_a_measured_failure_to_an_editable_plan(tmp_path):
    api.example_traces(tmp_path)
    report = api.agent_efficiency(tmp_path, "1.7", example=True)
    assert api.agent_efficiency(tmp_path, "1.7")["cases"] == 0
    assert api.agent_efficiency(tmp_path, "other", example=True)["cases"] == 0
    with pytest.raises(Problem):
        api.agent_efficiency(tmp_path, "1.7", example="false")
    assert report["cases"] == 8 and report["metrics"]["pass"] == 6
    assert report["failedTokens"] == 1484
    assert report["failedTokenShare"] == 1484 / 5828
    assert (report["toolTraces"], report["toolCalls"], report["toolErrors"], report["errorTraces"]) == (8, 11, 5, 3)
    assert report["rankedBy"] == "tokens" and len(report["top"]) == 5
    first = report["top"][0]
    assert (first["name"], first["outcome"], first["tokens"], first["toolErrors"]) == ("RF-018", "fail", 760, 2)
    plan = report["experiment"]
    assert (plan["id"], plan["kind"], plan["metric"]) == (first["id"], "tools", "correctness")
    trace = api.trace(tmp_path, first["id"])
    assert not trace.get("changeKind")
    saved = api.plan_trace_change(tmp_path, revision=trace["revision"], **plan)
    assert saved["changeTarget"] == plan["target"] and saved["changeNote"] == plan["note"]
    assert efficiency.analyze([saved])["experiment"] is None


def test_external_check_decides_failure_and_unknown_stays_in_the_denominator(tmp_path):
    api.import_agent_run(tmp_path, "v1", [
        dict(id=name, prompt="PRIVATE input", expected="PRIVATE answer", response="PRIVATE answer",
             verdict=verdict, inputTokens=incoming, outputTokens=1, costUsd=cost)
        for name, verdict, incoming, cost in [("a", "pass", 3, 2), ("b", "unknown", 4, 1), ("c", "fail", 10, 0)]
    ])
    with traces.store(tmp_path) as db:
        rows = list(traces.records(db))
    before = deepcopy(rows)
    report = efficiency.analyze(rows)
    assert report == api.agent_efficiency(tmp_path, "v1")
    assert rows == before and "PRIVATE" not in json.dumps(report)
    assert report["metrics"] == agent_metrics.measurements(rows)
    assert report["metrics"]["tokensPerPass"] == 20
    assert report["failedTokenShare"] == 11 / 20 and report["rankedBy"] == "cost"
    assert [r["outcome"] for r in report["top"]] == ["pass", "unknown", "fail"]
    assert all(r["toolCalls"] is r["toolErrors"] is None for r in report["top"])
    assert report["toolTraces"] == report["errorTraces"] == 0
    assert report["experiment"]["metric"] == "cost" and report["experiment"]["kind"] == "context"


def test_partial_telemetry_ranks_only_observations_and_cannot_support_a_savings_target():
    rows = [case("a", inputTokens=80, outputTokens=2, costUsd=1), case("b", inputTokens=90, outcome="fail")]
    report = efficiency.analyze(rows)
    assert report["metrics"]["tokenCount"] == report["metrics"]["costCount"] == 1
    assert report["failedTokens"] is report["failedTokenShare"] is None
    assert report["metrics"]["totalCostUsd"] is report["metrics"]["tokensPerPass"] is None
    assert report["experiment"] is None and report["rankedBy"] == "cost"
    assert [r["name"] for r in report["top"]] == ["a"]
    rows[1].update(outputTokens=1)
    report = efficiency.analyze(rows)
    assert report["rankedBy"] == "tokens" and report["failedTokens"] == 91
    assert report["experiment"]["metric"] == "tokens"


def test_runtime_and_tool_errors_do_not_change_task_outcomes():
    row = case("a", toolCalls=3, toolErrors=1, status="error")
    calls = efficiency.analyze([row])
    assert calls["rankedBy"] == "calls" and calls["experiment"] is None
    assert calls["top"][0]["outcome"] == "pass" and calls["errorTraces"] == 1
    timed = efficiency.analyze([dict(row, durationMs=100)])
    assert timed["rankedBy"] == "duration" and timed["experiment"]["metric"] == "latency"
    assert timed["experiment"]["kind"] == "tools"
    assert timed["failedTokens"] is None


def test_zero_empty_and_missing_measurements_never_claim_efficiency():
    for rows in ([], [case("a", toolCalls=0, toolErrors=0)], [case("a", inputTokens=0, outputTokens=0, costUsd=0)]):
        report = efficiency.analyze(rows)
        assert report["failedTokenShare"] is report["rankedBy"] is report["experiment"] is None
        assert report["top"] == []
    assert report["failedTokens"] == 0 and report["metrics"]["totalCostUsd"] == 0
    failed = efficiency.analyze([case("a", inputTokens=2, outputTokens=1, outcome="fail")])
    assert failed["failedTokenShare"] == 1 and failed["metrics"]["tokensPerPass"] is None


@pytest.mark.parametrize("fields", [{"version": "v2"}, {"example": True}])
def test_do_not_pool_origins_or_versions(fields):
    with pytest.raises(Problem, match="one version"):
        efficiency.analyze([case("a"), case("b", **fields)])


@pytest.mark.parametrize("fields", [dict(use="none"), dict(use="train"), dict(trialEdited=True), dict(promptTrial=True),
                                    dict(changeKind="prompt"), dict(reviewedWith="prior"), dict(verdict="unknown")])
def test_ranked_observations_need_an_eligible_case_for_a_new_plan(fields):
    rows = [case(name, inputTokens=1, outputTokens=2, **fields) for name in ("b", "a")]
    report = efficiency.analyze(rows)
    assert [r["name"] for r in report["top"]] == ["a", "b"]
    assert report["experiment"] is None


def test_unmetered_tool_failure_can_inform_a_correctness_experiment_only():
    rows = [case("a", costUsd=1), case("b", outcome="fail", toolCalls=1, toolErrors=1)]
    report = efficiency.analyze(rows)
    assert report["rankedBy"] == "cost" and [r["id"] for r in report["top"]] == ["a"]
    assert report["experiment"]["id"] == "b" and report["experiment"]["metric"] == "correctness"
