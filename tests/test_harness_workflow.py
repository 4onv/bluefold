"""A harness patch requires a trusted, opted-in adapter and an exact receipt on every call."""

import json
import os
import sys

import pytest

from bluefold import api, workflow_runner
from bluefold.engine import Problem, tasks

PATCH = dict(schema=1, op="limit_retries", value=1)
PROGRAM = """
import json, sys
request = json.load(sys.stdin)
assert set(request) == {"task", "instruction", "patch"}
patch = request["patch"]
assert patch["op"] == "limit_retries"
status = request["task"].partition("Lookup result: ")[2].partition(".")[0]
calls = 1 + patch["value"] if status == "unavailable" else 1
answer = dict(response="unknown" if status == "unavailable" else status,
              toolCalls=calls, toolErrors=calls if status == "unavailable" else 0, appliedPatch=patch)
if "reject-last" in sys.argv and "RF-018" in request["task"]:
    answer["appliedPatch"]["value"] = True
print(json.dumps(answer))
"""


def configure(path, enabled, *args):
    entry = dict(name="Refund", command=[sys.executable, "-I", "-c", PROGRAM, *args], harness=enabled)
    path.write_text(json.dumps({"test": entry}))


@pytest.fixture
def config(place):
    path = place / "home/workflows.json"
    configure(path, True)
    return path


@pytest.fixture
def planned(config, tmp_path):
    api.example_traces(tmp_path)
    t = next(t for t in api.traces(tmp_path) if t["version"] == "1.7" and t["name"] == "RF-018")
    args = dict(project=tmp_path, id=t["id"], revision=t["revision"], finding="retry", patch=PATCH,
                metric="correctness", threshold=100)
    preview = api.harness_optimization_preview(**args)
    saved = api.save_harness_optimization(**args, stamp=preview["stamp"])
    return dict(project=tmp_path, id=t["id"], revision=saved["revision"], workflow="test", version="candidate", attempts=2)


def test_requires_boolean_opt_in(config):
    runner = workflow_runner.configured("test")
    assert api.workflows() == [dict(id="test", name="Refund", harness=True)]
    configure(config, False)
    assert api.workflows() == [dict(id="test", name="Refund")]
    assert workflow_runner.configured("test").stamp != runner.stamp
    for flag in (None, 1, "true", {}):
        configure(config, flag)
        with pytest.raises(Problem):
            api.workflows()


@pytest.mark.skipif(os.name == "nt", reason="Local workflows use WSL 2")
def test_runner_validates_before_launch_and_keeps_plain_requests_plain(config, monkeypatch):
    calls = []

    def launch(command, payload, folder, check):
        request = json.loads(payload)
        calls.append(request)
        reply = {"response": "ok"}
        if "patch" in request:
            reply["appliedPatch"] = request["patch"]
        return json.dumps(reply).encode(), 1

    monkeypatch.setattr(workflow_runner, "_execute", launch)
    runner = workflow_runner.configured("test")
    runner.run("task", "instruction")
    with pytest.raises(Problem):
        runner.run("task", "instruction", patch=dict(PATCH, value=True))
    prompt = dict(schema=1, op="append_instruction", value='Private note\n"quoted"')
    result = runner.run("task", "instruction", patch=prompt)
    assert result["response"] == "ok" and not result["toolCallsReported"] and not result["toolErrorsReported"]
    zero = workflow_runner._validated(json.dumps(dict(response="ok", toolCalls=0, appliedPatch=prompt)).encode(), 1, patch=prompt)
    assert zero["toolCallsReported"] and not zero["toolErrorsReported"] and zero["toolCalls"] == 0
    configure(config, False)
    with pytest.raises(Problem, match="harness support"):
        workflow_runner.configured("test").run("task", "instruction", patch=prompt)
    assert calls == [dict(task="task", instruction="instruction"), dict(task="task", instruction="instruction", patch=prompt)]


@pytest.mark.parametrize("echo", [None, "private", {}, dict(PATCH, extra=1), dict(PATCH, schema=True),
                                  dict(PATCH, value=True), dict(PATCH, value=1.0), dict(PATCH, value=2)])
def test_only_the_exact_approved_patch_is_accepted(echo):
    raw = json.dumps(dict(response="private", appliedPatch=echo)).encode()
    with pytest.raises(Problem, match="appliedPatch") as error:
        workflow_runner._validated(raw, 1, patch=PATCH)
    assert "private" not in json.dumps(error.value.as_dict())
    with pytest.raises(Problem):
        workflow_runner._validated(raw, 1)  # No unsolicited receipt for an ordinary plan.


def test_old_previews_cannot_authorize_new_patch_or_disabled_adapter(planned, config, monkeypatch):
    monkeypatch.setattr(tasks, "begin", lambda *a, **kw: pytest.fail("Must not start"))
    preview = api.workflow_preview(**planned)
    configure(config, False)
    with pytest.raises(Problem, match="harness support"):
        api.run_workflow(**planned, stamp=preview["stamp"], approved=True)
    configure(config, True)
    args = dict(project=planned["project"], id=planned["id"], revision=planned["revision"], finding="retry",
                patch=dict(PATCH, value=0), metric="correctness", threshold=100)
    edited = api.harness_optimization_preview(**args)
    updated = api.save_harness_optimization(**args, stamp=edited["stamp"])
    with pytest.raises(Problem, match="changed"):
        api.run_workflow(**dict(planned, revision=updated["revision"]), stamp=preview["stamp"], approved=True)


@pytest.mark.skipif(os.name == "nt", reason="Local workflows use WSL 2")
@pytest.mark.parametrize("reject", [True, False])
def test_repeated_suite_requires_a_receipt_for_each_case(planned, config, reject):
    if reject:
        configure(config, True, "reject-last")
    packet = api.workflow_preview(**planned)
    assert packet["patch"] == PATCH and packet["count"] == 8
    job = api.run_workflow(**planned, stamp=packet["stamp"], approved=True)
    status = api.task(job["id"], wait=30)
    project = planned["project"]
    rows = [t for t in api.traces(project) if t.get("workflowId")]
    for path in tasks.place(job["id"]).iterdir():
        if path.is_file():
            data = path.read_bytes()
            assert b"limit_retries" not in data and b"RF-018" not in data
    if reject:
        assert status["state"] == "failed" and status["code"] == "agent_reply"
        assert not rows
        return
    assert status["state"] == "done" and status["result"]["scored"] == 16
    assert len(rows) == 16 and all(row["harnessApplied"] is True for row in rows)
    assert all(row["toolCallsReported"] and row["toolErrorsReported"] for row in rows)
    assert "limit_retries" not in json.dumps(rows)
    report = api.workflow_stability(project, "candidate")
    assert report["passAllK"] == 1 and report["metrics"]["toolCalls"] == 20
    score = api.agent_scorecard(project, "1.7", "candidate", plan_id=planned["id"])
    assert score["fixed"] == 2 and score["after"]["pass"] == 8
