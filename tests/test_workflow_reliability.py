"""Repeats keep unknown coverage explicit and do not expose task inputs or responses."""

import json
from copy import deepcopy
from itertools import product

import pytest

from bluefold import traces
from bluefold.engine import Problem
from bluefold.workflow_reliability import summarize


def trace(name, attempt, status):
    expected = "PRIVATE_GOLD_" + name
    response = {"pass": expected, "fail": "PRIVATE_MISS", "unknown": ""}[status]
    t = traces.make(dict(source="bluefold", status="ok", durationMs=attempt * 10, inputTokens=10,
                         outputTokens=2, costUsd=0.125, events=[dict(kind="tool", status="error" if attempt == 2 else "ok")],
                         notes=["PRIVATE_NOTE"]), name, f"PRIVATE_VERSION_{attempt}")
    t.update(workflowId="PRIVATE_JOB", workflowAttempt=attempt, prompt="PRIVATE_INPUT_" + name,
             expected=expected, actual=response, outcome=status, use="regression", revision=1)
    return t


def run(**outcomes):
    return [[trace(name, index, status) for name, status in zip(outcomes, values, strict=True)]
            for index, values in enumerate(zip(*outcomes.values(), strict=True), 1)]


def test_reordered_cases_and_same_denominator_for_all_rates():
    attempts = run(
        A=["fail", "fail", "fail"],
        B=["pass", "pass", "pass"],
        D=["pass", "fail", "pass"],
        C=["fail", "pass", "unknown"],
    )
    attempts[1].reverse()
    before = deepcopy(attempts)
    report = summarize(attempts)
    assert attempts == before
    assert report["evidenceGaps"] == 0
    assert (report["cases"], report["attempts"], report["eligible"], report["unscored"], report["unstable"]) == (4, 3, 3, 1, 2)
    assert report["passAt1"] == 5 / 9 and report["passAtK"] == 2 / 3 and report["passAllK"] == 1 / 3
    assert report["rows"] == [
        dict(name="C", outcomes=["fail", "pass", "unknown"], unstable=True),
        dict(name="D", outcomes=["pass", "fail", "pass"], unstable=True),
        dict(name="A", outcomes=["fail", "fail", "fail"], unstable=False),
        dict(name="B", outcomes=["pass", "pass", "pass"], unstable=False),
    ]
    metrics = report["metrics"]
    assert (metrics["pass"], metrics["fail"], metrics["unverified"]) == (6, 5, 1)
    assert (metrics["toolCalls"], metrics["toolErrors"]) == (12, 4)
    assert metrics["elapsedCount"] == 12 and metrics["p95Ms"] == 30
    assert metrics["totalTokens"] == 144 and metrics["tokensPerPass"] == 24
    assert metrics["totalCostUsd"] == 1.5 and metrics["costPerPass"] == 0.25
    encoded = json.dumps(report, allow_nan=False)
    assert "PRIVATE_" not in encoded
    assert not any(t["id"] in encoded for attempt in attempts for t in attempt)


def test_missing_harness_counts_are_unknown_across_attempts():
    attempts = run(A=["pass", "pass"])
    attempts[0][0].update(toolErrorsReported=False)
    metrics = summarize(attempts)["metrics"]
    assert metrics["toolCalls"] == 2 and metrics["toolErrors"] is None
    attempts[0][0].update(toolCallsReported=False, toolCalls=0)
    assert summarize(attempts)["metrics"]["toolCalls"] is None


def test_external_checks_override_success_but_cannot_erase_a_known_failure():
    attempts = run(A=["pass", "pass"], B=["fail", "fail"], C=["pass", "pass"])
    for attempt in attempts:
        for t in attempt:
            t["check"] = dict(id="PRIVATE_CHECK", fingerprint="PRIVATE_RULE")
    attempts[0][0]["verdict"] = "fail"
    attempts[1][0]["verdict"] = "pass"
    attempts[0][2]["verdict"] = "pass"
    attempts[0][1]["verdict"] = "pass"
    attempts[1][1]["verdict"] = "unknown"
    attempts[1][2]["verdict"] = "unknown"
    report = summarize(attempts)
    assert report["evidenceGaps"] == 0
    assert (report["eligible"], report["unstable"], report["unscored"]) == (2, 1, 1)
    assert report["passAt1"] == .25 and report["passAtK"] == .5 and report["passAllK"] == 0
    assert [row["outcomes"] for row in report["rows"]] == [["fail", "pass"], ["fail", "fail"], ["pass", "unknown"]]
    assert report["metrics"]["externalChecks"] == 4


