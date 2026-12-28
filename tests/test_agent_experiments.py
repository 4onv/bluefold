"""One read snapshot for plans, runs, comparisons and decisions in an existing project."""

import json
import sqlite3
from contextlib import closing

import pytest

from bluefold import agent_experiments, agents, api, traces, workflow_runner, workflows
from bluefold.engine import tasks

from . import test_experiment_results as paired
from . import (
    test_iterations,
    test_optimization,
    test_refund_demo,
    test_reproduction,
    test_research_plans,
    test_workflows,
)
from .test_traces import ref

plan = paired.plan
sample = test_optimization.sample
report_id = test_research_plans.report_id
original = test_reproduction.original
planned = test_reproduction.planned
workflow_planned = test_workflows.planned


def listing(project):
    with traces.store(project) as db:
        if db is not None:
            db.execute("PRAGMA query_only=ON")
        rows = agent_experiments.entries(db)
        assert rows == agent_experiments.entries(db)
    assert len({t["id"] for t in rows}) == len(rows)
    assert "PRIVATE_" not in json.dumps(rows)
    for row in rows:
        assert row["workspace"] == "agent"
        assert row["id"].startswith(row["kind"] + ":")
        assert row["title"] and row["subtitle"] and row["detail"] and row["updatedAt"]
    return rows


def one(project, kind):
    result, = [r for r in listing(project) if r["kind"] == kind]
    return result


