"""Local change plans, matched evidence and immutable decisions across releases."""

import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from bluefold import api, paper_sources, platforms, traces
from bluefold.engine import Problem

from .test_traces import STREAM, label, ref


def pair(place, **changes):
    source = label(place, api.import_trace(place, STREAM, "Refund", "v1"))
    candidate = label(place, api.import_trace(place, STREAM, "Refund", "v2"), **{"actual": "pending", **changes})
    return source, candidate


def plan(place, source, **options):
    return api.plan_trace_change(place, **ref(source), kind="tools", note="Try a fallback", **options)


def save(place, source, candidate, decision="keep", note="The fallback worked."):
    return api.record_iteration(place, **ref(source), candidate_id=candidate["id"],
                                candidate_revision=candidate["revision"], decision=decision, note=note)


def test_decision_keeps_only_the_local_citation_and_selected_evidence(place, monkeypatch):
    monkeypatch.setattr(platforms, "WINDOWS", True)
    source, candidate = pair(place)
    initial = api.trace_message(place, source["id"])
    paper = dict(id="2601.00001v1", title="PRIVATE_TITLE")
    monkeypatch.setattr(paper_sources, "lookup", lambda _: dict(**paper, abstract="SECRET_ABSTRACT"))
    row = api.lookup_paper(paper["id"])
    with pytest.raises(Problem, match="saved"):
        plan(place, source, paper_id=row["id"])
    api.save_papers([row["ref"]])
    rev = api.update_paper(row["id"], api.paper_library()[0]["revision"], "SECRET_NOTES", False)
    planned = api.plan_trace_change(place, **ref(source), kind="routing", note="PRIVATE_PROPOSAL",
                                    paper_id=row["id"], target=" PRIVATE_TARGET ", metric="tokens")
    assert planned["changePaper"] == paper
    assert planned["changeTarget"] == "PRIVATE_TARGET"
    api.remove_paper(row["id"], rev)
    planned = api.plan_trace_change(place, **ref(planned), kind="routing", note="PRIVATE_PROPOSAL",
                                    paper_id=row["id"], target="PRIVATE_TARGET", metric="tokens")
    assert planned["changePaper"] == paper
    with pytest.raises(Problem, match="saved"):
        plan(place, candidate, paper_id=row["id"])
    assert api.trace_message(place, source["id"]) == initial
    assert "PRIVATE_" not in json.dumps([api.traces(place), api.regression_suite(place, "v1"),
                                        api.agent_scorecard(place, "v1", "v2")])
    other = plan(place, candidate, target="SECRET_OTHER")
    entry = save(place, planned, other, note="  PRIVATE_REASON  ")
    assert entry == dict(id=entry["id"], createdAt=entry["createdAt"], kind="routing", metric="tokens",
                         target="PRIVATE_TARGET", paper=paper, proposal="PRIVATE_PROPOSAL", decision="keep", note="PRIVATE_REASON",
                         source=dict(**ref(planned), name="Refund", version="v1", example=False, outcome="fail", value=15),
                         candidate=dict(**ref(other), name="Refund", version="v2", example=False, outcome="pass", value=15))
    assert "SECRET_" not in json.dumps(entry)
    assert api.trace(place, source["id"]) == dict(source, revision=planned["revision"] + 1)
    assert api.trace(place, other["id"]) == other
    assert api.iterations(place) == [entry]
    assert api.iterations(place / "unrelated") == [] and not (place / "unrelated").exists()
    assert "PRIVATE_" not in json.dumps(api.traces(place))


@pytest.mark.parametrize("kind", ["memory", "routing", "data", "finetune", "rl"])
def test_extended_plan_never_leaks_into_examples(place, kind):
    source = label(place, api.import_trace(place, STREAM, "Refund", "v1"), use="train")
    planned = api.plan_trace_change(place, **ref(source), kind=kind, note="PRIVATE_PLAN", target="PRIVATE_TARGET")
    export = api.trace_training_data(place, "dpo", [ref(planned)])
    assert "PRIVATE_" not in Path(export["path"]).read_text()
    assert api.plan_trace_change(place, **ref(planned), kind="", note="") == dict(source, revision=source["revision"] + 2)


def test_invalid_options_leave_existing_plan_and_history_alone(place):
    source, candidate = pair(place)
    with pytest.raises(Problem, match="Plan"):
        save(place, source, candidate)
    active = plan(place, source)
    for options in [dict(metric="accuracy"), dict(metric=[]), dict(target=None), dict(target="a"*501),
                    dict(target="a\0b"), dict(paper_id=None), dict(paper_id="missing")]:
        with pytest.raises(Problem):
            plan(place, active, **options)
    for options in [dict(decision="deploy"), dict(decision=[]), dict(note=" "), dict(note="x"*2001), dict(note=None)]:
        with pytest.raises(Problem):
            save(place, active, candidate, **options)
    assert api.trace(place, active["id"]) == active
    assert api.iterations(place) == []


@pytest.mark.parametrize("changes", [dict(prompt="Different"), dict(expected="Different"), dict(use="none"), dict(actual="")])
def test_require_identical_verified_regression_cases(place, changes):
    source, candidate = pair(place, **changes)
    active = plan(place, source)
    other = label(place, api.import_trace(place, STREAM, "Another", "v3"))
    for bad in (candidate, active, other):
        with pytest.raises(Problem):
            save(place, active, bad)
    assert api.iterations(place) == []
    assert api.trace(place, source["id"]) == active


