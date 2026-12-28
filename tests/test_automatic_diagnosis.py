"""Opening Diagnose should be sufficient to get local, reviewable evidence."""

import json
import os
import sqlite3
from contextlib import closing

import pytest

from bluefold import api, automatic_diagnosis, traces, workflow_runner
from bluefold.engine import Problem, tasks

from . import test_reproduction as saved

original = saved.original


@pytest.fixture
def sample(place):
    api.example_traces(place)
    return {(t["name"], t["version"]): dict(project=place, id=t["id"], revision=t["revision"]) for t in api.traces(place)}


def test_local_evidence_links_a_positive_control_without_mutation(place, sample, monkeypatch):
    ref = sample["RF-018", "1.7"]
    file = place / "eval/traces.sqlite3"
    with closing(sqlite3.connect(file)) as db:
        db.execute("DROP TABLE reproductions")
    snapshot = file.read_bytes()
    monkeypatch.setattr(tasks, "begin", lambda *args: pytest.fail("Started an agent or job"))
    monkeypatch.setattr(workflow_runner, "configured", lambda *args: pytest.fail("Consulted a workflow"))
    assert api.diagnosis_groups(place, "1.7") == []
    groups = api.diagnosis_groups(place, "1.7", True)
    assert [g["code"] for g in groups] == ["reply_after_error", "answer_mismatch"]
    assert groups[0]["cases"] == [dict(id=ref["id"], revision=ref["revision"])]
    report = api.automatic_diagnosis(**ref)
    assert report == api.automatic_diagnosis(**ref)
    assert report["steps"] == [2, 3, 5] and report["action"] == "plan"
    assert report["peers"] == dict(checked=7, partial=False, matched=1, passed=1, failed=0,
                                   passingId=sample["RF-013", "1.7"]["id"], failingId=None)
    assert report["recorded"] == dict(id=sample["RF-018", "1.8"]["id"], sameAnswer=False,
                                      difference="First visible difference at step 6.")
    assert report["retests"]["status"] == "none" and "passing case" in report["nextCheck"]
    assert report["proposal"]["kind"] == "workflow"
    for secret in ("Refund", "RF-018", "settled", "HTTP 503", "Classify", "1.7", "1.8"):
        assert secret not in json.dumps([groups, report])
    assert file.read_bytes() == snapshot


def test_guard_review_against_changed_peers_and_source(sample):
    ref = sample["RF-018", "1.7"]
    report = api.automatic_diagnosis(**ref)
    api.remove_trace(**sample["RF-013", "1.7"])
    with pytest.raises(Problem, match="Diagnosis evidence changed"):
        api.plan_trace_change(**ref, **report["proposal"], diagnosis_stamp=report["stamp"])
    updated = api.automatic_diagnosis(**ref)
    assert updated["peers"]["matched"] == 0 and updated["stamp"] != report["stamp"]
    plan = api.plan_trace_change(**ref, **dict(updated["proposal"], note="PRIVATE reviewed"), diagnosis_stamp=updated["stamp"])
    assert plan["changeNote"] == "PRIVATE reviewed"
    with pytest.raises(Problem, match="trace changed"):
        api.automatic_diagnosis(**ref)
    new = dict(ref, revision=plan["revision"])
    current = api.automatic_diagnosis(**new)
    assert current["proposal"] is None and current["action"] == "reproduce"
    assert "PRIVATE" not in json.dumps(current)
    with pytest.raises(Problem, match="Diagnosis evidence changed"):
        api.plan_trace_change(**new, **report["proposal"], diagnosis_stamp=current["stamp"])


def test_recorded_comparison_is_part_of_review(sample):
    ref = sample["RF-018", "1.7"]
    before = api.automatic_diagnosis(**ref)
    api.remove_trace(**sample["RF-018", "1.8"])
    after = api.automatic_diagnosis(**ref)
    assert after["recorded"] is None and before["stamp"] != after["stamp"]


def test_bounded_windows_keep_all_counts_honest(place, sample, monkeypatch):
    monkeypatch.setattr(automatic_diagnosis, "_LIMIT", 1)
    ref = sample["RF-018", "1.7"]
    groups = api.diagnosis_groups(place, "1.7", True)
    assert len(groups) == 1 and groups[0]["cases"][0]["id"] == ref["id"]
    peers = api.automatic_diagnosis(**ref)["peers"]
    assert peers["partial"] and peers["checked"] == 1 and peers["matched"] == 0
    assert not peers["passingId"]


def test_exclude_unknown_training_total_only_and_different_origin_peers(place, sample):
    ref = sample["RF-018", "1.7"]
    with traces.store(place, writing=True) as db:
        peer = traces.read(db, sample["RF-013", "1.7"]["id"])
        for i, update in enumerate((
            dict(use="none"), dict(use="train"), dict(answerOnly=True), dict(promptTrial=True),
            dict(workflowId="aggregate"), dict(example=False), dict(trialEdited=True), dict(verdict="unknown"),
            dict(state={"source": "replay"}), dict(state={"source": "simulation"}), dict(verdict="pass"),
            dict(check={"kind": "state"}), dict(version="v20"),
        )):
            traces.persist(db, dict(peer, id=f"excluded{i}", name=f"other{i}", **update))
        traces.persist(db, dict(peer, name="another", id="also-failed", outcome="fail", actual="changed"))
    result = api.automatic_diagnosis(**ref)
    assert result["peers"] == dict(checked=8, partial=False, matched=2, passed=1, failed=1,
                                    passingId=peer["id"], failingId="also-failed")
    groups = api.diagnosis_groups(place, "1.7", True)
    assert len(groups[0]["cases"]) == 2 and groups[0]["cases"][0]["id"] == "also-failed"


