"""Repeated trials are scoped to cases, and ambiguous evidence stays visible."""

import json
from itertools import combinations

import pytest

from bluefold.engine import Problem
from bluefold.repeats import judge, summarize


def rows(name, answers):
    return [dict(id=name, trial=str(i), response=answer) for i, answer in enumerate(answers)]


@pytest.mark.parametrize("outcome,results", [
    ("pass", ("pass", "pass", "fail", "unknown")),
    ("fail", ("fail", "fail", "fail", "fail")),
    ("unknown", ("unknown", "unknown", "fail", "unknown")),
])
def test_external_check_cannot_override_a_mismatch_or_supply_a_missing_answer(outcome, results):
    assert judge(outcome) == outcome
    assert tuple(judge(outcome, verdict) for verdict in (None, "pass", "fail", "unknown")) == results


def test_rates_weight_cases_equally_and_share_an_eligible_cohort():
    # Trial IDs can repeat across different cases. Blank/missing responses are unresolved.
    trials = rows("first", [" yes ", "yes", "yes", "yes", "no"]) + rows("second", ["no"] * 3)
    trials += rows("short", ["yes", "yes"]) + rows("partial", ["yes", "yes", "yes", " "])
    trials += [dict(id="absent response", trial="PRIVATE_TRIAL")]
    references = dict.fromkeys(["first", "second", "short", "partial", "absent response", "missing"], "yes")
    result = summarize(references, trials, 3)
    assert result == dict(
        k=3, cases=6, eligible=2, missing=1, unscored=2, insufficient=1,
        evidenceGaps=0, legacyChecks=0,
        trials=15, passes=9, failures=4, unknown=2,
        passAt1=0.4, passAtK=0.5, passAllK=0.2,
    )
    assert summarize(references, trials[::-1], 3) == result


def test_estimates_match_enumerating_each_subset():
    for n in range(2, 8):
        for k in range(2, n + 1):
            for passes in range(n + 1):
                flags = [i < passes for i in range(n)]
                trials = rows("a", ["yes" if f else "no" for f in flags])
                result = summarize({"a": "yes"}, trials, k)
                subsets = list(combinations(flags, k))
                assert result["passAt1"] == passes / n
                assert result["passAtK"] == sum(map(any, subsets)) / len(subsets)
                assert result["passAllK"] == sum(map(all, subsets)) / len(subsets)


def test_checks_case_sensitive_matching_and_private_fields():
    trials = [
        dict(id="x", trial="1", response="PRIVATE_ANSWER", verdict="pass"),
        dict(id="x", trial="2", response="private_answer", verdict="unknown"),
        dict(id="x", trial="3", response="PRIVATE_ANSWER", verdict="fail"),
        dict(id="x", trial="PRIVATE_TRIAL", response="", verdict="fail", prompt="PRIVATE_PROMPT"),
        dict(id="y", trial="1", response="unknown", verdict="unknown"),
        dict(id="y", trial="2", response="unknown"),
    ]
    result = summarize({"x": "PRIVATE_ANSWER", "y": "unknown"}, trials, 2)
    assert (result["eligible"], result["unscored"]) == (1, 1)
    assert result["legacyChecks"] == 1 and result["evidenceGaps"] == 0
    # y has a verdict on one attempt, so omitting it on the other cannot produce a pass.
    assert (result["passes"], result["failures"], result["unknown"]) == (1, 3, 2)
    assert (result["passAt1"], result["passAtK"], result["passAllK"]) == (0.25, 0.5, 0)
    assert "PRIVATE" not in json.dumps(result)


def checked_trials(name, n=3):
    return [dict(t, verdict="pass", check=dict(id="PRIVATE_CHECK", fingerprint="PRIVATE_RULE", kind="state"),
                 state=dict(source="live", fingerprint="PRIVATE_SUCCESS", runId=f"PRIVATE_RUN_{t['trial']}"))
            for t in rows(name, ["yes"] * n)]


