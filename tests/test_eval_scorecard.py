"""Cross-check the local Eval reports against the public trace and label APIs."""

import json
from pathlib import Path

import pytest

from bluefold import agent_metrics, api
from bluefold.engine import Problem


@pytest.fixture
def sample(place):
    api.example_traces(place)
    return place


def test_example_files_and_strict_repeat_checks(sample):
    def rows(name):
        path = Path(__file__).parent.parent / "examples" / "agent-eval" / name
        return [json.loads(line) for line in path.read_text().splitlines()]

    stamp = api.regression_suite(sample, "1.7")["stamp"]
    api.score_traces(sample, "1.7", "audit", stamp, rows("checks.jsonl"))
    audit = api.agent_scorecard(sample, "1.7", "audit", budget_usd=0.02)["after"]
    assert (audit["pass"], audit["fail"], audit["unverified"], audit["withinBudget"]) == (6, 1, 1, 4)
    assert audit["totalCostUsd"] == pytest.approx(0.14)
    trials = rows("trials.jsonl")
    result = api.trace_reliability(sample, "1.7", stamp, trials, 3)
    assert (result["passAt1"], result["passAtK"], result["passAllK"]) == (0.875, 1, 0.625)
    strict = api.trace_reliability(sample, "1.7", stamp, trials, 3, require_checks=True)
    assert strict["eligible"] == 0 and strict["passAllK"] is None
    with pytest.raises(Problem):
        api.trace_reliability(sample, "1.7", stamp, trials, 3, require_checks="yes")


def relabel(project, name, version, **changes):
    row = next(t for t in api.traces(project) if t["name"] == name and t["version"] == version)
    trace = api.trace(project, row["id"])
    labels = {k: trace[k] for k in ("id", "revision", "prompt", "expected", "actual", "use")}
    return api.label_trace(project, **(labels | changes))


def test_deadline_changes_budget_but_preserves_case_links_and_answer_grades(sample):
    short = api.agent_scorecard(sample, "1.7", "1.8", deadline_ms=2000)
    long = api.agent_scorecard(sample, "1.7", "1.8", deadline_ms=3000)
    for key, passed in (("before", 6), ("after", 7)):
        assert short[key]["pass"] == long[key]["pass"] == long[key]["withinBudget"] == passed
        assert short[key]["withinBudget"] == 4 and short[key]["tokensPerPass"] == 5828 / passed
    a, b = (next(r for r in result["rows"] if r["name"] == "RF-018") for result in (short, long))
    assert a["change"] == b["change"] == "fixed"
    assert a["after"]["checked"] == b["after"]["checked"] == "pass"
    assert a["after"]["budget"] == "fail" and b["after"]["budget"] == "pass"
    assert a["after"]["id"] == b["after"]["id"]
    original = api.trace(sample, a["after"]["id"])
    assert original["actual"] == "unknown" and original["outcome"] == "pass"
    assert "checked" not in original and "budget" not in original


def test_imported_checks_and_costs_affect_report_without_rewriting_exact_matches(sample):
    stamp = api.regression_suite(sample, "1.7")["stamp"]
    api.score_traces(sample, "1.7", "measured", stamp, [
        dict(id="RF-011", response="settled", verdict="fail", costUsd=0.50),
        dict(id="RF-012", response="settled", costUsd=0.25),
        dict(id="RF-013", response="unknown", verdict="pass", costUsd=0.25),
        dict(id="RF-014", response="PRIVATE_WRONG", verdict="pass", costUsd=0),
    ])
    regular = api.agent_scorecard(sample, "1.7", "measured", budget_usd=0.25)
    strict = api.agent_scorecard(sample, "1.7", "measured", budget_usd=0.25, require_checks=True)
    assert (strict["cases"], strict["excluded"]) == (4, 4)
    assert (strict["before"]["unverified"], strict["before"]["fail"]) == (3, 1)
    assert strict["after"]["externalChecks"] == 3 and strict["after"]["unverified"] == 1
    assert regular["after"]["pass"] == regular["after"]["withinBudget"] == 2
    assert strict["after"]["pass"] == strict["after"]["withinBudget"] == 1
    assert regular["after"]["costPerPass"] == 0.5
    assert strict["after"]["costPerPass"] == strict["after"]["totalCostUsd"] == 1
    assert regular["rows"][0]["gradeChange"] == "regressed"
    assert regular["rows"][0]["change"] == "unknown" and regular["evidence"]["status"] == "blocked"
    assert regular["rows"][0]["after"]["checked"] == "fail"
    assert strict["rows"][3]["after"]["checked"] == "fail"
    assert strict["rows"][-1]["change"] == "missing"
    assert "PRIVATE_WRONG" not in json.dumps(strict)
    exact = api.compare_traces(sample, "1.7", "measured")[0]
    assert exact["change"] == "same" and exact["after"]["outcome"] == "pass"


