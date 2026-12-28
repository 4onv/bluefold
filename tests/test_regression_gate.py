"""The automation gate consumes the same snapshot as Verify."""

import json

import pytest

from bluefold import api, traces, workflows
from bluefold.engine import Problem
from bluefold.regression_gate import evaluate


def answer(case="task", response="PRIVATE_yes", **options):
    return dict(dict(id=case, prompt="PRIVATE_input " + case, expected="PRIVATE_yes", response=response,
                     durationMs=50, inputTokens=8, outputTokens=2, costUsd=.25), **options)


def compare(place, before, after, **options):
    api.import_agent_run(place, "PRIVATE_baseline", before)
    api.import_agent_run(place, "PRIVATE_candidate", after)
    return api.agent_scorecard(place, "PRIVATE_baseline", "PRIVATE_candidate", for_regression=True, **options)


def checks(result):
    return {item["id"]: item["status"] for item in result["checks"]}


def issues(result):
    return {(i["id"], i["reason"]) for i in result["issues"]}


def test_gate_is_stable_and_export_only_contains_aggregates_and_explicit_case_ids(place):
    secret = dict(id="PRIVATE_rule", fingerprint="PRIVATE_judge", kind="state")
    observed = dict(check=secret, verdict="pass", state=dict(source="live", fingerprint="PRIVATE_state"))
    card = compare(place, [answer(**observed)], [answer(**observed)], require_checks=True)
    original = json.dumps(card)
    result = evaluate(card)
    assert original == json.dumps(card) and result == evaluate(card)
    assert result["status"] == "passed" and result["schemaVersion"] == 1
    assert result["before"] == result["after"]
    assert result["after"]["passRate"] == 100 and result["after"]["count"] == 1
    assert result["issues"] == [] and set(checks(result).values()) == {"passed"}
    report = json.dumps(result, allow_nan=False)
    assert all(field not in report for field in ("PRIVATE", "stamp", "rows", str(place), card["rows"][0]["before"]["id"]))


def test_regression_beats_higher_pass_rate_and_missing_data(place):
    card = compare(place, [answer("A"), answer("B", "wrong"), answer("C", "wrong"), answer("D")],
                   [answer("B"), answer("C"), answer("A", "wrong")])
    result = evaluate(card, min_pass_rate=0)
    assert result["status"] == "failed"
    assert (result["cases"], result["excluded"], result["fixed"], result["regressed"]) == (3, 1, 2, 1)
    assert issues(result) == {("A", "regressed"), ("D", "missing")}
    assert checks(result)["regressions"] == "failed"
    assert checks(result)["coverage"] == checks(result)["min_pass_rate"] == "inconclusive"
    assert "PRIVATE" not in json.dumps(result)


def test_preexisting_failures_require_explicit_floor_and_spend_counts_every_attempt(place):
    rows = [answer("A"), answer("B", "wrong")]
    card = compare(place, rows, rows)
    assert evaluate(card)["status"] == "failed"
    result = evaluate(card, min_pass_rate=50, max_p95_ms=50, max_cost_per_pass=.5, max_tokens_per_pass=20)
    assert result["status"] == "passed"
    assert result["after"]["passRate"] == 50
    assert result["after"]["tokensPerPass"] == 20 and result["after"]["costPerPass"] == .5
    assert issues(result) == {("B", "failed")}
    missed = evaluate(card, min_pass_rate=50.1, max_p95_ms=49.9, max_cost_per_pass=.49, max_tokens_per_pass=19)
    assert missed["status"] == "failed"
    assert {name for name, status in checks(missed).items() if status == "failed"} == {
        "min_pass_rate", "max_p95_ms", "max_cost_per_pass", "max_tokens_per_pass"}


