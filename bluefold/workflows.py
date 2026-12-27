"""Run a user-configured test workflow against a frozen labelled suite."""

import uuid
from pathlib import Path

from . import platforms, traces, workflow_runner
from .engine import Problem, tasks
from .engine.api import call
from .engine.files import digest

tasks.WORK["workflow"] = __name__


@call
def workflows():
    platforms.require_training()
    return workflow_runner.workflows()


def _packet(db, id, revision, workflow, version):
    platforms.require_training()
    t = traces.read(db, id, revision)
    if t["use"] != "regression" or not t.get("changeKind"):
        raise Problem("Choose a regression case with a planned change.")
    version = traces.field(version, 32, "a new version")
    if db.execute("SELECT 1 FROM traces WHERE json_extract(summary,'$.version')=? LIMIT 1", (version,)).fetchone():
        raise Problem("That version already exists. Choose a new one.")
    cases = traces.regression(db, t["version"])
    if not 1 <= len(cases) <= 12 or any(row["example"] != t["example"] for row in cases.values()):
        raise Problem("Use a baseline of up to 12 cases. Keep samples separate from real cases.")
    runner = workflow_runner.configured(workflow)
    public = dict(name=runner.name, version=version, instruction=t["changeNote"],
                  inputs=[row["prompt"] for row in cases.values()], count=len(cases))
    stamp = digest([public, workflow, runner.stamp, id, revision, traces.suite_stamp(cases)])
    return dict(public, stamp=stamp), runner, cases


@call
def workflow_preview(project, id, revision, workflow, version):
    with traces.store(project) as db:
        return _packet(db, id, revision, workflow, version)[0]


@call
def run_workflow(project, id, revision, workflow, version, stamp, approved):
    if approved is not True:
        raise Problem("Review and approve the workflow before starting.")
    packet = workflow_preview(project, id, revision, workflow, version)
    if packet["stamp"] != stamp:
        raise Problem("The workflow or inputs changed. Review them again.", "not_ready")
    # Only references go to the worker. Never persist approved requests in a task log.
    args = dict(project=str(Path(project).absolute()), id=id, revision=revision, workflow=workflow,
                version=packet["version"], stamp=stamp)
    key = digest([args["project"], packet["version"]])
    return tasks.begin("workflow", {"source": id}, args, id="workflow-" + key[:24],
                       total=packet["count"], unit="cases")


def _save(db, old, answer, version, metadata):
    duration = answer["durationMs"]
    events = [dict(kind="agent", label="Workflow process", startMs=0, durationMs=duration, parent=None, status="ok")]
    # Aggregate tool counters have no order or timestamps. Do not synthesize spans.
    data = dict(source="bluefold", status="ok", events=events, inputTokens=None, outputTokens=None,
                notes=["Elapsed time includes process startup. Tool totals and usage come from the workflow."])
    data.update(traces._answer_evidence(answer))
    row = traces.make(data, old["name"], version, old["example"])
    actual = answer["response"]
    row.update(use="regression", prompt=old["prompt"], expected=old["expected"], actual=actual,
               outcome=traces.outcome(old["expected"], actual), toolCalls=answer["toolCalls"],
               toolErrors=answer["toolErrors"], **metadata)
    return traces.persist(db, row)


def work(task, project, id, revision, workflow, version, stamp):
    def verified(db):
        task.check()
        snapshot = _packet(db, id, revision, workflow, version)
        if snapshot[0]["stamp"] != stamp:
            raise Problem("The workflow or inputs changed. No results were saved.", "not_ready")
        return snapshot

    with traces.store(project) as db:
        packet, _, cases = verified(db)
    answers = []
    for i, prompt in enumerate(packet["inputs"]):
        task.tell("Running workflow", done=i, at_once=True)
        with traces.store(project) as db:
            _, runner, _ = verified(db)
        answers.append(runner.run(prompt, packet["instruction"], check=task.check))
    run = uuid.uuid4().hex
    with traces.store(project, writing=True) as db:
        verified(db)
        meta = dict(workflowId=run, workflowAttempt=1, workflowCases=len(cases),
                    workflowBaseline=traces.suite_stamp(cases), trialSource=id, trialRevision=revision)
        for old, answer in zip(cases.values(), answers, strict=True):
            _save(db, old, answer, version, meta)
        task.check()
    task.tell(done=len(answers), at_once=True)
    return dict(workflowId=run, scored=len(cases), version=version)


def require_current(db, source, candidate):
    rows = traces.regression(db, candidate["version"], summaries=True)
    if not any(t.get("workflowId") for t in rows.values()):
        return
    baseline = traces.regression(db, source["version"], summaries=True)
    if (not candidate.get("workflowId") or len(rows) != candidate["workflowCases"]
            or candidate["workflowBaseline"] != traces.suite_stamp(baseline)
            or any(t.get("workflowId") != candidate["workflowId"] for t in rows.values())):
        raise Problem("The workflow suite changed. Run it again before deciding.", "not_ready")