def test_open_older_project_without_migrating_or_reading_external_data(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("The index must never start a job, discover workflows or contact a provider.")

    for part, method in ((tasks, "begin"), (agents, "ask"), (workflow_runner, "configured")):
        monkeypatch.setattr(part, method, forbidden)
    assert not listing(tmp_path)
    assert not (tmp_path / "eval").exists()
    with closing(sqlite3.connect(":memory:")) as db:
        assert agent_experiments.entries(db) == []
    source, _ = test_iterations.pair(tmp_path)
    assert not listing(tmp_path)
    planned = api.plan_trace_change(tmp_path, **ref(source), kind="finetune", metric="tokens",
                                     note="PRIVATE_CHANGE", target="PRIVATE_TARGET")
    file = tmp_path / "eval/traces.sqlite3"
    with closing(sqlite3.connect(file)) as db, db:
        for table in ("iterations", "experiments", "reproductions"):
            db.execute("DROP TABLE " + table)
        db.execute("UPDATE traces SET record=json_remove(record,'$.changeUpdatedAt')")
    before = file.read_bytes()
    row, = listing(tmp_path)
    assert row["kind"] == "plan" and row["status"] == "planned" and row["metric"] == "tokens"
    assert row["updatedAt"] == planned["createdAt"] and row["subtitle"].startswith("Fine-tuning")
    assert row["ref"] == dict(traceId=planned["id"], revision=planned["revision"])
    assert file.read_bytes() == before


def test_research_plan_closes_into_a_private_historical_decision(place, report_id):
    source, candidate = test_iterations.pair(place)
    active = test_iterations.plan(place, source, report_id=report_id)
    row = one(place, "plan")
    assert "Research linked" in row["subtitle"] and report_id not in json.dumps(row)
    decision = test_iterations.save(place, active, candidate, note="PRIVATE_REASON")
    closed, = listing(place)
    assert closed["kind"] == "decision" and closed["status"] == "decided"
    assert closed["ref"]["decisionId"] == decision["id"]
    assert closed["ref"]["revision"] == active["revision"]
    assert "changed" not in closed["detail"] and report_id not in json.dumps(closed)
    test_iterations.plan(place, api.trace(place, active["id"]))
    assert "changed" in one(place, "decision")["detail"]
    assert one(place, "plan")["id"] != row["id"]
    api.delete_iteration(place, decision["id"])
    assert [t["kind"] for t in listing(place)] == ["plan"]


def test_harness_plan_never_copies_a_patch_or_instruction(tmp_path, sample):
    test_optimization.save(dict(sample, patch=dict(schema=1, op="append_instruction", value="PRIVATE_BODY")))
    row = one(tmp_path, "plan")
    assert "Harness" in row["subtitle"] and "append_instruction" not in json.dumps(row)


def test_pair_stays_one_row_and_cannot_reuse_a_changed_arm(tmp_path, plan):
    result = paired.run(tmp_path, plan)
    rows = listing(tmp_path)
    assert {row["kind"] for row in rows} == {"plan", "prompt"} and len(rows) == 2
    before = one(tmp_path, "prompt")
    assert before["status"] == "attention" and "1 regressed" in before["detail"]
    assert before["ref"]["experimentId"] == result["id"]
    paired.decide(tmp_path, plan, result["version"])
    closed = one(tmp_path, "prompt")
    assert closed["id"] == before["id"] and closed["status"] == "stale"
    assert closed["ref"]["experimentId"] == result["id"]
    assert one(tmp_path, "decision")["status"] == "decided"
    api.remove_trace(tmp_path, **ref(paired.trace(tmp_path, result["control"])))
    broken = one(tmp_path, "prompt")
    assert broken["status"] == "stale" and "experimentId" not in broken["ref"]
    assert len(listing(tmp_path)) == 2


def test_single_arm_trial_tracks_source_and_saved_candidate(tmp_path, plan):
    args = dict(project=tmp_path, **ref(plan), scope="suite")
    preview = api.prompt_preview(**args)
    api.run_prompt_trial(**args, version="attempt", stamp=preview["stamp"], preview=preview["message"], agent="selected")
    trial = one(tmp_path, "trial")
    candidate = paired.trace(tmp_path, "attempt")
    assert trial["status"] == "attention" and "Text only" in trial["detail"]
    assert trial["ref"] == dict(traceId=plan["id"], revision=plan["revision"], candidateId=candidate["id"], version="attempt")
    api.plan_trace_change(tmp_path, **ref(plan), kind="prompt", note="Edited")
    assert one(tmp_path, "trial")["status"] == "stale"
    api.remove_trace(tmp_path, **ref(api.trace(tmp_path, plan["id"])))
    orphan = one(tmp_path, "trial")
    assert orphan["status"] == "stale" and orphan["ref"]["candidateId"] == candidate["id"]


def test_repeated_workflow_checks_all_attempts_and_keeps_one_entry(tmp_path):
    source = test_refund_demo.sample(tmp_path)
    result = api.try_refund_fix(tmp_path, **ref(source), policy="retry")
    row = one(tmp_path, "workflow")
    assert row["status"] == "attention" and "repeated" in row["detail"]
    assert row["ref"]["version"] == result["version"]
    assert row["ref"]["candidateId"] == paired.trace(tmp_path, result["version"], "RF-018")["id"]
    api.remove_trace(tmp_path, **ref(paired.trace(tmp_path, result["version"] + " (3)", "RF-011")))
    stale = one(tmp_path, "workflow")
    assert stale["id"] == row["id"] and stale["status"] == "stale"


def test_single_workflow_read_from_saved_evidence_only(tmp_path, monkeypatch, workflow_planned):
    params = workflow_planned

    def answer(self, task, instruction, **kwargs):
        return dict(response="PRIVATE_RESULT", durationMs=2, toolCalls=0, toolErrors=0)

    monkeypatch.setattr(workflow_runner.Runner, "run", answer)
    preview = api.workflow_preview(**params)
    workflows.work(test_reproduction.Job(), **params, stamp=preview["stamp"])
    (tmp_path / "home/workflows.json").unlink()
    row = one(tmp_path, "workflow")
    assert row["status"] == "attention"
    assert row["ref"]["traceId"] == params["id"]
    api.remove_trace(tmp_path, **ref(paired.trace(tmp_path, "new", "RF-011")))
    assert one(tmp_path, "workflow")["status"] == "stale"


def test_retest_tracks_revision_and_never_exposes_state_or_runner(place, planned, monkeypatch):
    def missing_check(self, task, instruction, **kwargs):
        return dict(response="PRIVATE_RESULT", durationMs=1, toolCalls=0, toolErrors=0)

    run = test_reproduction.run_worker(planned, monkeypatch, missing_check)
    retest = one(place, "retest")
    assert retest["ref"]["reproductionId"] == run["id"] and retest["status"] == "attention"
    assert all(k not in json.dumps(retest) for k in ("SQLite", "instruction", "save@1", "fingerprint", "saved"))
    edited = api.plan_trace_change(**planned, kind="workflow", note="PRIVATE_OTHER")
    assert one(place, "retest")["status"] == "stale"
    api.remove_reproduction(place, **ref(edited), run=run["id"])
    assert len(listing(place)) == 1


def test_plan_identity_survives_edit_but_not_clear_and_reopen(place, monkeypatch):
    source, _ = test_iterations.pair(place)
    started = test_iterations.plan(place, source)
    before = one(place, "plan")
    assert before["id"] == f"plan:{source['id']}:{started['revision']}"
    monkeypatch.setattr(traces, "now", lambda: "2030-01-01T00:00:00+00:00")
    edited = api.plan_trace_change(place, **ref(started), kind="context", note="PRIVATE_EDIT")
    after = one(place, "plan")
    assert before["id"] == after["id"] and after["updatedAt"] == traces.now()
    assert after["ref"]["revision"] == edited["revision"]
    cleared = api.plan_trace_change(place, **ref(edited), kind="", note="")
    assert not listing(place)
    test_iterations.plan(place, cleared)
    assert one(place, "plan")["id"] != before["id"]


def test_prompt_pair_requires_the_frozen_baseline_even_on_an_unrelated_edit(tmp_path, plan):
    result = paired.run(tmp_path, plan, scope="case")
    active = one(tmp_path, "prompt")
    assert active["status"] == "review" and active["ref"]["experimentId"] == result["id"]
    other = paired.trace(tmp_path, "base", "B")
    api.plan_trace_change(tmp_path, **ref(other), kind="tools", note="PRIVATE_OTHER")
    historical = one(tmp_path, "prompt")
    assert historical["status"] == "stale" and historical["ref"] == active["ref"]
    assert not api.experiment_result(tmp_path, result["id"])["canVerify"]
