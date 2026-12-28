"""Exercise whole-suite decisions through the same local API as Verify and Repeat."""

import json

import pytest

from bluefold import api, traces
from bluefold.engine import Problem

from .test_traces import STREAM, label, ref


def trace(place, version, name="Refund"):
    return next(t for t in api.traces(place) if t["name"] == name and t["version"] == version)


def plan(place, source, threshold, metric="correctness"):
    return api.plan_trace_change(place, **ref(source), kind="tools", note="Check the receipt",
                                 threshold=threshold, metric=metric)


def save(place, source, candidate, **options):
    return api.record_iteration(place, **ref(source), candidate_id=candidate["id"],
                                candidate_revision=candidate["revision"], decision="revise",
                                note="Check the other cases.", **options)


def measured(place, *, first=None, other=None, baseline=None):
    for name in ("Refund", "PRIVATE_CASE"):
        label(place, api.import_trace(place, STREAM, name, "reference"),
              prompt="PRIVATE_INPUT " + name, expected="PRIVATE_EXPECTED", actual="PRIVATE_EXPECTED")
    stamp = api.regression_suite(place, "reference")["stamp"]

    def answer(name, duration, tokens, cost, changes):
        row = dict(id=name, response="PRIVATE_EXPECTED", verdict="pass", durationMs=duration,
                   inputTokens=tokens - 1, outputTokens=1, costUsd=cost) | (changes or {})
        if row["verdict"] is not None:
            row["check"] = dict(id="task@1", fingerprint="same-rule")
        return row

    api.score_traces(place, "reference", "A", stamp, [
        answer("Refund", 10, 10, 1, dict(response="PRIVATE_WRONG") | (baseline or {})),
        answer("PRIVATE_CASE", 200, 10, 3, baseline),
    ])
    answers = [answer("Refund", 50, 15, 2, first)]
    if other is not False:
        answers.append(answer("PRIVATE_CASE", 100, 15, 2, other))
    api.score_traces(place, "reference", "B", stamp, answers)
    return trace(place, "A"), trace(place, "B")


def test_threshold_is_private_optional_and_validated_before_edit(place):
    source, candidate = measured(place)
    active = plan(place, source, 87.5)
    assert active["changeThreshold"] == 87.5
    for invalid in (True, False, "87.5", -0.1, 100.1, float("nan"), float("inf"), []):
        with pytest.raises(Problem):
            plan(place, active, invalid)
    with pytest.raises(Problem):
        plan(place, active, 90, "reliability")
    assert api.trace(place, active["id"]) == active
    generic = api.agent_scorecard(place, "A", "B")
    assert generic["stamp"] and "goal" not in generic
    assert "changeThreshold" not in json.dumps([generic, api.traces(place), api.compare_traces(place, "A", "B")])
    with pytest.raises(Problem):
        save(place, active, candidate, stamp=generic["stamp"])
    cleared = api.plan_trace_change(place, **ref(active), kind="", note="")
    assert "changeThreshold" not in cleared
    without = plan(place, plan(place, cleared, 0), None)
    assert without.get("changeThreshold") is None
    assert "suite" not in save(place, without, candidate)


@pytest.mark.parametrize("metric,percentage", [
    ("correctness", 100), ("latency", 50), ("tokens", 25), ("cost", 50),
])
def test_goal_uses_suite_pass_rate_p95_or_resources_per_pass(place, metric, percentage):
    # The focused case alone gets slower and more expensive. The other case drives P95.
    # Both attempts consume resources, but A passes one case and B passes two.
    source, candidate = measured(place)
    active = plan(place, source, percentage, metric)
    limits = dict(deadline_ms=20, budget_usd=1, require_checks=True)
    report = api.agent_scorecard(place, "A", "B", plan_id=active["id"], **limits)
    goal = report["goal"]
    assert (goal["metric"], goal["threshold"], goal["value"], goal["status"]) == (metric, percentage, percentage, "met")
    assert report["after"]["withinBudget"] == 0
    entry = save(place, active, candidate, stamp=report["stamp"], **limits)
    suite = entry["suite"]
    assert suite["goal"] == goal and suite["limits"] == limits
    assert suite["regressions"] == []
    for key in ("cases", "fixed", "regressed", "excluded", "unknown"):
        assert suite[key] == report[key]
    for side in ("before", "after"):
        for key in ("pass", "withinBudget", "tokensPerPass", "costPerPass", "p95Ms"):
            assert suite[side][key] == report[side][key]
    assert "PRIVATE_" not in json.dumps(entry) and "rows" not in suite
    assert "changeThreshold" not in api.trace(place, active["id"])
    assert api.iterations(place) == [entry]