def test_sample_and_real_results_cannot_be_mixed(place):
    api.example_traces(place)
    source = api.trace(place, api.traces(place)[0]["id"])
    real = label(place, api.import_trace(place, STREAM, source["name"], "real"),
                 prompt=source["prompt"], expected=source["expected"], actual=source["actual"])
    with pytest.raises(Problem, match="sample"):
        save(place, plan(place, source), real)
    score = api.agent_scorecard(place, source["version"], "real")
    assert score["cases"] == 0
    assert next(r for r in score["rows"] if r["name"] == source["name"])["change"] == "changed"


@pytest.mark.parametrize("metric,left,right", [
    ("correctness", 0, 1), ("cost", 0, 0.02), ("latency", 10.1, None),
    ("tokens", 9, None), ("reliability", None, None),
])
def test_measures_respect_external_verdict_and_missing_values(place, metric, left, right):
    source, _ = pair(place)
    stamp = api.regression_suite(place, source["version"])["stamp"]
    for version, extra in [
        ("A", dict(verdict="fail", costUsd=0, inputTokens=9, outputTokens=0, durationMs=10.1)),
        ("B", dict(verdict="pass", costUsd=0.02, inputTokens=0)),
        ("C", dict(verdict="unknown")),
    ]:
        api.score_traces(place, "v1", version, stamp, [
            dict(id="Refund", response="pending", check=dict(id="refund@1", fingerprint="same-rule"), **extra)
        ])
    unknown, candidate, failed = api.traces(place)[:3]
    active = plan(place, failed, metric=metric)
    with pytest.raises(Problem, match="Verify"):
        save(place, active, unknown)
    entry = save(place, active, candidate)
    assert (entry["source"]["outcome"], entry["candidate"]["outcome"]) == ("fail", "pass")
    assert (entry["source"]["value"], entry["candidate"]["value"]) == (left, right)


def test_decision_consumes_exactly_one_plan_and_checks_both_revisions(place):
    source, candidate = pair(place)
    active = plan(place, source)
    with pytest.raises(Problem, match="changed"):
        save(place, source, candidate)
    updated = label(place, candidate, actual="pending")
    with pytest.raises(Problem, match="changed"):
        save(place, active, candidate)

    def record(decision):
        try:
            return save(place, active, updated, decision)
        except Problem as e:
            assert e.code == "not_ready"

    with ThreadPoolExecutor(max_workers=2) as pool:
        winners = [entry for entry in pool.map(record, ("keep", "revert")) if entry]
    assert len(winners) == 1
    assert api.iterations(place) == winners


def test_failure_closing_plan_rolls_back_insert(place, monkeypatch):
    source, candidate = pair(place)
    active = plan(place, source)

    def fail(db, trace):
        raise Problem("Write interrupted")

    monkeypatch.setattr(traces, "persist", fail)
    with pytest.raises(Problem, match="interrupted"):
        save(place, active, candidate)
    assert api.iterations(place) == []
    assert api.trace(place, active["id"]) == active


def test_history_preserves_simulation_origin_after_editing_response(place):
    source, _ = pair(place)
    active = api.plan_trace_change(place, **ref(source), kind="prompt", note="Ask for confirmation")
    stamp = api.regression_suite(place, "v1")["stamp"]
    answers = [dict(id="Refund", response="declined", promptTrial=True)]
    api.score_traces(place, "v1", "external", stamp, answers)
    assert "promptTrial" not in api.traces(place)[0]
    traces.score(place, "v1", "simulation", stamp, answers, simulation=True)
    candidate = label(place, api.traces(place)[0], actual="pending")
    assert "text-only prompt trial" in " ".join(candidate["notes"])
    entry = save(place, active, candidate)
    assert entry["candidate"]["promptTrial"] and "promptTrial" not in entry["source"]


@pytest.mark.parametrize("deleted", ["source", "candidate"])
def test_replan_and_deletion_are_scoped_to_the_selected_records(place, deleted):
    source, candidate = pair(place)
    first = save(place, plan(place, source), candidate, "revert")
    active = plan(place, api.trace(place, source["id"]))
    second = save(place, active, candidate, "revise")
    current = label(place, candidate, actual="another")
    assert api.iterations(place) == [second, first]
    assert api.delete_iteration(place, first["id"]) == {"removed": True}
    with pytest.raises(Problem):
        api.delete_iteration(place, first["id"])
    assert api.iterations(place) == [second]
    assert api.trace(place, current["id"]) == current
    with pytest.raises(Problem):
        api.remove_trace(place, **ref(candidate))
    assert api.iterations(place) == [second]
    api.remove_trace(place, **ref(api.trace(place, second[deleted]["id"])))
    assert api.iterations(place) == []
    assert len(api.traces(place)) == 1


def test_old_database_and_pre_metric_plan_upgrade_on_first_write(place):
    source, candidate = pair(place)
    active = plan(place, source)
    for key in ("changeMetric", "changePaper", "changeTarget"):
        active.pop(key)
    with sqlite3.connect(place / "eval/traces.sqlite3") as db:
        db.execute("DROP TABLE iterations")
        db.execute("UPDATE traces SET record=? WHERE id=?", (json.dumps(active), active["id"]))
    db.close()
    assert api.iterations(place) == []
    entry = save(place, active, candidate)
    assert entry["metric"] == "correctness" and entry["target"] == "" and entry["paper"] is None
    assert api.iterations(place) == [entry]
