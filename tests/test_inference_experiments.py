"""Inference snapshots preserve measured totals and never copy private case data."""

import json

import pytest

from bluefold import api, inference_experiments, traces, workflow_runner, workflows
from bluefold.engine import Problem, tasks


def sample(name="PRIVATE_case", **updates):
    return dict(dict(id=name, prompt=f"PRIVATE_input_{name}", expected="PRIVATE_answer", response="PRIVATE_answer",
                     durationMs=500, inputTokens=80, outputTokens=20, costUsd=0.25), **updates)


def compare(place, before, after):
    api.import_agent_run(place, "v1", before)
    api.import_agent_run(place, "v2", after)
    return api.inference_preview(place, "v1", "v2")


def save(place, preview):
    return api.save_inference_comparison(place, preview["before"], preview["after"], preview["stamp"])["id"]


def registry(place):
    with traces.store(place) as db:
        return inference_experiments.entries(db)


def test_open_legacy_and_preview_are_read_only(place, monkeypatch):
    assert api.inference_versions(place) == [] and registry(place) == []
    with pytest.raises(Problem, match="no longer"):
        api.inference_comparison(place, "missing")
    assert not (place / "eval").exists()
    api.example_traces(place)
    file = place / "eval/traces.sqlite3"
    before = file.read_bytes()
    monkeypatch.setattr(tasks, "begin", lambda *a, **kw: pytest.fail("started a task"))
    monkeypatch.setattr(workflow_runner, "configured", lambda *a, **kw: pytest.fail("opened a workflow"))
    assert registry(place) == []
    assert [v["version"] for v in api.inference_versions(place)] == ["1.7", "1.8"]
    result = api.inference_preview(place, "1.7", "1.8")
    assert result["sample"] and result["status"] == "attention"
    assert result["fixed"] == 2 and result["regressed"] == 1
    assert result["rows"][0]["name"] == "RF-012" and result["rows"][0]["change"] == "regressed"
    assert file.read_bytes() == before


def test_save_only_aggregates_and_reopen_with_live_links(place):
    report = compare(place, [sample(), sample("PRIVATE_failed", response="PRIVATE_miss", costUsd=.5)],
                     [sample(costUsd=.1), sample("PRIVATE_failed", costUsd=.1)])
    assert report["status"] == "review" and report["complete"]
    a, b = report["metrics"]["before"], report["metrics"]["after"]
    assert (a["tokensPerPass"], b["tokensPerPass"]) == (200, 100)
    assert (a["costPerPass"], b["costPerPass"]) == (.75, .1)
    assert (a["passed"], b["passed"]) == (1, 2)
    assert report["rows"][0]["name"] == "PRIVATE_failed"
    key = save(place, report)
    assert save(place, report) == key
    reopened = api.inference_comparison(place, key)
    assert reopened["rows"] == report["rows"] and not reopened["stale"] and reopened["metrics"] == report["metrics"]
    with traces.store(place) as db:
        row, = db.execute("SELECT record FROM inference_comparisons").fetchall()
        assert "PRIVATE_" not in row[0] and report["rows"][0]["id"] not in row[0]
    entry, = registry(place)
    assert entry["ref"] == {"comparisonId": key} and entry["id"] == "inference:" + key
    assert entry["status"] == "review" and "PRIVATE_" not in json.dumps(entry)


def test_pending_save_and_saved_snapshot_have_revision_guards(place):
    result = compare(place, [sample()], [sample()])
    key = save(place, result)
    api.import_agent_run(place, "unrelated", [sample()])
    assert registry(place)[0]["status"] == "review"
    row = next(t for t in api.traces(place) if t["version"] == "v2")
    api.label_trace(place, row["id"], row["revision"], "PRIVATE_changed", "same", "different", "regression")
    with pytest.raises(Problem, match="comparison changed"):
        save(place, result)
    assert registry(place)[0]["status"] == "stale"
    snapshot = api.inference_comparison(place, key)
    assert snapshot["stale"] and not snapshot["rows"] and snapshot["metrics"] == result["metrics"]
    api.remove_trace(place, row["id"], row["revision"] + 1)
    assert api.inference_comparison(place, key) == snapshot


def test_generation_is_separate_and_partial_coverage_hides_measurements(place):
    first = [sample("a", durationMs=0, generationMs=11), sample("b", durationMs=10, generationMs=3)]
    second = [sample("a", generationMs=1, durationMs=None, costUsd=None), sample("b", generationMs=6, inputTokens=None)]
    result = compare(place, first, second)
    a, b = result["metrics"]["before"], result["metrics"]["after"]
    assert a["p95Ms"] == 10 and a["generationP95Ms"] == 11 and a["elapsedCount"] == 2
    assert b["generationP95Ms"] == 6 and b["p95Ms"] is None and b["elapsedCount"] == 1
    assert b["tokensPerPass"] is b["costPerPass"] is b["totalTokens"] is b["totalCostUsd"] is None
    assert b["tokenCount"] == b["costCount"] == 1