@pytest.mark.parametrize("metric,options", [
    ("correctness", {"other": False}),
    ("correctness", {"other": {"verdict": "unknown"}}),
    ("latency", {"other": {"durationMs": None}}),
    ("tokens", {"other": {"outputTokens": None}}),
    ("cost", {"other": {"costUsd": None}}),
    ("cost", {"baseline": {"costUsd": 0}}),
])
def test_incomplete_evidence_cannot_meet_even_a_zero_threshold(place, metric, options):
    source, _ = measured(place, **options)
    active = plan(place, source, 0, metric)
    goal = api.agent_scorecard(place, "A", "B", plan_id=active["id"])["goal"]
    assert goal["status"] == "incomplete" and goal["reason"]


def test_reduction_below_target_is_a_miss_even_without_regressions(place):
    source, _ = measured(place)
    active = plan(place, source, 25.01, "tokens")
    goal = api.agent_scorecard(place, "A", "B", plan_id=active["id"])["goal"]
    assert goal["status"] == "missed" and goal["value"] == 25


def test_prompt_trial_cannot_meet_a_revised_plan_or_hide_an_edited_case(place):
    source, _ = measured(place, baseline={"verdict": None})
    active = api.plan_trace_change(place, **ref(source), kind="prompt", note="Read receipt", threshold=95)
    answers = [dict(id=name, response="PRIVATE_EXPECTED") for name in ("Refund", "PRIVATE_CASE")]
    traces.score(place, "A", "trial", api.regression_suite(place, "A")["stamp"], answers,
                 simulation=True, trial_source=(active["id"], active["revision"]))

    def goal():
        return api.agent_scorecard(place, "A", "trial", plan_id=active["id"])["goal"]

    assert goal()["status"] == "met"
    other = trace(place, "trial", "PRIVATE_CASE")
    for actual in ("changed", "PRIVATE_EXPECTED"):
        other = label(place, other, prompt="PRIVATE_INPUT PRIVATE_CASE", expected="PRIVATE_EXPECTED", actual=actual)
    assert goal()["status"] == "incomplete" and goal()["reason"] == "edited"
    updated = api.plan_trace_change(place, **ref(active), kind="prompt", note="Read the new receipt", threshold=95)
    assert goal()["reason"] == "stale"
    with pytest.raises(Problem, match="different plan"):
        save(place, updated, trace(place, "trial"), stamp=api.agent_scorecard(place, "A", "trial", plan_id=active["id"])["stamp"])


def test_cost_reduction_handles_decimal_boundary(place):
    source, _ = measured(place, first={"costUsd": .09}, other={"costUsd": .09}, baseline={"costUsd": .05})
    active = plan(place, source, 10, "cost")
    goal = api.agent_scorecard(place, "A", "B", plan_id=active["id"])["goal"]
    assert goal["status"] == "met" and goal["value"] == pytest.approx(10)


def test_regression_overrides_pass_rate_and_saves_only_a_reference(place):
    source, candidate = measured(place, other={"verdict": "fail"})
    active = plan(place, source, 50)
    report = api.agent_scorecard(place, "A", "B", plan_id=active["id"])
    assert report["fixed"] == report["regressed"] == 1
    assert report["goal"]["status"] == "missed" and report["goal"]["reason"]
    entry = save(place, active, candidate, stamp=report["stamp"])
    other = trace(place, "B", "PRIVATE_CASE")
    assert entry["suite"]["regressions"] == [ref(other)]
    assert "PRIVATE_" not in json.dumps(entry)
    api.remove_trace(place, **ref(other))
    assert api.iterations(place) == [entry]


