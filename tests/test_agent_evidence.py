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
