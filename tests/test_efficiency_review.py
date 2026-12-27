"""Whole-workflow efficiency while navigating individual attempt details."""

import json

import pytest

from bluefold import api, traces, workflows
from bluefold.engine import Problem

from .test_decision_report import BASE, GOLD, add, plan


def workflow(project, attempts, metric="tokens", threshold=20, baseline_cost=1):
    """Store one complete workflow as the runner would, with explicit per-case measurements."""
    for index in range(len(attempts[0])):
        source = add(project, BASE, name=f"PRIVATE_{index}", duration_ms=100,
                     usage={"input_tokens": 90, "output_tokens": 10}, total_cost_usd=baseline_cost)
    active = plan(project, source, metric, threshold)
    candidates = []
    with traces.store(project, writing=True) as db:
        cases = traces.regression(db, BASE)
        for i, batch in enumerate(attempts, 1):
            meta = dict(workflowId="PRIVATE_JOB", workflowAttempt=i, workflowAttempts=len(attempts),
                        workflowCases=len(cases), workflowBaseline=traces.suite_stamp(cases),
                        trialSource=active["id"], trialRevision=active["revision"])
            for old, changes in zip(cases.values(), batch, strict=True):
                answer = dict(response=GOLD, inputTokens=70, outputTokens=10, durationMs=80,
                              costUsd=0.8, toolCalls=1, toolErrors=0)
                candidate = workflows._save(db, old, answer | changes, f"PRIVATE_V{i}", meta)
                if old["id"] == active["id"]:
                    candidates.append(candidate)
    return active, candidates


def score(project, active, candidate, **limits):
    return api.agent_scorecard(project, BASE, candidate["version"], plan_id=active["id"], **limits)


def test_first_attempt_savings_cannot_hide_higher_overall_token_cost(tmp_path):
    active, candidates = workflow(tmp_path, [[dict(inputTokens=n - 10)] for n in (60, 140, 160)])
    for candidate, expected in zip(candidates, (60, 140, 160), strict=True):
        card = score(tmp_path, active, candidate)
        assert card["after"]["tokensPerPass"] == expected
        assert card["goal"]["value"] == -20
        assert card["goal"]["status"] == "missed"
        assert card["evidence"]["status"] == "blocked"
        group = card["efficiency"]
        assert (group["beforeAttempts"], group["afterAttempts"]) == (1, 3)
        assert group["before"]["tokensPerPass"] == 100
        assert group["after"]["tokensPerPass"] == 120
        report = api.decision_report(tmp_path, BASE, candidate["version"], active["id"], stamp=card["stamp"])
        assert report["status"] == "blocked"
        assert report["efficiency"] == group and report["goal"] == card["goal"]
        assert "| Tokens per passed task | 100 | 120 |" in report["markdown"]
        assert "20% increase" in report["markdown"]
        assert "PRIVATE" not in json.dumps(report)

    candidate = candidates[0]
    card = score(tmp_path, active, candidate)
    record = api.record_iteration(tmp_path, active["id"], active["revision"], candidate["id"],
                                  candidate["revision"], "revise", "Check every attempt.", stamp=card["stamp"])
    assert record["suite"]["goal"] == card["goal"]
    assert record["suite"]["efficiency"]["after"]["tokensPerPass"] == 120
    assert record["suite"]["evidence"]["status"] == "blocked"
    assert "PRIVATE" not in json.dumps(record["suite"])
    assert api.iterations(tmp_path) == [record]


def test_all_rounds_meet_decimal_cost_target_even_if_one_is_costlier(tmp_path):
    active, candidates = workflow(tmp_path, [[dict(costUsd=c)] for c in (0.12, 0.06, 0.09)],
                                  metric="cost", threshold=10, baseline_cost=0.10)
    for candidate in candidates:
        card = score(tmp_path, active, candidate)
        assert card["goal"]["value"] == pytest.approx(10)
        assert card["goal"]["status"] == "met"
        assert card["evidence"]["status"] == "review"
        assert card["efficiency"]["after"]["costPerPass"] == pytest.approx(.09)
        # A per-execution limit is independent of the overall reduction goal.
        limited = score(tmp_path, active, candidate, budget_usd=.11)
        assert limited["goal"]["status"] == "met"
        assert limited["evidence"]["status"] == "blocked"


def test_p95_is_computed_over_executions_instead_of_round_percentiles(tmp_path):
    # Of 20 observations the nearest rank is 19. Exactly one is slow.
    first = [dict(durationMs=1000)] + [{}] * 9
    active, candidates = workflow(tmp_path, [first, [{}] * 10], metric="latency")
    for candidate in candidates:
        card = score(tmp_path, active, candidate)
        assert card["efficiency"]["after"]["p95Ms"] == 80
        assert card["goal"]["status"] == "met" and card["goal"]["value"] == 20
        assert card["evidence"]["status"] == "review"
        assert score(tmp_path, active, candidate, deadline_ms=100)["evidence"]["status"] == "blocked"