def test_graded_case_without_regression_label_has_no_experiment(place, sample):
    ref = sample["RF-018", "1.7"]
    for use in ("train", "none"):
        with traces.store(place, writing=True) as db:
            t = traces.read(db, ref["id"])
            ref["revision"] = traces.persist(db, dict(t, use=use))["revision"]
        report = api.automatic_diagnosis(**ref)
        assert report["action"] == "inspect"
        assert report["peers"] is report["recorded"] is report["proposal"] is None


def test_no_optimism_from_changed_rule_reused_state_or_different_task(place):
    check = dict(id="PRIVATE_rule", kind="state", fingerprint="PRIVATE_v1")
    state = dict(source="live", fingerprint="PRIVATE_open", runId="PRIVATE_new")
    row = dict(id="PRIVATE_id", prompt="PRIVATE_q", expected="PRIVATE_a", response="PRIVATE_a",
               check=check, verdict="pass", state=state)
    base = dict(row, state=dict(state, fingerprint="PRIVATE_empty", runId="PRIVATE_old"), verdict="fail")
    key = api.import_agent_run(place, "before", [base])["focus"]
    ref = dict(project=place, id=key, revision=1)
    for i, update in enumerate((
        dict(check=dict(check, fingerprint="changed")), dict(prompt="changed"),
        dict(expected="changed", response="changed"), dict(simulated=True),
        dict(state=dict(state, source="replay")), dict(state=dict(state, runId="PRIVATE_old")),
        dict(state=base["state"]), dict(state=dict(state, fingerprint="PRIVATE_empty")), dict(verdict="unknown"),
    )):
        api.import_agent_run(place, f"other {i}", [dict(row, **update)])
    report = api.automatic_diagnosis(**ref)
    assert report["recorded"] is None and report["code"] == "state_check"
    assert report["comparisonGap"]["reason"] == "state_conflict"
    assert report["proposal"] is None and report["action"] == "inspect"
    assert "different verdicts" in report["nextCheck"]
    other = api.import_agent_run(place, "after", [row])["focus"]
    updated = api.automatic_diagnosis(**ref)
    assert updated["recorded"] == dict(id=other, difference=None, sameAnswer=True)
    assert updated["comparisonGap"] is None
    assert "PRIVATE" not in json.dumps(updated)
    assert updated["action"] == "plan" and updated["retests"]["count"] == 0


@pytest.mark.skipif(os.name == "nt", reason="Run external workflows in WSL 2")
def test_reproduction_changes_review_without_changing_the_grade(original):
    report = api.automatic_diagnosis(**original)
    saved.execute(original, False)
    with pytest.raises(Problem, match="Diagnosis evidence changed"):
        api.plan_trace_change(**original, **report["proposal"], diagnosis_stamp=report["stamp"])
    current = api.automatic_diagnosis(**original)
    assert current["retests"]["status"] == "reproduced" and current["action"] == "plan"
    change = dict(current["proposal"], note=saved.INSTRUCTION)
    plan = api.plan_trace_change(**original, **change, diagnosis_stamp=current["stamp"])
    ref = dict(original, revision=plan["revision"])
    assert api.automatic_diagnosis(**ref)["retests"]["status"] == "stale"
    run = saved.execute(ref, True)
    verified = api.automatic_diagnosis(**ref)
    assert verified["action"] == "verify" and verified["code"] == "state_check"
    assert verified["retests"]["stale"] == 1 and verified["retests"]["effect"] == "passed_retest"
    api.remove_reproduction(**ref, run=run["id"])
    assert api.automatic_diagnosis(**ref)["action"] == "reproduce"


def test_unavailable_cases_and_invalid_inputs(place):
    assert api.diagnosis_groups(place, "before") == []
    with pytest.raises(Problem, match="no longer"):
        api.automatic_diagnosis(place, "missing", 1)
    assert not (place / "eval").exists()
    with pytest.raises(Problem, match="sample"):
        api.diagnosis_groups(place, "before", 1)


def test_weaker_rule_is_an_exclusion_not_a_recorded_fix(place, original):
    row = json.loads(saved.SAMPLE.with_name("baseline.jsonl").read_text(encoding="utf-8"))
    row.pop("state")
    row.update(verdict="pass", check=dict(id="weaker", kind="reply", fingerprint="matches-string"))
    other = api.import_agent_run(place, "text-only check", [row])["focus"]
    report = api.automatic_diagnosis(**original)
    assert report["comparisonGap"] == dict(id=other, revision=1, reason="check_changed")
    assert report["recorded"] is report["proposal"] is None
    assert report["action"] == "inspect" and "same check ID" in report["nextCheck"]


def test_mixed_retests_hold_back_wider_verification(place, original, monkeypatch):
    row = dict(id="labelled", prompt="task", expected="ok", response="bad")
    key = api.import_agent_run(place, "text", [row])["focus"]
    plan = api.plan_trace_change(place, key, 1, "workflow", saved.INSTRUCTION)
    ref = dict(project=place, id=key, revision=plan["revision"])

    def run(control, candidate):
        def answer(self, task, instruction, **kwargs):
            return dict(response=candidate if instruction else control, durationMs=1, toolCalls=0, toolErrors=0)
        saved.run_worker(ref, monkeypatch, answer)
        return api.automatic_diagnosis(**ref)

    assert run("bad", "bad")["action"] == "improve"
    mixed = run("bad", "ok")
    assert mixed["retests"]["mixedEffects"] and mixed["action"] == "reproduce"
    mixed = run("ok", "ok")
    assert mixed["retests"]["status"] == "mixed" and mixed["action"] == "reproduce"
    assert mixed["proposal"] is None
