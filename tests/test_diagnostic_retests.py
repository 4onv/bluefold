"""Diagnostic summaries use fresh controls and disclose neither inputs nor runner output."""

import json
import os
import runpy
import sqlite3
from contextlib import closing

import pytest

from bluefold import api, diagnostic_retests, replay_steps, traces, workflow_runner

from . import test_reproduction as saved

original = saved.original
planned = saved.planned


def report(ref):
    with traces.store(ref["project"]) as db:
        db.execute("PRAGMA query_only=ON")
        return diagnostic_retests.summarize(db, traces.read(db, ref["id"], ref["revision"]))


def test_no_history_in_older_projects():
    with closing(sqlite3.connect(":memory:")) as db:
        result = diagnostic_retests.summarize(db, {})
        assert result["status"] == "none" and result["count"] == result["stale"] == 0
        assert not db.execute("SELECT * FROM sqlite_master").fetchall()


@pytest.mark.skipif(os.name == "nt", reason="Run external workflows in WSL 2")
def test_real_pair_revision_and_latest_control(place, planned):
    assert report(planned)["status"] == "none"
    pair = saved.execute(planned, True)
    run = report(planned)
    assert run["status"] == "reproduced" and run["effect"] == "passed_retest"
    assert run["latestId"] == run["pairId"] == pair["id"]
    assert "reply stayed the same while the recorded state changed" in run["detail"]
    assert "step 2 (added)" in run["difference"] and "regression suite" in run["nextCheck"]
    assert run["count"] == run["total"] == 1 and run["stale"] == 0
    for private in ("SQLite", "save@1", "Agent run", "Read", "Write", "PRIVATE_TARGET", "saved", "fingerprint", saved.INSTRUCTION):
        assert private not in json.dumps(run)

    control = saved.execute(planned, False)
    (place / "home/workflows.json").unlink()
    run = report(planned)
    assert run["latestId"] == control["id"] and run["difference"] is None
    assert run["effect"] == "passed_retest" and run["pairId"] == pair["id"]
    assert run["count"] == 2 and not run["mixedEffects"]
    changed = api.plan_trace_change(**planned, kind="workflow", note="A different change.")
    stale = report(dict(planned, revision=changed["revision"]))
    assert stale["status"] == "stale" and stale["count"] == stale["total"] == 0 and stale["stale"] == 2
    assert all(stale[key] is None for key in ("latestId", "pairId", "effect", "difference"))


def text_case(place, actual):
    key = api.import_agent_run(place, "text", [dict(id="t", prompt="Q", expected="a", response=actual)])["focus"]
    plan = api.plan_trace_change(place, key, api.trace(place, key)["revision"], "workflow", saved.INSTRUCTION)
    return dict(project=place, id=key, revision=plan["revision"])


def pair(ref, monkeypatch, control, changed):
    def invoke(self, task, instruction, **kwargs):
        return dict(response=changed if instruction else control, durationMs=5, toolCalls=0, toolErrors=0)
    return saved.run_worker(ref, monkeypatch, invoke)


def test_mixed_controls_and_effects_block_a_single_positive_pair(place, planned, monkeypatch):
    ref = text_case(place, "b")
    pair(ref, monkeypatch, "b", "b")
    assert report(ref)["effect"] == "still_fails"
    pair(ref, monkeypatch, "b", "a")
    mixed = report(ref)
    assert mixed["status"] == "reproduced" and mixed["mixedEffects"]
    assert mixed["effect"] == "passed_retest" and "Repeat both" in mixed["nextCheck"]
    pair(ref, monkeypatch, "a", "a")
    current = pair(ref, monkeypatch, "b", "a")
    mixed = report(ref)
    assert mixed["latestId"] == current["id"] and mixed["effect"] == "passed_retest"
    assert mixed["status"] == "mixed" and "without the change" in mixed["nextCheck"]
    assert "3 controls reproduced" in mixed["detail"] and "1 control passed" in mixed["detail"]
    assert report(planned)["status"] == "none"  # another case in this database


@pytest.mark.parametrize(("old", "control", "changed", "status", "effect"), [
    ("b", "a", "a", "not_reproduced", "inconclusive"),
    ("b", "c", "a", "different_failure", "inconclusive"),
    ("a", "b", "a", "new_failure", "inconclusive"),
    ("a", "a", "a", "passed", "still_passes"),
    ("a", "a", "b", "passed", "regressed"),
])
def test_control_and_effect_are_distinct(place, original, monkeypatch, old, control, changed, status, effect):
    ref = text_case(place, old)
    pair(ref, monkeypatch, control, changed)
    run = report(ref)
    assert (run["status"], run["effect"]) == (status, effect)
    assert "regression suite" not in run["nextCheck"]


def test_missing_external_check_does_not_reproduce_a_state_failure(planned, monkeypatch):
    pair(planned, monkeypatch, "saved", "saved")
    run = report(planned)
    assert run["status"] == run["effect"] == "inconclusive"
    assert "check ID" in run["nextCheck"]


def test_a_changed_check_blocks_an_apparent_fix(planned, monkeypatch):
    sample = runpy.run_path(str(saved.SAMPLE))["run"]

    def invoke(self, task, instruction, **kwargs):
        answer = sample(task, instruction)
        if instruction:
            answer["check"]["fingerprint"] = "PRIVATE_NEW_CHECK"
        return workflow_runner._validated(json.dumps(answer).encode(), 1, include_coverage=True)

    saved.run_worker(planned, monkeypatch, invoke)
    run = report(planned)
    assert run["status"] == "reproduced" and run["effect"] == "inconclusive"
    assert "same check ID" in run["nextCheck"] and "PRIVATE_NEW_CHECK" not in json.dumps(run)
    assert "state changed" not in run["detail"]


def test_window_only_limits_current_revision(place, original, monkeypatch):
    monkeypatch.setattr(diagnostic_retests, "_LIMIT", 2)
    old = text_case(place, "b")
    pair(old, monkeypatch, "b", "a")
    edited = api.plan_trace_change(**old, kind="tools", note="New experiment")
    ref = dict(old, revision=edited["revision"])
    excluded = pair(ref, monkeypatch, "a", "a")
    pair(ref, monkeypatch, "b", "b")
    latest = pair(ref, monkeypatch, "b", "b")
    run = report(ref)
    assert run["count"] == 2 and run["total"] == 3 and run["stale"] == 1
    assert run["status"] == "reproduced" and run["effect"] == "still_fails" and not run["mixedEffects"]
    assert "Latest 2 of 3" in run["detail"] and excluded["id"] not in json.dumps(run)
    api.remove_reproduction(**ref, run=latest["id"])
    assert report(ref)["status"] == "mixed"


@pytest.mark.parametrize(("later", "expected"), [([], "omitting step 2"), (["private"], "step 2 (label)")])
def test_step_difference_exposes_position_only(later, expected):
    def record(labels):
        return dict(events=[dict(kind="tool", label=label, status="ok") for label in ["start", *labels, "end"]])
    steps = replay_steps.compare(record(["secret"]), record(later))
    text = diagnostic_retests._difference(dict(originalComparison=dict(steps=steps)))
    assert expected in text and "private" not in text and "secret" not in text