@pytest.mark.parametrize("metric,missing", [
    ("tokens", {"inputTokens": None}), ("tokens", {"outputTokens": None}),
    ("cost", {"costUsd": None}), ("latency", {"durationMs": None}),
])
def test_partial_measurements_do_not_satisfy_a_reduction(tmp_path, metric, missing):
    active, candidates = workflow(tmp_path, [[{}], [missing]], metric=metric)
    measured = {"tokens": "tokensPerPass", "cost": "costPerPass", "latency": "p95Ms"}[metric]
    for candidate in candidates:
        card = score(tmp_path, active, candidate)
        assert card["efficiency"]["after"][measured] is None
        assert card["goal"]["status"] == "incomplete" and card["goal"]["value"] is None
        assert card["evidence"]["status"] == "incomplete"


def test_missing_sibling_cost_matters_even_without_a_numeric_target(tmp_path):
    active, candidates = workflow(tmp_path, [[{}], [dict(costUsd=None)]], metric="cost", threshold=None)
    for candidate in candidates:
        card = score(tmp_path, active, candidate)
        assert "goal" not in card
        assert card["evidence"]["status"] == "incomplete"


def test_unknown_external_check_cannot_be_skipped_by_selecting_a_pass(tmp_path):
    active, candidates = workflow(tmp_path, [[dict(verdict="pass")], [dict(verdict="unknown")]])
    for candidate in candidates:
        card = score(tmp_path, active, candidate)
        assert card["goal"]["status"] == "incomplete" and card["goal"]["value"] is None
        assert card["evidence"]["status"] == "incomplete"


def test_failed_executions_add_cost_and_cannot_be_picked_away(tmp_path):
    # Three executions pass out of four, with total cost 1.20. Only one
    # of the two tasks passes in both rounds. Averaging the two rounds'
    # cost per pass would yield (0.20 + 0.80) / 2 = 0.50.
    active, candidates = workflow(tmp_path, [
        [dict(costUsd=.20), dict(costUsd=.20)],
        [dict(costUsd=.40, response="wrong"), dict(costUsd=.40)],
    ], metric="cost")
    for candidate in candidates:
        card = score(tmp_path, active, candidate)
        assert card["efficiency"]["after"]["costPerPass"] == pytest.approx(.40)
        assert card["goal"]["status"] == "missed"
        assert card["evidence"]["status"] == "blocked"


def test_free_baseline_cannot_establish_percentage_savings(tmp_path):
    active, candidates = workflow(tmp_path, [[dict(costUsd=0)], [dict(costUsd=0)]],
                                  metric="cost", baseline_cost=0, threshold=0)
    for candidate in candidates:
        card = score(tmp_path, active, candidate)
        assert card["goal"]["value"] is None and card["goal"]["status"] == "incomplete"
        assert card["evidence"]["status"] == "incomplete"


def test_zero_passes_cannot_produce_a_per_pass_saving(tmp_path):
    active, candidates = workflow(tmp_path, [[dict(response="wrong")], [dict(response="wrong")]])
    for candidate in candidates:
        card = score(tmp_path, active, candidate)
        assert card["efficiency"]["after"]["tokensPerPass"] is None
        assert card["goal"]["value"] is None
        assert card["evidence"]["status"] == "blocked"


def test_incomplete_job_rejects_old_decision_stamp_and_single_attempt_fallback(tmp_path):
    active, (first, second) = workflow(tmp_path, [[{}], [{}]])
    card = score(tmp_path, active, first)
    api.remove_trace(tmp_path, second["id"], second["revision"])
    with pytest.raises(Problem, match="comparison changed"):
        api.decision_report(tmp_path, BASE, first["version"], active["id"], stamp=card["stamp"])
    fresh = score(tmp_path, active, first)
    assert fresh["evidence"]["status"] == "incomplete"
    assert fresh["goal"]["status"] == "incomplete"


def test_single_execution_uses_its_own_measurements(tmp_path):
    active, (candidate,) = workflow(tmp_path, [[{}]])
    card = score(tmp_path, active, candidate)
    assert card["goal"]["value"] == 20 and card["goal"]["status"] == "met"
    assert card["evidence"]["status"] == "review"
    assert "repeats" not in card["evidence"]