def test_sample_deadline_does_not_hide_a_new_failure_in_a_partial_suite(place):
    api.example_traces(place)
    active = plan(place, trace(place, "1.7", "RF-018"), 80)
    candidate = trace(place, "1.8", "RF-018")
    api.remove_trace(place, **ref(trace(place, "1.8", "RF-011")))
    report = api.agent_scorecard(place, "1.7", "1.8", plan_id=active["id"], deadline_ms=2000)
    entry = save(place, active, candidate, stamp=report["stamp"], deadline_ms=2000)
    suite = entry["suite"]
    assert (suite["cases"], suite["excluded"], suite["fixed"], suite["regressed"]) == (7, 1, 2, 1)
    assert suite["goal"]["status"] == "missed"
    assert suite["before"]["withinBudget"] == suite["after"]["withinBudget"] == 3
    assert suite["regressions"] == [ref(trace(place, "1.8", "RF-012"))]


@pytest.mark.parametrize("version", ["A", "B"])
def test_unrelated_revision_invalidates_comparison_without_closing_plan(place, version):
    source, candidate = measured(place)
    active = plan(place, source, 90)
    report = api.agent_scorecard(place, "A", "B", plan_id=active["id"])
    # Even unchanged aggregate scores cannot authenticate the previously reviewed evidence.
    other = trace(place, version, "PRIVATE_CASE")
    label(place, other, prompt="PRIVATE_INPUT PRIVATE_CASE", expected="PRIVATE_EXPECTED", actual="PRIVATE_EXPECTED")
    for options in ({}, {"stamp": report["stamp"]}):
        with pytest.raises(Problem):
            save(place, active, candidate, **options)
    assert api.iterations(place) == [] and api.trace(place, active["id"]) == active
    fresh = api.agent_scorecard(place, "A", "B", plan_id=active["id"])
    assert fresh["stamp"] != report["stamp"]
    assert save(place, active, candidate, stamp=fresh["stamp"])["suite"]["goal"] == report["goal"]


def test_rules_are_bound_to_review_and_strict_unknown_cannot_be_saved(place):
    source, candidate = measured(place, baseline={"verdict": None}, first={"verdict": None})
    active = plan(place, source, None)
    regular = api.agent_scorecard(place, "A", "B")
    strict = api.agent_scorecard(place, "A", "B", require_checks=True)
    assert strict["after"]["unverified"] == 1
    for rule in (dict(deadline_ms=0), dict(budget_usd=0), dict(require_checks=True)):
        with pytest.raises(Problem):
            save(place, active, candidate, **rule)
        with pytest.raises(Problem):
            save(place, active, candidate, stamp=regular["stamp"], **rule)
    with pytest.raises(Problem):
        save(place, active, candidate, stamp=strict["stamp"], require_checks=True)
    assert api.iterations(place) == []
    assert "goal" not in save(place, active, candidate, stamp=regular["stamp"])["suite"]


@pytest.mark.parametrize("verdict", ["pass", "unknown", "fail"])
def test_dropping_a_baseline_check_cannot_earn_a_fix_or_a_decision(place, verdict):
    source, candidate = measured(place, baseline={"response": "PRIVATE_EXPECTED", "verdict": verdict}, first={"verdict": None})
    active = plan(place, source, None)
    card = api.agent_scorecard(place, "A", "B", plan_id=active["id"])
    assert card["checkGaps"] == card["after"]["unverified"] == 1
    assert next(row["change"] for row in card["rows"] if row["name"] == source["name"]) == "unknown"
    assert card["evidence"]["status"] == "incomplete"
    exported = api.decision_report(place, "A", "B", plan_id=active["id"], stamp=card["stamp"])
    assert "missing external checks" in exported["markdown"]
    assert exported["reasons"] == card["evidence"]["reasons"]
    for options in ({}, {"stamp": card["stamp"]}):
        with pytest.raises(Problem, match="Verify both"):
            save(place, active, candidate, **options)
    assert not api.iterations(place)
    active = plan(place, active, 100)
    assert api.agent_scorecard(place, "A", "B", plan_id=active["id"])["goal"]["status"] == "incomplete"


def test_dropped_check_does_not_hide_a_wrong_answer(place):
    source, _ = measured(place, other={"response": "wrong", "verdict": None})
    card = api.agent_scorecard(place, "A", "B", plan_id=plan(place, source, 50)["id"])
    assert card["unknown"] == card["checkGaps"] == 1
    assert card["regressed"] == 0 and card["after"]["fail"] == 1
    assert card["goal"]["status"] == "incomplete"
    assert card["evidence"]["status"] == "blocked"
