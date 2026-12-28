"""Reproduction uses a fresh process and private observations outside the suite."""

import json
import os
import runpy
import sys
from pathlib import Path

import pytest

from bluefold import api, reproduction, traces, workflow_runner
from bluefold.engine import Problem, tasks

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
SAMPLE = EXAMPLES / "reproduce-save/workflow.py"
INSTRUCTION = "Commit before reply."


@pytest.fixture
def original(place):
    command = [sys.executable, "-I", str(SAMPLE)]
    config = dict(save=dict(name="SQLite", command=command))
    (place / "home/workflows.json").write_text(json.dumps(config))
    row = json.loads(SAMPLE.with_name("baseline.jsonl").read_text(encoding="utf-8"))
    key = api.import_agent_run(place, "original", [row])["focus"]
    return dict(project=place, id=key, revision=api.trace(place, key)["revision"])


@pytest.fixture
def planned(original):
    plan = api.plan_trace_change(**original, kind="workflow", note=INSTRUCTION, target="PRIVATE_TARGET")
    return dict(original, revision=plan["revision"])


def execute(ref, paired):
    params = dict(ref, workflow="save", with_change=paired)
    packet = api.reproduction_preview(**params)
    assert packet["calls"] == (2 if paired else 1)
    assert packet["instruction"] == (INSTRUCTION if paired else "")
    assert all(key not in packet for key in ("actual", "expected", "verdict", "check", "state"))
    task = api.run_reproduction(**params, approved=True, stamp=packet["stamp"])
    complete = api.task(task["id"], wait=30)
    assert complete["state"] == "done", complete
    assert complete["done"] == complete["total"] == packet["calls"]
    assert set(complete["result"]) == {"run"}
    logs = "\n".join(p.read_text() for p in tasks.place(task["id"]).iterdir() if p.is_file())
    for secret in (INSTRUCTION, packet["task"], '"saved"', "PRIVATE_TARGET", "Agent run", "save@1", "fingerprint"):
        assert secret not in logs
    return api.reproduction_result(**ref, run=complete["result"]["run"])


@pytest.mark.skipif(os.name == "nt", reason="Run external workflows in WSL 2")
def test_sqlite_control_and_paired_change_stay_out_of_regression(place, planned):
    suite = api.regression_suite(place, "original")
    source = api.trace(place, planned["id"])
    original_traces = api.traces(place)
    control, paired = execute(planned, False), execute(planned, True)
    assert control["id"] != paired["id"]
    assert paired["instruction"] == INSTRUCTION and "instruction" not in control
    assert "effect" not in control and "candidate" not in control
    for result in (control, paired):
        assert result["status"] == "reproduced" and result["sample"] and not result["stale"]
        assert result["control"]["verdict"] == "fail" and result["control"]["toolCalls"] == 1
        assert result["control"]["toolCallsReported"] and result["control"]["toolErrorsReported"]
        assert result["originalComparison"]["stateComparison"] == "same"
        assert result["originalComparison"]["steps"]["status"] == "unavailable"
        assert not any(secret in json.dumps(result) for secret in ("fingerprint", "runId", "PRIVATE_TARGET", "save@1"))
    assert paired["effect"] == "passed_retest" and paired["candidate"]["verdict"] == "pass"
    comparison = paired["changeComparison"]
    assert comparison["sameAnswer"] and comparison["checkComparison"] == "same"
    assert comparison["stateComparison"] == "different" and comparison["steps"]["firstDifference"] == 1
    assert comparison["steps"]["rows"][1]["change"] == "added"
    assert paired["candidate"]["events"][1]["label"] == "Write"
    assert api.traces(place) == original_traces and api.trace(place, planned["id"]) == source
    assert api.regression_suite(place, "original") == suite
    (place / "home/workflows.json").unlink()
    assert api.reproduction_result(**planned, run=paired["id"]) == paired
    history = api.replay_options(**planned)["history"]
    assert [r["id"] for r in history] == [paired["id"], control["id"]]
    assert all("control" not in r for r in history)

    # Reopening a saved run cannot accidentally attach it to a different case.
    new = api.import_agent_run(place, "other", [dict(id="other", prompt="Q", expected="A", response="B")])["focus"]
    for action in (api.reproduction_result, api.remove_reproduction):
        with pytest.raises(Problem, match="no longer available"):
            action(place, new, api.trace(place, new)["revision"], paired["id"])
    assert api.remove_reproduction(**planned, run=control["id"]) == {"removed": True}
    with pytest.raises(Problem, match="no longer available"):
        api.reproduction_result(**planned, run=control["id"])

    updated = api.plan_trace_change(**planned, kind="workflow", note="New plan.")
    with pytest.raises(Problem, match="changed"):
        api.remove_reproduction(**planned, run=paired["id"])
    current = dict(planned, revision=updated["revision"])
    old = api.reproduction_result(**current, run=paired["id"])
    assert old["stale"] and "originalComparison" not in old
    assert api.replay_options(**current)["history"][0]["stale"]
    api.remove_trace(**current)
    with traces.store(place) as db:
        assert db.execute("SELECT COUNT(*) FROM reproductions").fetchone() == (0,)