def test_reusing_a_repeated_workflow_as_baseline_cannot_cherry_pick_an_attempt(tmp_path):
    _, (first, second) = workflow(tmp_path, [[dict(inputTokens=50)], [dict(inputTokens=130)]])
    active = plan(tmp_path, first, "tokens", 20)
    baseline = active["version"]
    stamp = api.regression_suite(tmp_path, baseline)["stamp"]
    api.score_traces(tmp_path, baseline, "next", stamp, [
        dict(id=active["name"], response=GOLD, inputTokens=70, outputTokens=10),
    ])
    card = api.agent_scorecard(tmp_path, baseline, "next", plan_id=active["id"])
    assert card["before"]["tokensPerPass"] == 60
    assert card["goal"]["value"] == 20 and card["goal"]["status"] == "met"
    group = card["efficiency"]
    assert (group["beforeAttempts"], group["afterAttempts"]) == (2, 1)
    assert group["before"]["tokensPerPass"] == 100
    api.remove_trace(tmp_path, second["id"], second["revision"])
    with pytest.raises(Problem, match="comparison changed"):
        api.decision_report(tmp_path, baseline, "next", active["id"], stamp=card["stamp"])
    stale = api.agent_scorecard(tmp_path, baseline, "next", plan_id=active["id"])
    assert stale["evidence"]["status"] == "incomplete"
    assert stale["goal"]["status"] == "incomplete"


def test_repeated_baseline_and_candidate_have_independent_denominators(tmp_path):
    _, (first, second) = workflow(tmp_path, [[dict(inputTokens=50)], [dict(inputTokens=130)]])
    active = plan(tmp_path, first, "tokens", 20)
    base = active["version"]
    with traces.store(tmp_path, writing=True) as db:
        cases = traces.regression(db, base)
        for i, total in enumerate((125, 65, 50), 1):
            meta = dict(workflowId="PRIVATE_NEXT", workflowAttempt=i, workflowAttempts=3,
                        workflowCases=1, workflowBaseline=traces.suite_stamp(cases),
                        trialSource=active["id"], trialRevision=active["revision"])
            answer = dict(response=GOLD, inputTokens=total - 10, outputTokens=10, durationMs=50,
                          toolCalls=0, toolErrors=0)
            workflows._save(db, active, answer, f"c{i}", meta)
    for name in ("c1", "c2", "c3"):
        card = api.agent_scorecard(tmp_path, base, name, plan_id=active["id"])
        group = card["efficiency"]
        assert (group["beforeAttempts"], group["afterAttempts"]) == (2, 3)
        assert (group["before"]["tokensPerPass"], group["after"]["tokensPerPass"]) == (100, 80)
        assert card["goal"]["value"] == 20 and card["goal"]["status"] == "met"
        assert card["evidence"]["status"] == "review"
        summary = api.decision_report(tmp_path, base, name, active["id"], stamp=card["stamp"])
        assert summary["efficiency"] == group and summary["goal"] == card["goal"]
        assert "PRIVATE" not in json.dumps(summary)

    candidate = card["rows"][0]["after"]
    api.remove_trace(tmp_path, second["id"], second["revision"])
    with pytest.raises(Problem, match="suite or scoring rules changed"):
        api.record_iteration(tmp_path, active["id"], active["revision"], candidate["id"], candidate["revision"],
                             "keep", "Meets the goal.", stamp=card["stamp"])
    current = api.decision_report(tmp_path, base, "c3", active["id"])
    assert current["status"] == "incomplete" and "efficiency" not in current
    assert "Tokens per passed task" not in current["markdown"]


def test_repeated_approval_expires_on_an_unselected_baseline_change(tmp_path):
    _, (first, second) = workflow(tmp_path, [[dict(response="wrong")], [{}]])
    active = plan(tmp_path, first, "tokens", 20)
    base = active["version"]
    api.score_traces(tmp_path, base, "new", api.regression_suite(tmp_path, base)["stamp"], [
        dict(id=active["name"], response=GOLD, inputTokens=70, outputTokens=10),
    ])
    card = api.agent_scorecard(tmp_path, base, "new", plan_id=active["id"])
    candidate = card["rows"][0]["after"]
    assert card["efficiency"]["before"]["tokensPerPass"] == 160
    assert card["evidence"]["status"] == "review"
    api.record_iteration(tmp_path, active["id"], active["revision"], candidate["id"], candidate["revision"],
                         "keep", "The candidate passed.", stamp=card["stamp"])

    def reviewed():
        return next(t for t in api.traces(tmp_path, include_decisions=True) if t["id"] == active["id"]).get("reviewedWith")

    assert reviewed() == candidate["id"]
    api.remove_trace(tmp_path, second["id"], second["revision"])
    assert reviewed() is None
