"""A trusted adapter can supply step order without passing a raw execution log."""

import hashlib
import json
import os
import runpy
import sys
from pathlib import Path

import pytest

from bluefold import api, trace_review, traces, workflow_runner, workflows
from bluefold.engine import Problem

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
SAMPLE = EXAMPLES / "reproduce-save/workflow.py"
ROOT = dict(kind="agent", label="Agent run", status="ok")
FAILED = dict(kind="tool", label="Lookup", status="error", parent=0)
RETRY = dict(kind="tool", label="Tool 2", status="ok", parent=0)


def validated(steps, *, patch=None, **fields):
    payload = dict(response="PRIVATE_RESPONSE", steps=steps, **fields)
    if patch:
        payload["appliedPatch"] = patch
    return workflow_runner._validated(json.dumps(payload).encode(), 11, patch=patch)


def test_workflow_persists_only_the_reported_order_and_totals(place):
    steps = [ROOT, FAILED, RETRY, dict(kind="message", label="Agent reply", status="unknown", parent=2)]
    answer = validated(steps, toolErrors=1)
    old = dict(name="test", prompt="PRIVATE_INPUT", expected="ok", example=False)
    with traces.store(place, writing=True) as db:
        row = workflows._save(db, old, answer, "job", dict(workflowId="run"))
    trace = api.trace(place, row["id"])
    assert trace["workflowSteps"] and trace["steps"] == 4 and trace["durationMs"] == 11
    expected = [dict({"parent": None}, **step, startMs=None, durationMs=None) for step in steps]
    expected[2].update(alias="Tool 2", label="Tool call")
    assert trace["events"] == expected
    assert (trace["toolCalls"], trace["toolErrors"]) == (2, 1)
    assert "events" not in api.traces(place)[0]
    preview = trace_review.preview(trace)
    assert "PRIVATE" not in preview and "Tool 2" not in preview and "Lookup" not in preview


def test_recorded_steps_are_evidence_for_tool_totals_on_harness_runs():
    patch = dict(schema=1, op="limit_retries", value=1)
    for steps, calls, errors in [([ROOT], 0, 0), ([ROOT, FAILED], 1, 1), ([ROOT, FAILED, RETRY], 2, 1)]:
        answer = validated(steps, patch=patch)
        assert answer["toolCallsReported"] and answer["toolErrorsReported"]
        assert (answer["toolCalls"], answer["toolErrors"]) == (calls, errors)


def test_reproduction_distinguishes_missing_totals_from_actual_zeros():
    for fields, reported in [({}, (False, False)), (dict(toolCalls=0), (True, False)), (dict(steps=[ROOT]), (True, True))]:
        payload = json.dumps(dict(response="ok", **fields)).encode()
        legacy = workflow_runner._validated(payload, 1)
        assert "toolCallsReported" not in legacy and "toolErrorsReported" not in legacy
        answer = workflow_runner._validated(payload, 1, include_coverage=True)
        assert answer["toolCalls"] == answer["toolErrors"] == 0
        assert (answer["toolCallsReported"], answer["toolErrorsReported"]) == reported


def test_maximum_recorded_steps_and_aliases():
    steps = [dict(kind="model", status="ok", label=f"Model {i}", parent=None) for i in range(1, 201)]
    assert len(validated(steps)["steps"]) == 200


@pytest.mark.parametrize("steps", [
    None, False, {}, [], [None], [ROOT] * 201, [{}], [dict(kind="tool", status="unknown")],
    [dict(ROOT, extra="PRIVATE")], [dict(ROOT, status="ok", args=["PRIVATE"])], [dict(ROOT, startMs=0)],
    [dict(ROOT, label="PRIVATE_tool")], [dict(ROOT, label="Agent 0")], [dict(ROOT, label="Agent 201")],
    [dict(ROOT, label="Agent 1\n")], [dict(ROOT, label="Tool 1")], [dict(ROOT, label="Write")],
    [dict(ROOT, label=None)], [dict(ROOT, kind=[])], [dict(ROOT, kind="PRIVATE")],
    [dict(ROOT, status="success")], [dict(ROOT, status={})], [dict(ROOT, parent=0)],
    *([ROOT, dict(FAILED, parent=parent)] for parent in (1, -1, True, False, 0.0, "0", [], {})),
])
def test_bad_order_labels_and_nested_payloads_do_not_escape(steps):
    with pytest.raises(Problem) as error:
        validated(steps)
    assert error.value.code == "agent_reply"
    assert "PRIVATE" not in json.dumps(error.value.as_dict())


@pytest.mark.parametrize("fields", [
    dict(toolCalls=1), dict(toolCalls=3), dict(toolErrors=0), dict(toolErrors=2),
    dict(toolErrors=True), dict(toolCalls=2.0), dict(toolErrors=1.0),
])
def test_reported_totals_must_agree_with_steps(fields):
    with pytest.raises(Problem):
        validated([ROOT, FAILED, RETRY], **fields)


@pytest.mark.skipif(os.name == "nt", reason="Run external workflows in WSL 2")
def test_example_reproduces_the_original_sqlite_failure_then_inserts_a_write(place):
    record = runpy.run_path(str(EXAMPLES / "verified-save/run.py"))["attempt"](place / "old.db", write=False)
    config = dict(name="SQLite fixture", command=[sys.executable, "-I", str(SAMPLE)])
    (place / "home/workflows.json").write_text(json.dumps(dict(save=config)))
    runner = workflow_runner.configured("save")
    control = runner.run(record["prompt"], "")
    candidate = runner.run(record["prompt"], "Commit before reply.")
    assert record["response"] == control["response"] == candidate["response"] == "saved"
    assert record["verdict"] == control["verdict"] == "fail" and candidate["verdict"] == "pass"
    assert record["state"]["fingerprint"] == control["state"]["fingerprint"] == hashlib.sha256(b"old").hexdigest()
    assert candidate["state"]["fingerprint"] != control["state"]["fingerprint"]
    assert len({r["state"]["runId"] for r in (record, control, candidate)}) == 3
    assert traces._answer_evidence(record)["check"] == control["check"] == candidate["check"]
    assert [s["label"] for s in control["steps"]] == ["Agent run", "Read", "Message"]
    assert [s["label"] for s in candidate["steps"]] == ["Agent run", "Write", "Read", "Message"]
    assert "item-" not in json.dumps([control, candidate])
    for task, instruction in [("PRIVATE", ""), (record["prompt"], "PRIVATE")]:
        with pytest.raises(Problem, match="exited unsuccessfully") as error:
            runner.run(task, instruction)
        assert "PRIVATE" not in json.dumps(error.value.as_dict())
