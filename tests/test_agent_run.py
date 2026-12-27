"""A developer can start with local results, isolate a failure and retest the same cases."""

import json

import pytest

from bluefold import api
from bluefold.engine import Problem

BAD = dict(id="T1", prompt="Status if no receipt?", expected="unknown", response="sent", durationMs=300)
OK = dict(id="T2", prompt="Receipt confirms delivery.", expected="sent", response="sent", durationMs=100)


def test_results_to_contrast_and_retest(place):
    one = api.import_agent_run(place, "v1", [dict(BAD, metadata="PRIVATE_DATA", example=True), OK, dict(BAD, id="T3", prompt="Status if unavailable?")])
    assert one["counts"] == {"pass": 1, "fail": 2, "unknown": 0}
    case = api.trace(place, one["focus"])
    assert case["name"] == "T1" and case["answerOnly"] and not case["example"]
    assert "PRIVATE_DATA" not in json.dumps(case)
    assert "Status if" not in json.dumps(api.traces(place))
    ref = dict(id=case["id"], revision=case["revision"])
    contrast = api.case_contrast(place, **ref)
    assert contrast["affected"] == 2 and contrast["control"]["name"] == "T2"
    plan = api.plan_trace_change(place, **ref, kind="prompt", note="Require a receipt.", threshold=100)
    with pytest.raises(Problem, match="changed"):
        api.case_contrast(place, **ref)
    suite = api.regression_suite(place, "v1")
    assert all(sorted(q) == ["id", "prompt"] for q in suite["inputs"])
    api.score_traces(place, "v1", "v2", suite["stamp"], [dict(id=r["id"], response="unknown") for r in suite["inputs"]])
    score = api.agent_scorecard(place, "v1", "v2", plan_id=plan["id"])
    assert (score["fixed"], score["regressed"], score["goal"]["status"]) == (2, 1, "missed")
    assert api.decision_report(place, "v1", "v2", plan_id=plan["id"])["status"] == "blocked"


@pytest.mark.parametrize("row", [None, {}, dict(OK, id="T1"), dict(OK, id=" T2"), dict(OK, prompt=""),
                                 dict(OK, trial="2"), dict(OK, expected=None), dict(OK, response=None),
                                 dict(OK, verdict="maybe"), dict(OK, costUsd=-1)])
def test_invalid_batch_is_atomic(place, row):
    with pytest.raises(Problem, match="Result 2"):
        api.import_agent_run(place, "baseline", [BAD, row])
    assert not api.traces(place)


def test_unverified_and_external_failures_are_distinct(place):
    result = api.import_agent_run(place, "base", [dict(BAD, response=""), dict(OK, verdict="fail")])
    assert result["counts"] == {"pass": 0, "fail": 1, "unknown": 1}
    assert api.case_contrast(place, result["focus"], 1) is None
    with pytest.raises(Problem, match="already exists"):
        api.import_agent_run(place, "base", [BAD])


def test_keeps_training_separate(place):
    result = api.import_agent_run(place, "base", [BAD])
    row = api.label_trace(place, result["focus"], 1, BAD["prompt"], BAD["expected"], BAD["response"], "train")
    for task in (BAD, dict(OK, prompt=BAD["prompt"]), dict(OK, id=BAD["id"])):
        with pytest.raises(Problem, match="training"):
            api.import_agent_run(place, "another", [task])
    api.trace_training_data(place, "sft", [dict(id=row["id"], revision=row["revision"])])
    api.remove_trace(place, row["id"], row["revision"])
    with pytest.raises(Problem, match="training"):
        api.import_agent_run(place, "another", [BAD])


def test_only_current_decisions_retire_a_failure(place):
    one = api.import_agent_run(place, "v1", [BAD])
    plan = api.plan_trace_change(place, one["focus"], 1, "prompt", "Require evidence.")
    two = api.import_agent_run(place, "v2", [dict(BAD, response="unknown")])
    score = api.agent_scorecard(place, "v1", "v2", plan_id=plan["id"])
    api.record_iteration(place, plan["id"], plan["revision"], two["focus"], 1, "keep",
                         "PRIVATE_REASON", stamp=score["stamp"])
    assert "reviewedWith" not in api.traces(place)[-1]
    reviewed = api.traces(place, include_decisions=True)
    assert reviewed[-1]["reviewedWith"] == two["focus"]
    assert "PRIVATE_REASON" not in json.dumps(reviewed)
    api.label_trace(place, two["focus"], 1, BAD["prompt"], BAD["expected"], "sent", "regression")
    assert "reviewedWith" not in api.traces(place, include_decisions=True)[-1]


@pytest.mark.parametrize("baseline_check", [True, False])
def test_trial_cannot_skip_a_check_seen_on_the_baseline_or_a_sibling(place, baseline_check):
    case = dict(OK, verdict="pass") if baseline_check else OK
    api.import_agent_run(place, "base", [case])
    stamp = api.regression_suite(place, "base")["stamp"]
    trials = [dict(id="T2", trial=t, response=OK["response"]) for t in ("a", "b")]
    if not baseline_check:
        trials[-1]["verdict"] = "pass"
    result = api.trace_reliability(place, "base", stamp, trials, k=2)
    assert result["unknown"] == (2 if baseline_check else 1)
    assert not result["eligible"] and result["passAllK"] is None


def test_walkthrough_catches_regression_and_keeps_simulation_visible(place):
    from pathlib import Path

    def answers(name):
        path = Path(__file__).resolve().parents[1] / "examples" / "agent-eval" / (name + ".jsonl")
        return [json.loads(line) for line in path.read_text().splitlines()]

    api.import_agent_run(place, "v1", answers("baseline"))
    stamp = api.regression_suite(place, "v1")["stamp"]
    for version, file, status in [("v2", "blanket-change", "blocked"), ("v3", "targeted-change", "incomplete")]:
        api.score_traces(place, "v1", version, stamp, answers(file))
        assert api.decision_report(place, "v1", version)["status"] == status
    with pytest.raises(Problem, match="simulated"):
        api.import_agent_run(place, "mixed", [BAD, dict(OK, simulated=True)])
    with pytest.raises(Problem, match="simulated"):
        api.score_traces(place, "v1", "mixed", stamp, [dict(answers("targeted-change")[0], simulated=False)])


def test_omitted_verdict_survives_using_candidate_as_next_baseline(place):
    api.import_agent_run(place, "base", [dict(OK, verdict="fail")])
    for before, after in [("base", "v2"), ("v2", "v3")]:
        stamp = api.regression_suite(place, before)["stamp"]
        api.score_traces(place, before, after, stamp, [OK])
        saved = api.traces(place)[0]
        assert saved["verdict"] == "unknown" and saved["checkMissing"]
        score = api.agent_scorecard(place, before, after)
        assert (score["checkGaps"], score["fixed"], score["unknown"]) == (1, 0, 1)
        assert score["evidence"]["status"] == "incomplete"