def test_one_omitted_check_cannot_establish_repeatability():
    attempts = run(A=["pass", "pass"], B=["fail", "pass"], C=["pass", "pass"])
    attempts[1][0]["verdict"] = "pass"
    attempts[1][1]["verdict"] = "pass"
    report = summarize(attempts, baseline_checks={"C"})
    assert report["eligible"] == report["unstable"] == 0
    assert report["evidenceGaps"] == report["unscored"] == 3
    assert all(row["evidenceReason"] == "check_unknown" for row in report["rows"])
    assert report["passAt1"] is report["passAtK"] is report["passAllK"] is None
    assert report["metrics"]["unverified"] == 3
    rows = {r["name"]: r["outcomes"] for r in report["rows"]}
    assert rows == {"A": ["unknown", "pass"], "B": ["fail", "pass"], "C": ["unknown", "unknown"]}


@pytest.mark.parametrize("reason", [
    "check_unknown", "check_changed", "state_missing", "state_reused", "state_conflict", "replay", "simulation",
])
def test_incomparable_grades_count_towards_usage_but_never_rates_or_instability(reason):
    attempts = run(A=["pass", "pass"], B=["pass", "pass"])
    for index, (t, _) in enumerate(attempts):
        t["verdict"] = ("fail", "pass")[index]
        if reason == "check_unknown":
            continue
        t["check"] = dict(id="PRIVATE_CHECK", kind="state", fingerprint="PRIVATE_RULE")
        if reason == "check_changed" and index:
            t["check"]["fingerprint"] = "PRIVATE_NEW"
        if reason == "state_missing" and index:
            continue
        t["state"] = dict(source=reason if reason in ("replay", "simulation") else "live",
                          fingerprint="PRIVATE_STATE" if reason == "state_conflict" else f"PRIVATE_STATE_{index}",
                          runId="PRIVATE_RUN" if reason == "state_reused" else f"PRIVATE_RUN_{index}")
    report = summarize(attempts)
    assert report["eligible"] == report["evidenceGaps"] == report["unscored"] == 1
    assert report["unstable"] == 0
    assert report["passAt1"] == report["passAtK"] == report["passAllK"] == 1
    assert report["rows"][0] == dict(name="A", outcomes=["fail", "pass"], unstable=False, evidenceReason=reason)
    metrics = report["metrics"]
    assert (metrics["pass"], metrics["fail"], metrics["externalChecks"]) == (3, 1, 2)
    assert (metrics["totalTokens"], metrics["totalCostUsd"], metrics["elapsedCount"]) == (48, .5, 4)
    assert "PRIVATE" not in json.dumps(report)


def test_all_attempts_must_be_comparable_even_when_the_first_two_agree():
    attempts = run(A=["pass"] * 3)
    for index, (t,) in enumerate(attempts):
        t.update(verdict="pass", check=dict(id="PRIVATE_CHECK", fingerprint="PRIVATE_RULE", kind="state"),
                 state=dict(source="live", fingerprint="PRIVATE_SNAPSHOT", runId=f"PRIVATE_RUN_{index}"))
    assert summarize(attempts)["passAllK"] == 1
    attempts[2][0]["state"]["runId"] = attempts[1][0]["state"]["runId"]
    report = summarize(attempts)
    assert report["evidenceGaps"] == 1 and report["eligible"] == 0
    assert report["rows"][0]["evidenceReason"] == "attempt_mismatch"
    assert report["passAt1"] is report["passAtK"] is report["passAllK"] is None