@pytest.mark.parametrize("invalid", [True, {}, [], "", None, 10**30])
def test_reproduction_ids_must_be_text(original, invalid):
    for action in (api.reproduction_result, api.remove_reproduction):
        with pytest.raises(Problem):
            action(**original, run=invalid)
        with pytest.raises(Problem):
            action(**dict(original, id=invalid), run="never")


def test_approval_binds_both_arms_case_and_workflow(place, original, monkeypatch):
    monkeypatch.setattr(tasks, "begin", lambda *a, **kw: pytest.fail("An unapproved request reached the worker"))
    params = dict(original, workflow="save")
    for mode in (True, "yes", 1):
        with pytest.raises(Problem):
            api.reproduction_preview(**params, with_change=mode)
    packet = api.reproduction_preview(**params)
    for approval in (1, False, "yes"):
        with pytest.raises(Problem, match="approve"):
            api.run_reproduction(**params, approved=approval, stamp=packet["stamp"])
    revision = api.plan_trace_change(**original, kind="workflow", note=INSTRUCTION)["revision"]
    with pytest.raises(Problem, match="changed"):
        api.run_reproduction(**params, approved=True, stamp=packet["stamp"])
    params.update(revision=revision, approved=True)
    stamp = api.reproduction_preview(place, original["id"], revision, "save", True)["stamp"]
    with pytest.raises(Problem, match="changed"):
        api.run_reproduction(**params, with_change=False, stamp=stamp)
    config = place / "home/workflows.json"
    changed = json.loads(config.read_text())
    changed["save"]["command"].append("--changed")
    config.write_text(json.dumps(changed))
    with pytest.raises(Problem, match="changed"):
        api.run_reproduction(**params, with_change=True, stamp=stamp)


class Job:
    def tell(self, *args, **kwargs):
        pass

    def check(self):
        pass


def run_worker(ref, monkeypatch, invoke):
    monkeypatch.setattr(workflow_runner.Runner, "run", invoke)
    params = dict(ref, workflow="save", with_change=True)
    stamp = api.reproduction_preview(**params)["stamp"]
    run = reproduction.work(Job(), **params, stamp=stamp)["run"]
    return api.reproduction_result(**ref, run=run)


@pytest.mark.parametrize("error", ["config", "cancel", "failed", "edited"])
def test_interrupted_or_changed_job_never_saves_a_partial_pair(place, planned, monkeypatch, error):
    calls = []

    def cancel(self):
        raise tasks.Cancelled

    def invoke(self, task, instruction, **kwargs):
        calls.append(instruction)
        if error == "config":
            file = place / "home/workflows.json"
            file.write_text(file.read_text().replace("SQLite", "Other"))
        elif error == "cancel":
            monkeypatch.setattr(Job, "check", cancel)
        elif instruction:
            if error == "failed":
                raise Problem("Unavailable")
            api.plan_trace_change(**planned, kind="workflow", note="Changed while running.")
        return dict(response="saved", durationMs=1, toolCalls=0, toolErrors=0)

    with pytest.raises((Problem, tasks.Cancelled)):
        run_worker(planned, monkeypatch, invoke)
    assert calls == (["", INSTRUCTION] if error in ("failed", "edited") else [""])
    with traces.store(place) as db:
        assert db.execute("SELECT COUNT(*) FROM reproductions").fetchone() == (0,)


@pytest.mark.parametrize(("issue", "reason"), [
    ("missing", "check_unknown"), ("weaker", "check_changed"), ("replay", "source_changed"),
    ("reuse", "state_reused"), ("conflict", "state_conflict"),
])
def test_apparent_fix_needs_comparable_fresh_evidence(planned, monkeypatch, issue, reason):
    sample = runpy.run_path(str(SAMPLE))["run"]
    control = sample("Save this run's item.", "")

    def invoke(self, task, instruction, **kwargs):
        result = sample(task, instruction) if instruction else control
        if instruction:
            if issue == "weaker":
                result["check"]["fingerprint"] = "reply_only"
            elif issue == "missing":
                result = dict(response="saved")
            elif issue == "replay":
                result["state"]["source"] = "replay"
            elif issue == "reuse":
                result["state"]["runId"] = control["state"]["runId"]
            else:
                result["state"]["fingerprint"] = control["state"]["fingerprint"]
        return workflow_runner._validated(json.dumps(result).encode(), 1, include_coverage=True)

    result = run_worker(planned, monkeypatch, invoke)
    assert result["status"] == "reproduced" and result["effect"] == "inconclusive"
    assert result["changeComparison"]["evidenceReason"] == reason