@pytest.mark.parametrize("change", [
    dict(check=dict(id="PRIVATE_CHECK", fingerprint="PRIVATE_CHANGED", kind="state")),
    dict(state=dict(source="replay", fingerprint="PRIVATE_SUCCESS", runId="PRIVATE_NEW_RUN")),
    dict(state=dict(source="simulation", fingerprint="PRIVATE_SUCCESS", runId="PRIVATE_NEW_RUN")),
    dict(state=dict(source="live", fingerprint="PRIVATE_SUCCESS")),
    dict(state=dict(source="live", fingerprint="PRIVATE_SUCCESS", runId="PRIVATE_RUN_1")),
    dict(verdict="fail"),
])
def test_inconsistent_groups_are_excluded_whole_but_raw_grades_are_preserved(change):
    trials = checked_trials("PRIVATE_CASE") + checked_trials("other")
    trials[2].update(change)
    expected = {"PRIVATE_CASE": "yes", "other": "yes"}
    result = summarize(expected, trials, 2)
    assert result == summarize(expected, trials[::-1], 2)
    assert result["evidenceGaps"] == result["unscored"] == result["eligible"] == 1
    assert result["legacyChecks"] == result["unknown"] == 0
    assert result["trials"] == result["passes"] + result["failures"] == 6
    assert result["failures"] == int(change.get("verdict") == "fail")
    assert result["passAt1"] == result["passAtK"] == result["passAllK"] == 1
    assert "PRIVATE" not in json.dumps(result)


def test_legacy_and_text_rates_are_separate_from_unscored_structured_cases():
    legacy = [dict(t, verdict="pass") for t in rows("old", ["yes", "no"])]
    trial = checked_trials("partial", 1)[0]
    mixed = [trial, dict(id="partial", trial="another", response="yes", verdict="pass")]
    replay = checked_trials("replay", 2)
    for t in replay:
        t["state"]["source"] = "replay"
    result = summarize(dict.fromkeys(("old", "text", "partial", "replay"), "yes"),
                       legacy + rows("text", ["no", "no"]) + mixed + replay, 2)
    assert result["eligible"] == result["unscored"] == result["evidenceGaps"] == 2
    assert result["legacyChecks"] == 1
    assert (result["passAt1"], result["passAtK"], result["passAllK"]) == (0.25, 0.5, 0)
    assert (result["passes"], result["failures"], result["unknown"]) == (5, 3, 0)


def test_large_structured_group_checks_every_execution():
    trials = checked_trials("x", 5000)
    assert summarize({"x": "yes"}, trials, 20)["passAllK"] == 1
    trials[-1]["state"]["runId"] = trials[-2]["state"]["runId"]
    result = summarize({"x": "yes"}, trials, 20)
    assert result["evidenceGaps"] == 1 and result["passAllK"] is None


@pytest.mark.parametrize("trials", [[], rows("a", ["yes"]), rows("a", ["yes", ""])])
def test_no_eligible_cases_means_rates_are_not_available(trials):
    result = summarize({"a": "yes"}, trials, 2)
    assert result["missing"] + result["insufficient"] + result["unscored"] == 1
    assert result["eligible"] == 0
    assert result["passAt1"] is result["passAtK"] is result["passAllK"] is None
    assert summarize({}, [], 2)["cases"] == 0


@pytest.mark.parametrize("k", [True, None, 1, 2.0, "3", 21])
def test_invalid_repeat_count(k):
    with pytest.raises(Problem):
        summarize({"a": "yes"}, [], k)


@pytest.mark.parametrize("bad", [
    None, {"id": None}, {"trial": None}, {"id": []}, {"id": " x"}, {"id": "absent"},
    {"trial": 0}, {"trial": "  "}, {"trial": "a" * 81}, {"trial": "a\x00"},
    {"response": False}, {"response": None}, {"response": "a" * 16001}, {"response": "\x00"},
    {"verdict": None}, {"verdict": False}, {"verdict": []}, {"verdict": "yes"},
    {"check": {"id": "PRIVATE_CHECK", "fingerprint": "PRIVATE_RULE"}},
    {"verdict": "pass", "state": {"source": "live", "fingerprint": "PRIVATE_FP"}},
    {"verdict": "pass", "check": {"id": "PRIVATE_CHECK", "fingerprint": "PRIVATE_RULE", "extra": "PRIVATE"}},
])
def test_reject_invalid_trial_without_echoing_raw_values(bad):
    trial = {**dict(id="x", trial="PRIVATE_TRIAL", response="PRIVATE_TEXT"), **bad} if bad else None
    with pytest.raises(Problem) as error:
        summarize({"x": "yes"}, [trial], 2)
    assert "PRIVATE" not in str(error.value)


def test_duplicate_trial_ids_per_case_and_size_limits():
    with pytest.raises(Problem):
        summarize({"x": "yes"}, [dict(id="x", trial=t, response="yes") for t in ("A", " A ")], 2)
    trials = rows("x", ["yes"] * 5001)
    with pytest.raises(Problem):
        summarize({"x": "yes"}, trials, 2)
    assert summarize({"x": "yes"}, trials[:5000], 20)["passAllK"] == 1


@pytest.mark.parametrize("references", [None, [], {"": "yes"}, {"x ": "yes"}, {"x": " "}, {"x": False}])
def test_invalid_references(references):
    with pytest.raises(Problem):
        summarize(references, [], 2)
