import json
import sys
from pathlib import Path

import pytest

from bluefold import api, workflow_runner, workflows
from bluefold.engine import Problem, tasks


@pytest.fixture
def planned(tmp_path, monkeypatch):
    folder = tmp_path / "home"
    folder.mkdir(exist_ok=True)
    monkeypatch.setenv("BLUEFOLD_HOME", str(folder))
    example = Path(__file__).resolve().parents[1] / "examples/agent-eval/refund_workflow.py"
    (folder / "workflows.json").write_text(json.dumps({"refund": {"name": "Test", "command": [sys.executable, str(example)]}}))
    api.example_traces(tmp_path)
    t = next(t for t in api.traces(tmp_path) if t["version"] == "1.7" and t["name"] == "RF-018")
    plan = api.plan_trace_change(tmp_path, t["id"], t["revision"], "workflow", "Return unknown if unavailable.", target="PRIVATE")
    return dict(project=tmp_path, id=t["id"], revision=plan["revision"], workflow="refund", version="new")


def execute(params):
    preview = api.workflow_preview(**params)
    started = api.run_workflow(**params, stamp=preview["stamp"], approved=True)
    return api.task(started["id"], wait=30)


def test_real_workflow_task(planned):
    p = planned["project"]
    packet = api.workflow_preview(**planned)
    assert packet["count"] == 8 and "PRIVATE" not in json.dumps(packet)
    assert api.workflows() == [{"id": "refund", "name": "Test"}]
    job = execute(planned)
    assert job["state"] == "done", job
    assert job["result"]["scored"] == 8 and "RF-018" not in json.dumps(job)
    report = api.agent_scorecard(p, "1.7", "new", plan_id=planned["id"])
    assert report["after"]["pass"] == 8 and report["fixed"] == 2
    assert report["after"]["p95Ms"] > 0 and report["after"]["tokensPerPass"] is None
    t = report["rows"][-1]["after"]
    assert t["workflowId"] == job["result"]["workflowId"] and t["toolErrors"] == t["toolCalls"] == 1
    with pytest.raises(Problem, match="read-only"):
        api.label_trace(p, t["id"], t["revision"], "task", "expected", "actual", "regression")
    with pytest.raises(Problem, match="already exists"):
        api.workflow_preview(**planned)
    first = report["rows"][0]["after"]
    api.remove_trace(p, first["id"], first["revision"])
    with pytest.raises(Problem, match="suite changed"):
        api.record_iteration(p, planned["id"], planned["revision"], t["id"], t["revision"], "keep", "Checked")


@pytest.mark.parametrize("change", ["workflow", "config", "version", "approval", "revision", "stamp"])
def test_stale_or_unapproved_cannot_start(planned, change, monkeypatch):
    monkeypatch.setattr(tasks, "begin", lambda *a, **kw: pytest.fail("Must not start"))
    packet = api.workflow_preview(**planned)
    params = dict(planned, approved=True, stamp=packet["stamp"])
    if change == "config":
        file = planned["project"] / "home/workflows.json"
        file.write_text(file.read_text().replace("Test", "Changed"))
    elif change == "approval":
        params["approved"] = 1
    else:
        params[change] = "wrong"
    with pytest.raises(Problem):
        api.run_workflow(**params)


@pytest.mark.parametrize("error", ["failure", "cancel", "edit"])
def test_no_partial_commit(planned, monkeypatch, error):
    class Job:
        def check(self):
            if error == "cancel" and calls:
                raise tasks.Cancelled

        def tell(self, *args, **kwargs):
            pass

    calls = []

    def invoke(self, task, instruction, **kw):
        calls.append(task)
        if error == "edit":
            api.remove_trace(planned["project"], planned["id"], planned["revision"])
        elif error == "failure" and len(calls) == 2:
            raise Problem("Unavailable")
        return dict(response="test", durationMs=10, toolCalls=1, toolErrors=0)

    monkeypatch.setattr(workflow_runner.Runner, "run", invoke)
    packet = api.workflow_preview(**planned)
    with pytest.raises((Problem, tasks.Cancelled)):
        workflows.work(Job(), **planned, stamp=packet["stamp"])
    assert len(calls) == (2 if error == "failure" else 1)
    assert not any(t.get("workflowId") for t in api.traces(planned["project"]))