@pytest.mark.parametrize("side", ["before", "after"])
def test_only_requested_metrics_require_complete_measurements(place, side):
    rows = [answer("A"), answer("B")]
    partial = [answer("A"), answer("B", durationMs=None, inputTokens=None, costUsd=None)]
    card = compare(place, partial if side == "before" else rows, partial if side == "after" else rows)
    assert evaluate(card)["status"] == "passed"
    for cap in ("max_p95_ms", "max_tokens_per_pass", "max_cost_per_pass"):
        result = evaluate(card, **{cap: 300})
        assert checks(result)[cap] == result["status"] == "inconclusive"
        assert all(result[side][key] is None for key in ("p95Ms", "tokensPerPass", "costPerPass"))
    if side == "before":
        assert evaluate(card, max_p95_ms=49)["status"] == "failed"


def test_cost_per_pass_stays_unknown_when_no_case_passes(place):
    card = compare(place, [answer(response="wrong")], [answer(response="wrong")])
    result = evaluate(card, min_pass_rate=0, max_cost_per_pass=1)
    assert result["after"]["passRate"] == 0 and result["after"]["costPerPass"] is None
    assert checks(result)["max_cost_per_pass"] == result["status"] == "inconclusive"


def test_zero_cost_is_valid_and_decimal_boundary_is_inclusive(place):
    rows = [answer("A", costUsd=.1), answer("B", costUsd=.2)]
    card = compare(place, rows, rows)
    assert evaluate(card, max_cost_per_pass=.15)["status"] == "passed"
    free = [answer(costUsd=0, durationMs=0, inputTokens=0, outputTokens=0)]
    card = compare(place / "free", free, free)
    assert evaluate(card, max_p95_ms=0, max_cost_per_pass=0, max_tokens_per_pass=0)["status"] == "passed"


def test_limits_cannot_be_bypassed_by_known_failures(place):
    before = [answer("A"), answer("B", "wrong")]
    after = [answer("A"), answer("B", "wrong", costUsd=.35, durationMs=60)]
    result = evaluate(compare(place, before, after, deadline_ms=50, budget_usd=.25), min_pass_rate=50)
    assert result["status"] == "failed"
    assert issues(result) == {("B", "deadline"), ("B", "budget"), ("B", "failed")}


def test_simulated_and_incomplete_results_cannot_pass_even_with_zero_minimum(place):
    for name, before, after, reason in (
        ("sample", answer(simulated=True), answer(simulated=True), "simulated"),
        ("origin", answer(), answer(simulated=True), "changed"),
        ("input", answer(), answer(prompt="PRIVATE_other"), "changed"),
        ("reference", answer(), answer(expected="PRIVATE_other"), "changed"),
        ("unverified", answer(), answer(response=""), "unverified"),
        ("check", answer(verdict="pass"), answer(verdict="pass"), "check_unknown"),
    ):
        result = evaluate(compare(place / name, [before], [after]), min_pass_rate=0)
        assert result["status"] == "inconclusive"
        assert ("task", reason) in issues(result)
    empty = api.agent_scorecard(place / "empty", "a", "b", for_regression=True)
    assert evaluate(empty, min_pass_rate=0)["status"] == "inconclusive"


@pytest.mark.parametrize("missing", [False, True])
def test_required_external_checks_must_be_complete_and_comparable(place, missing):
    check = dict(id="PRIVATE_id", fingerprint="PRIVATE_rule")
    exact = answer(verdict="pass", check=check)
    other = answer() if missing else answer(verdict="pass", check=dict(check, fingerprint="easier"))
    card = compare(place, [exact], [other], require_checks=True)
    result = evaluate(card, min_pass_rate=80)
    assert result["status"] == "inconclusive"
    assert checks(result)["require_checks"] == "inconclusive"
    assert ("task", "missing_check" if missing else "check_changed") in issues(result)
    assert "PRIVATE" not in json.dumps(result)
    no_rule = compare(place / "exact", [answer()], [answer()])
    assert evaluate(no_rule)["status"] == "passed"
    assert evaluate(no_rule, require_checks=True)["status"] == "inconclusive"


def test_replaying_check_state_never_establishes_success(place):
    check = dict(id="PRIVATE_rule", fingerprint="PRIVATE_state_check", kind="state")
    recorded = answer(verdict="pass", check=check, state=dict(source="replay", fingerprint="PRIVATE_observation"))
    result = evaluate(compare(place, [recorded], [recorded]), min_pass_rate=0)
    assert result["status"] == "inconclusive" and issues(result) == {("task", "replay")}
    assert "PRIVATE" not in json.dumps(result)