def test_a_different_failed_readback_cannot_confirm_the_original_failure(planned, monkeypatch):
    sample = runpy.run_path(str(SAMPLE))["run"]

    def invoke(self, task, instruction, **kwargs):
        answer = sample(task, instruction)
        if not instruction:
            answer["state"]["fingerprint"] = "different-value"
        return workflow_runner._validated(json.dumps(answer).encode(), 1)

    result = run_worker(planned, monkeypatch, invoke)
    assert result["status"] == "different_failure" and result["effect"] == "inconclusive"


@pytest.mark.parametrize("issue", ["missing", "replay", "different_rule"])
def test_two_new_grades_do_not_override_a_missing_or_incomparable_control(planned, monkeypatch, issue):
    sample = runpy.run_path(str(SAMPLE))["run"]

    def invoke(self, task, instruction, **kwargs):
        answer = sample(task, instruction)
        if issue == "different_rule":
            answer["check"]["fingerprint"] = "new-rule-on-both-arms"
        elif not instruction:
            if issue == "missing":
                answer = dict(response="saved")
            else:
                answer["state"]["source"] = "replay"
        return workflow_runner._validated(json.dumps(answer).encode(), 1)

    result = run_worker(planned, monkeypatch, invoke)
    assert result["status"] == result["effect"] == "inconclusive"
    assert not result["originalComparison"]["comparable"]


@pytest.mark.parametrize(("old", "control", "candidate", "status", "effect"), [
    ("b", "c", "a", "different_failure", "inconclusive"),
    ("b", "a", "a", "not_reproduced", "inconclusive"),
    ("b", "b", "b", "reproduced", "still_fails"),
    ("a", "b", "a", "new_failure", "inconclusive"),
    ("a", "a", "b", "passed", "regressed"),
    ("a", "a", "a", "passed", "still_passes"),
])
def test_retest_depends_on_the_control_outcome(place, original, monkeypatch, old, control, candidate, status, effect):
    key = api.import_agent_run(place, "text", [dict(id="t", prompt="Q", expected="a", response=old)])["focus"]
    plan = api.plan_trace_change(place, key, api.trace(place, key)["revision"], "workflow", INSTRUCTION)

    def invoke(self, task, instruction, **kwargs):
        return dict(response=candidate if instruction else control, durationMs=5, toolCalls=0, toolErrors=0)

    result = run_worker(dict(project=place, id=key, revision=plan["revision"]), monkeypatch, invoke)
    assert (result["status"], result["effect"]) == (status, effect)


def test_fresh_state_retest_needs_execution_ids_even_if_every_id_was_omitted(place, original, monkeypatch):
    row = json.loads(SAMPLE.with_name("baseline.jsonl").read_text(encoding="utf-8"))
    del row["state"]["runId"]
    key = api.import_agent_run(place, "no-ids", [row])["focus"]
    plan = api.plan_trace_change(place, key, api.trace(place, key)["revision"], "workflow", INSTRUCTION)

    def invoke(self, task, instruction, **kwargs):
        answer = runpy.run_path(str(SAMPLE))["run"](task, instruction)
        del answer["state"]["runId"]
        return workflow_runner._validated(json.dumps(answer).encode(), 1)

    result = run_worker(dict(project=place, id=key, revision=plan["revision"]), monkeypatch, invoke)
    assert result["status"] == result["effect"] == "inconclusive"
    assert result["originalComparison"]["evidenceReason"] == result["changeComparison"]["evidenceReason"] == "run_unconfirmed"


def test_repeated_source_is_checked_once_per_attempt(place, planned, monkeypatch):
    from bluefold import workflows

    sample = runpy.run_path(str(SAMPLE))["run"]

    def invoke(self, task, instruction, **kwargs):
        return workflow_runner._validated(json.dumps(sample(task, instruction)).encode(), 1)

    with traces.store(place, writing=True) as db:
        original = traces.read(db, planned["id"])
        rows = []
        for index in range(1, 4):
            meta = dict(workflowId="before", workflowAttempt=index, workflowAttempts=3, workflowCases=1,
                        workflowBaseline=traces.suite_stamp({original["name"]: original}),
                        trialSource=original["id"], trialRevision=original["revision"])
            rows.append(workflows._save(db, original, invoke(None, original["prompt"], ""), f"attempt-{index}", meta))
    a, b, c = rows
    assert api.replay_case(place, a["id"], a["revision"], b["id"], b["revision"])["comparison"]["comparable"]
    source = api.plan_trace_change(place, a["id"], a["revision"], "workflow", INSTRUCTION)
    params = dict(project=place, id=source["id"], revision=source["revision"])
    assert run_worker(params, monkeypatch, invoke)["effect"] == "passed_retest"
    api.remove_trace(place, c["id"], c["revision"])
    result = run_worker(params, monkeypatch, invoke)
    assert result["originalComparison"]["evidenceReason"] == "attempt_mismatch"
    assert result["effect"] == "inconclusive"