def test_none_is_distinct_from_zero_and_ungraded_tasks_count(place):
    result = compare(place, [sample()], [sample(response="", costUsd=0, inputTokens=0, outputTokens=0, durationMs=0)])
    side = result["metrics"]["after"]
    assert side["totalTokens"] == side["totalCostUsd"] == side["p95Ms"] == 0
    assert side["costPerPass"] is side["tokensPerPass"] is None
    assert result["unknown"] == 1 and not result["complete"] and result["status"] == "attention"


@pytest.mark.parametrize(("updates", "reason"), [
    (dict(check=dict(id="new", kind="reply", fingerprint="new")), "check_changed"),
    (dict(state=dict(source="live", fingerprint="changed", runId="before")), "state_reused"),
    (dict(state=dict(source="replay", fingerprint="old", runId="again")), "source_changed"),
    (dict(state=dict(source="live", fingerprint="old", runId="new")), "state_conflict"),
])
def test_lighter_measurements_do_not_resolve_incompatible_checks(place, updates, reason):
    base = sample(verdict="fail", check=dict(id="rule", kind="state", fingerprint="PRIVATE_rule"),
                  state=dict(source="live", runId="before", fingerprint="old"))
    result = compare(place, [base], [dict(base, verdict="pass", durationMs=1, **updates)])
    assert not result["complete"] and result["fixed"] == 0 and result["status"] == "attention"
    assert result["rows"][0]["reason"] == reason and result["rows"][0]["change"] == "unknown"
    assert result["evidenceGaps"] == 1


def test_changed_or_unpaired_references_do_not_affect_the_matching_subset(place):
    result = compare(place, [sample("a"), sample("b", durationMs=45000), sample("c")],
                     [sample("a"), sample("b", expected="changed"), sample("d")])
    assert (result["cases"], result["excluded"]) == (1, 3)
    assert result["metrics"]["before"]["p95Ms"] == 500 and not result["complete"]
    assert sorted(r["change"] for r in result["rows"]) == ["changed", "missing", "missing"]
    api.import_agent_run(place, "v3", [sample("e")])
    empty = api.inference_preview(place, "v1", "v3")
    assert empty["cases"] == 0 and not empty["complete"]
    with pytest.raises(Problem, match="Match at least one"):
        save(place, empty)
    assert not registry(place)


def test_reject_invalid_versions_samples_and_prompt_trials(place):
    api.import_agent_run(place, "real", [sample()])
    api.import_agent_run(place, "sample", [sample(simulated=True)])
    with traces.store(place, writing=True) as db:
        case = next(traces.records(db, "regression", "real"))
        traces.save_answer(db, case, "trial", sample(), simulation=True)
    assert api.inference_versions(place)[-1]["trial"]
    for name in ("sample", "real", "trial", "missing", None, 1):
        with pytest.raises(Problem):
            api.inference_preview(place, "real", name)
    assert registry(place) == []


def test_repeated_runs_account_for_all_attempts_and_detect_removed_sibling(place):
    key = api.import_agent_run(place, "base", [sample()])["focus"]
    with traces.store(place, writing=True) as db:
        cases = traces.regression(db, "base")
        source = traces.read(db, key)
        for i in (1, 2):
            meta = dict(workflowId="job", workflowAttempt=i, workflowAttempts=2, workflowCases=1,
                        workflowBaseline=traces.suite_stamp(cases), trialSource=key, trialRevision=source["revision"])
            answer = sample(durationMs=i * 1000, response=source["actual"] if i == 1 else "wrong", toolCalls=0, toolErrors=0)
            sibling = workflows._save(db, source, answer, f"run-{i}", meta)
    report = api.inference_preview(place, "base", "run-1")
    assert report["pooled"] and report["regressed"] == 1
    assert report["metrics"]["after"]["count"] == 2 and report["metrics"]["after"]["p95Ms"] == 2000
    assert report["metrics"]["after"]["tokensPerPass"] == 200
    saved = save(place, report)
    api.remove_trace(place, sibling["id"], sibling["revision"])
    assert api.inference_comparison(place, saved)["stale"]
    assert registry(place)[0]["status"] == "stale"
    assert not api.inference_preview(place, "base", "run-1")["complete"]
