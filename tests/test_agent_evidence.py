"""Optional evidence in answer files stays separate from exact answer labels."""

import json

import pytest

from bluefold import api
from bluefold.engine import Problem

EVIDENCE = dict(durationMs=1000.25, inputTokens=105, outputTokens=0, costUsd=0.003, verdict="fail")


@pytest.fixture
def suite(place):
    api.example_traces(place)
    return api.regression_suite(place, "1.7")["stamp"]


def submit(project, stamp, *rows):
    return api.score_traces(project, "1.7", "candidate", stamp, list(rows))


def edit(project, trace, **updates):
    labels = {k: trace[k] for k in ("id", "revision", "prompt", "expected", "actual", "use")}
    return api.label_trace(project, **(labels | updates))


def test_answer_measurements_do_not_imply_runtime_success_or_change_exact_match(place, suite):
    rows = [
        dict(id="RF-011", response="settled", **EVIDENCE, toolCalls=5, raw="PRIVATE_EVENT"),
        dict(id="RF-012", response="PRIVATE_LABEL", verdict="pass", durationMs=0, costUsd=0),
        dict(id="RF-013", response="", verdict="unknown"),
    ]
    assert submit(place, suite, *rows) == dict(version="candidate", scored=3, missing=5)
    summaries = {t["name"]: t for t in api.traces(place) if t["version"] == "candidate"}
    compared = api.compare_traces(place, "1.7", "candidate")
    for pair, row, outcome in zip(compared[:3], rows, ("pass", "fail", "unknown"), strict=True):
        summary = summaries[row["id"]]
        assert summary == pair["after"]
        trace = api.trace(place, summary["id"])
        assert "PRIVATE_" not in json.dumps(summary)
        assert "No runtime events" in trace["notes"][0]
        assert trace["events"][0]["durationMs"] is None
        for record in (trace, summary):
            assert record["answerOnly"] is True and record["status"] == "unknown"
            assert record["toolCalls"] == 0 and record["outcome"] == outcome
            for key in EVIDENCE:
                assert record.get(key) == row.get(key)
    assert b"PRIVATE_EVENT" not in (place / "eval" / "traces.sqlite3").read_bytes()
    message = api.trace_message(place, summaries["RF-012"]["id"])
    assert "PRIVATE_" not in message and "costUsd" not in message and "verdict" not in message


def test_missing_and_null_evidence_do_not_use_baseline_measurements(place, suite):
    nulls = dict.fromkeys(EVIDENCE)
    submit(place, suite, dict(id="RF-011", response="settled"), dict(id="RF-012", response="pending", **nulls))
    for pair in api.compare_traces(place, "1.7", "candidate")[:2]:
        trace = api.trace(place, pair["after"]["id"])
        assert trace["answerOnly"] and trace["notes"] == ["Answer only. No runtime events were recorded."]
        assert "costUsd" not in trace and "verdict" not in trace
        assert trace["durationMs"] is trace["inputTokens"] is trace["outputTokens"] is None
        assert "answerOnly" not in pair["before"]


@pytest.mark.parametrize("key,bad", [
    ("durationMs", True), ("durationMs", -0.1), ("durationMs", float("nan")), ("durationMs", 2**53),
    ("costUsd", False), ("costUsd", -1), ("costUsd", float("inf")), ("costUsd", "0.1"),
    ("inputTokens", 1.0), ("inputTokens", True), ("outputTokens", 1.5), ("outputTokens", 2**53),
    ("generationMs", -1), ("generationMs", True), ("capped", "false"), ("capped", None), ("truncated", 0),
    ("verdict", "ok"), ("verdict", []), ("verdict", True),
])
def test_invalid_evidence_rolls_back_the_whole_submission(place, suite, key, bad):
    valid = dict(id="RF-011", response="settled", **EVIDENCE)
    with pytest.raises(Problem, match=key):
        submit(place, suite, valid, dict(id="RF-012", response="pending", **{key: bad}))
    assert len(api.traces(place)) == 16
    assert submit(place, suite, valid)["scored"] == 1


@pytest.mark.parametrize("field", ["expected", "actual", "prompt"])
def test_label_changes_invalidate_only_dependent_evidence(place, suite, field):
    submit(place, suite, dict(id="RF-011", response="settled", **EVIDENCE))
    t = api.trace(place, api.traces(place)[0]["id"])
    unchanged = edit(place, t, actual=" settled ")
    assert all(unchanged[k] == v for k, v in EVIDENCE.items())
    with pytest.raises(Problem):
        edit(place, t, **{field: "stale"})
    assert api.trace(place, t["id"]) == unchanged

    updated = edit(place, unchanged, **{field: "new"})
    assert updated["verdict"] == "unknown"
    if field == "expected":
        assert all(updated[k] == EVIDENCE[k] for k in EVIDENCE if k != "verdict")
    else:
        assert updated["inputTokens"] is updated["outputTokens"] is updated["durationMs"] is None
        assert "costUsd" not in updated
    assert api.traces(place)[0]["verdict"] == "unknown"
    assert edit(place, updated, **{field: t[field]})["verdict"] == "unknown"