def test_incomplete_usage_and_no_eligible_cases_do_not_produce_zero_rates():
    attempts = run(A=["unknown", "pass"], B=["fail", "unknown"])
    attempts[0][0].update(inputTokens=None, durationMs=None)
    del attempts[0][1]["costUsd"]
    report = summarize(attempts)
    assert report["eligible"] == report["unstable"] == 0 and report["unscored"] == 2
    assert report["passAt1"] is report["passAtK"] is report["passAllK"] is None
    m = report["metrics"]
    assert m["tokenCount"] == m["costCount"] == m["elapsedCount"] == 3
    assert m["totalTokens"] is m["tokensPerPass"] is m["totalCostUsd"] is m["costPerPass"] is None


@pytest.mark.parametrize("k", range(2, 6))
def test_observed_rates_for_every_binary_sequence(k):
    for values in product(("pass", "fail"), repeat=k):
        result = summarize(run(X=values))
        n = values.count("pass")
        assert result["passAt1"] == n / k
        assert result["passAtK"] == int(n > 0)
        assert result["passAllK"] == int(n == k)
        assert result["unstable"] == int(0 < n < k)
        if not n:
            assert result["metrics"]["tokensPerPass"] is result["metrics"]["costPerPass"] is None


@pytest.mark.parametrize("bad", [None, "PRIVATE", [], [[]], [[], []], [{}] * 2, [[None], [None]], [[]] * 6])
def test_reject_malformed_or_empty_batches(bad):
    with pytest.raises(Problem):
        summarize(bad)


def test_reject_missing_extra_duplicate_or_reused_observations():
    valid = run(A=["pass", "fail"], B=["fail", "fail"])
    first, second = valid
    for rows in (
        second[:-1], second + [trace("C", 2, "pass")], second + [trace("A", 2, "pass")],
        [dict(second[0], id=first[1]["id"]), second[1]], [dict(t, version=first[0]["version"]) for t in second],
        [dict(t, workflowId="different") for t in second],
    ):
        with pytest.raises(Problem):
            summarize([first, rows])
    for k in (1, 6):
        with pytest.raises(Problem):
            summarize(run(A=["pass"] * k))


def test_incomplete_or_inconsistent_job_metadata():
    attempts = run(A=["pass", "pass", "pass"], B=["fail", "pass", "fail"])
    for attempt in attempts:
        for t in attempt:
            t.update(workflowCases=2, workflowAttempts=3, workflowBaseline="PRIVATE_STAMP", trialSource="PRIVATE_SOURCE", trialRevision=1)
    report = summarize(attempts)
    assert report["eligible"] == 2 and "PRIVATE" not in json.dumps(report)
    with pytest.raises(Problem):
        summarize([a[:1] for a in attempts])
    with pytest.raises(Problem):
        summarize(attempts[:2])
    for field, value in (("workflowAttempts", 3.0), ("workflowCases", 2.0), ("workflowBaseline", "other"),
                         ("trialSource", "other"), ("trialRevision", 2)):
        changed = deepcopy(attempts)
        changed[-1][-1][field] = value
        with pytest.raises(Problem):
            summarize(changed)


@pytest.mark.parametrize("bad", [
    dict(name="X"), dict(name=None), dict(name=" A "), dict(id=""), dict(workflowId=None), dict(workflowId=""),
    dict(workflowAttempt=True), dict(workflowAttempt=1.0), dict(workflowAttempt=2), dict(version="another"),
    dict(workflowEdited=True), dict(trialEdited=True), dict(prompt="PRIVATE_OTHER"), dict(prompt=""),
    dict(expected="PRIVATE_OTHER", outcome="fail"), dict(expected=""), dict(example=True), dict(example=0),
    dict(actual=None), dict(actual="PRIVATE_MISS"), dict(outcome="unknown"), dict(verdict="PRIVATE_VERDICT"),
    dict(durationMs=-1), dict(inputTokens=True), dict(outputTokens=2.1), dict(costUsd=float("nan")),
    dict(toolErrors=2), dict(toolCalls=-1), dict(toolCalls=True),
])
def test_invalid_or_changed_records_never_leak_content(bad):
    attempts = run(A=["pass", "pass"], B=["fail", "pass"])
    attempts[0][0].update(bad)
    with pytest.raises(Problem) as error:
        summarize(attempts)
    assert "PRIVATE" not in str(error.value)