def test_unpriced_answers_remain_unverified_for_cost_cap_even_when_correct(sample):
    stamp = api.regression_suite(sample, "1.7")["stamp"]
    api.score_traces(sample, "1.7", "partial", stamp, [
        dict(id="RF-011", response="settled", costUsd=0), dict(id="RF-012", response="settled")
    ])
    report = api.agent_scorecard(sample, "1.7", "partial", budget_usd=0)
    after = report["after"]
    assert (after["pass"], after["withinBudget"], after["budgetUnknown"], after["costCount"]) == (2, 1, 1, 1)
    assert after["totalCostUsd"] is after["costPerPass"] is None
    assert [row["after"]["budget"] for row in report["rows"][:2]] == ["pass", "unknown"]
    assert report["before"]["budgetUnknown"] == 2


@pytest.mark.parametrize("bad", [None, 1, "false", []])
def test_check_requirement_is_an_explicit_boolean(sample, bad):
    with pytest.raises(Problem):
        api.agent_scorecard(sample, "1.7", "1.8", require_checks=bad)


def test_case_rows_and_aggregates_use_one_snapshot_during_an_edit(sample, monkeypatch):
    summarize = agent_metrics.summarize

    def edit_during_summary(*args, **kwargs):
        relabel(sample, "RF-012", "1.8", actual="settled")
        return summarize(*args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(agent_metrics, "summarize", edit_during_summary)
        snapshot = api.agent_scorecard(sample, "1.7", "1.8")
    refreshed = api.agent_scorecard(sample, "1.7", "1.8")
    assert snapshot["regressed"] == 1 and snapshot["rows"][1]["change"] == "regressed"
    assert snapshot["rows"][1]["after"]["outcome"] == "fail"
    assert refreshed["regressed"] == 0 and refreshed["rows"][1]["change"] == "same"
    assert refreshed["after"]["pass"] == 8


def test_repeated_trials_use_selected_reference_without_disclosing_or_persisting_answers(sample):
    relabel(sample, "RF-011", "1.7", prompt="PRIVATE_PROMPT", expected="PRIVATE_REFERENCE")
    stamp = api.regression_suite(sample, "1.7")["stamp"]
    trials = [dict(id="RF-011", trial=f"PRIVATE_TRIAL_{n}", response="PRIVATE_REFERENCE",
                   verdict="pass" if n < 2 else "fail") for n in range(3)]
    trials += [dict(id="RF-012", trial=str(n), response="settled") for n in range(3)]
    trials.append(dict(id="RF-013", trial="1", response="PRIVATE_RESPONSE"))
    trials.append(dict(id="RF-014", trial="1", response=""))

    def project_files():
        return {file: file.read_bytes() for file in (sample / "eval").rglob("*") if file.is_file()}

    saved = project_files()
    report = api.trace_reliability(sample, "1.7", stamp, trials, k=3)
    assert (report["cases"], report["eligible"], report["missing"]) == (8, 2, 4)
    assert report["insufficient"] == report["unscored"] == 1
    assert report["passAt1"] == pytest.approx(5 / 6)
    assert report["passAtK"] == 1 and report["passAllK"] == 0.5
    assert "PRIVATE_" not in json.dumps(report)
    assert "PRIVATE_" not in json.dumps(api.agent_scorecard(sample, "1.7", "1.8"))
    with pytest.raises(Problem):
        api.trace_reliability(sample, "1.7", stamp, trials + trials, k=3)
    assert project_files() == saved


def test_trial_stamp_is_bound_to_one_project_version_and_label_revision(sample):
    stamp = api.regression_suite(sample, "1.7")["stamp"]
    trials = [dict(id="RF-011", response="settled", trial=str(i)) for i in range(2)]
    other = sample / "other"
    api.example_traces(other)
    relabel(sample, "RF-011", "1.7", expected="pending")
    for project, baseline in ((other, "1.7"), (sample, "1.8"), (sample, "1.7"), (sample, "absent")):
        with pytest.raises(Problem, match="baseline changed"):
            api.trace_reliability(project, baseline, stamp, trials, k=2)
    current = api.regression_suite(sample, "1.7")["stamp"]
    assert api.trace_reliability(sample, "1.7", current, trials, k=2)["passAt1"] == 0