def test_stale_suite_cannot_import_evidence(place, suite):
    trace = next(t for t in api.traces(place) if t["version"] == "1.7")
    edit(place, api.trace(place, trace["id"]), expected="changed")
    with pytest.raises(Problem, match="baseline changed"):
        submit(place, suite, dict(id="RF-011", response="settled", **EVIDENCE))
    assert len(api.traces(place)) == 16


@pytest.mark.parametrize("flag", ["capped", "truncated"])
def test_truncated_match_is_a_failure_in_a_batch_and_in_repeated_trials(place, flag):
    row = dict(id="case", prompt="Task", expected="ok", response="ok", verdict="pass")
    cut = dict(row, **{flag: True})
    assert api.import_agent_run(place, "old", [row])["counts"]["pass"] == 1
    stamp = api.regression_suite(place, "old")["stamp"]
    api.score_traces(place, "old", "new", stamp, [cut])
    pair, = api.compare_traces(place, "old", "new")
    assert pair["change"] == "regressed" and pair["after"]["capped"] is True
    trace = api.trace(place, pair["after"]["id"])
    assert trace["outcome"] == "fail" and trace["expected"] == trace["actual"]
    assert trace["findings"][0]["title"] == "Response cut short"
    assert edit(place, trace, actual=" ok ")["outcome"] == "fail"
    assert api.decision_report(place, "old", "new")["status"] == "blocked"
    trials = [dict(cut, trial="a"), dict(row, trial="b", capped=False)]
    stats = api.trace_reliability(place, "old", stamp, trials, 2)
    assert (stats["passAt1"], stats["passAtK"], stats["passAllK"]) == (0.5, 1, 0)
    assert api.import_agent_run(place, "cut", [cut])["counts"]["fail"] == 1


def test_cut_match_cannot_be_exported_as_a_distinct_rejected_answer(place):
    row = dict(id="task", prompt="Task", expected="ok", response="ok", capped=True)
    result = api.import_agent_run(place, "base", [row])
    item = edit(place, api.trace(place, result["focus"]), use="train")
    with pytest.raises(Problem, match="different"):
        api.trace_training_data(place, "dpo", [dict(id=item["id"], revision=item["revision"])])


def test_generation_time_keeps_its_scope_and_does_not_satisfy_a_deadline(place):
    row = dict(id="task", prompt="Task", expected="ok", response="ok")
    api.import_agent_run(place, "base", [dict(row, durationMs=5)])
    stamp = api.regression_suite(place, "base")["stamp"]
    answer = dict(id="task", response="ok", inputTokens=20, outputTokens=2, generationMs=10, capped=False)
    api.score_traces(place, "base", "next", stamp, [answer])
    card = api.agent_scorecard(place, "base", "next", deadline_ms=100)
    side = card["after"]
    assert side["pass"] == side["budgetUnknown"] == 1 and side["withinBudget"] == 0
    assert side["totalTokens"] == 22 and side["p95Ms"] is None
    trace = api.trace(place, card["rows"][0]["after"]["id"])
    assert trace["generationMs"] == 10 and trace["durationMs"] is None and trace["status"] == "unknown"
    assert any("10 ms" in note for note in trace["notes"])
    assert api.decision_report(place, "base", "next", deadline_ms=100)["status"] == "incomplete"
    edited = edit(place, trace, actual="different")
    assert "generationMs" not in edited and edited["inputTokens"] is edited["outputTokens"] is None
    assert not any("10 ms" in note for note in edited["notes"])


@pytest.mark.parametrize("bad", [dict(prompt="PRIVATE"), dict(expected="PRIVATE"), dict(capped=False, truncated=True)])
def test_conflicting_references_and_completion_flags_roll_back(place, suite, bad):
    first = dict(id="RF-011", response="settled")
    second = dict(id="RF-012", response="settled", **bad)
    with pytest.raises(Problem) as error:
        submit(place, suite, first, second)
    assert "PRIVATE" not in str(error.value) and len(api.traces(place)) == 16
    with pytest.raises(Problem):
        api.trace_reliability(place, "1.7", suite, [dict(second, trial="a")], 2)
    source = api.regression_suite(place, "1.7")["inputs"][0]
    same = dict(first, prompt="  " + source["prompt"], expected=" settled  ")
    assert submit(place, suite, same)["scored"] == 1