def test_existing_cards_use_the_original_verify_rules_and_omit_automation_metadata(place):
    rows = [answer("A"), answer("B", "wrong")]
    card = compare(place, rows, rows)
    existing = api.agent_scorecard(place, "PRIVATE_baseline", "PRIVATE_candidate")
    assert existing["stamp"] == card["stamp"]
    assert "regressionStatus" not in existing["evidence"]
    assert evaluate(existing)["status"] == evaluate(existing, min_pass_rate=50)["status"] == "failed"
    assert evaluate(card, min_pass_rate=50)["status"] == "passed"
    with pytest.raises(Problem):
        api.agent_scorecard(place, "PRIVATE_baseline", "PRIVATE_candidate", for_regression="yes")


def test_runtime_errors_block_even_after_successful_answer(place):
    api.import_agent_run(place, "a", [answer()])
    t = api.import_trace(place, json.dumps(dict(type="result", subtype="success", is_error=True, result="PRIVATE_log")), "task", "b")
    api.label_trace(place, t["id"], t["revision"], "PRIVATE_input task", "PRIVATE_yes", "PRIVATE_yes", "regression")
    result = evaluate(api.agent_scorecard(place, "a", "b", for_regression=True), min_pass_rate=100)
    assert result["status"] == "failed" and issues(result) == {("task", "runtime_error")}


@pytest.mark.parametrize("existing", [False, True])
def test_repeated_workflow_includes_an_unselected_failure_and_checks_all_attempts(place, existing):
    key = api.import_agent_run(place, "a", [answer(response="wrong") if existing else answer()])["focus"]
    with traces.store(place, writing=True) as db:
        cases = traces.regression(db, "a")
        source = cases["task"]
        for i in (1, 2):
            meta = dict(workflowId="PRIVATE_job", workflowAttempt=i, workflowAttempts=2, workflowCases=1,
                        workflowBaseline=traces.suite_stamp(cases), trialSource=key, trialRevision=source["revision"])
            response = answer(durationMs=i * 100, response="wrong" if i == 2 else source["expected"], toolCalls=1, toolErrors=0)
            sibling = workflows._save(db, source, response, f"b{i}", meta)
    card = api.agent_scorecard(place, "a", "b1", for_regression=True)
    result = evaluate(card, min_pass_rate=50)
    assert result["status"] == ("passed" if existing else "failed")
    assert result["after"]["count"] == result["after"]["attempts"] == 2
    assert result["after"]["tokensPerPass"] == 20 and result["after"]["p95Ms"] == 200
    assert result["after"]["passRate"] == 50
    assert evaluate(card, min_pass_rate=51)["status"] == evaluate(card, min_pass_rate=50, max_p95_ms=199)["status"] == "failed"
    assert evaluate(card)["status"] == "failed"
    if not existing:
        assert result["regressed"] == 1 and issues(result) == {("task", "regressed")}
    assert "PRIVATE" not in json.dumps(result)
    report = api.decision_report(place, "a", "b1")
    assert "regressedNames" not in report["efficiency"]
    api.remove_trace(place, sibling["id"], sibling["revision"])
    stale = api.agent_scorecard(place, "a", "b1", for_regression=True)
    assert evaluate(stale, min_pass_rate=0)["status"] == "inconclusive"


@pytest.mark.parametrize("key", ["min_pass_rate", "max_p95_ms", "max_cost_per_pass", "max_tokens_per_pass"])
def test_limit_validation(place, key):
    card = compare(place, [answer()], [answer()])
    for bad in (True, False, -1, "1", float("nan"), float("inf"), 2**53):
        with pytest.raises(Problem):
            evaluate(card, **{key: bad})
    with pytest.raises(Problem):
        evaluate(card, min_pass_rate=100.01)
    with pytest.raises(Problem):
        evaluate(card, require_checks=1)
