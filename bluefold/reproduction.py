"""Retest one case, optionally with a paired change, outside the regression suite."""

import json
import uuid
from pathlib import Path

from . import platforms, replay, traces, workflow_runner
from .engine import Problem, tasks
from .engine.api import call
from .engine.files import digest, now

tasks.WORK["reproduction"] = __name__


def _packet(db, id, revision, workflow, with_change):
    platforms.require_training()
    source = replay.source_case(db, id, revision)
    if type(with_change) is not bool:
        raise Problem("Choose whether to test the saved change.")
    if with_change and not source.get("changeKind"):
        raise Problem("Save a change on this task before testing it.")
    runner = workflow_runner.configured(workflow)
    request = dict(name=runner.name, task=source["prompt"], calls=2 if with_change else 1,
                   instruction=source["changeNote"] if with_change else "")
    if with_change and "changeHarness" in source:
        request["patch"] = runner.review_patch(source["changeHarness"]["patch"])
    # Include the reference and previous result in the approval without sending them.
    stamp = digest([id, revision, runner.stamp, request, source["expected"], source["actual"],
                    source.get("verdict"), source.get("check"), source.get("state")])
    return dict(request, stamp=stamp), runner, source


@call
def reproduction_preview(project, id, revision, workflow, with_change=False):
    with traces.store(project) as db:
        return _packet(db, id, revision, workflow, with_change)[0]


@call
def run_reproduction(project, id, revision, workflow, stamp, approved, with_change=False):
    if approved is not True:
        raise Problem("Review the task and approve the workflow before starting.")
    packet = reproduction_preview(project, id, revision, workflow, with_change)
    if stamp != packet["stamp"]:
        raise Problem("The workflow or case changed. Preview the inputs again.", "not_ready")
    # A detached job gets references, never case text or results.
    args = dict(project=str(Path(project).absolute()), id=id, revision=revision, workflow=workflow,
                with_change=with_change, stamp=stamp)
    key = digest([args["project"], stamp])[:24]
    return tasks.begin("reproduction", {"source": id}, args, id="reproduction-" + key, total=packet["calls"], unit="calls")


def _observation(source, run, answer):
    actual = answer["response"]
    row = dict(id=uuid.uuid4().hex, reproductionId=run, actual=actual, status="ok",
               outcome=traces.outcome(source["expected"], actual), events=answer.get("steps", []),
               workflowSteps=bool(answer.get("steps")), toolCalls=answer["toolCalls"], toolErrors=answer["toolErrors"],
               **traces.stored_evidence(answer))
    for key in ("toolCallsReported", "toolErrorsReported"):
        if key in answer:
            row[key] = answer[key]
    if source.get("verdict") is not None and "verdict" not in row:
        row["verdict"] = "unknown"
    return row


def _failure(trace):
    return trace["outcome"] == "fail", trace.get("verdict") == "fail", bool(trace.get("capped"))


def _result(db, original, control, candidate):
    first = replay.comparison(db, original, control)
    if not first["comparable"]:
        status = "inconclusive"
    elif first["before"] != "fail":
        status = "passed" if first["after"] == "pass" else "new_failure"
    elif first["after"] == "pass":
        status = "not_reproduced"
    elif (_failure(original) != _failure(control)
          or original["outcome"] == "fail" and not first["sameAnswer"]
          or original.get("verdict") == "fail" and first.get("stateComparison") == "different"):
        status = "different_failure"
    else:
        status = "reproduced"
    result = dict(status=status, control=replay.observation(control), originalComparison=first)
    if candidate:
        second = replay.comparison(db, control, candidate, original=original)
        comparable = first["comparable"] and second["comparable"]
        if not comparable or status in ("different_failure", "not_reproduced", "new_failure"):
            effect = "inconclusive"
        elif second["before"] == second["after"]:
            effect = "still_fails" if second["after"] == "fail" else "still_passes"
        else:
            effect = "passed_retest" if second["after"] == "pass" else "regressed"
        result.update(candidate=replay.observation(candidate), changeComparison=second, effect=effect)
    return result


def work(task, project, id, revision, workflow, with_change, stamp):
    def reviewed(db):
        task.check()
        packet, runner, source = _packet(db, id, revision, workflow, with_change)
        if packet["stamp"] != stamp:
            raise Problem("The workflow or case changed. No results were saved.", "not_ready")
        return packet, runner, source

    run = uuid.uuid4().hex
    records = []
    for index in range(2 if with_change else 1):
        task.tell("Testing the saved change" if index else "Running without the change", done=index, at_once=True)
        with traces.store(project) as db:
            packet, runner, source = reviewed(db)
        answer = runner.run(packet["task"], packet["instruction"] if index else "", check=task.check,
                            patch=packet.get("patch") if index else None, include_coverage=True)
        records.append(_observation(source, run, answer))

    # A partial pair is never available for review. The original trace is left intact.
    with traces.store(project, writing=True) as db:
        packet, _, source = reviewed(db)
        result = _result(db, source, records[0], records[1] if with_change else None)
        if with_change:
            result["instruction"] = packet["instruction"]
            if "patch" in packet:
                result["patch"] = packet["patch"]
        summary = dict(id=run, createdAt=now(), revision=revision, paired=with_change, name=packet["name"],
                       status=result["status"], sample=source["example"])
        db.execute("INSERT INTO reproductions VALUES(?,?,?,?)", (run, id, json.dumps(summary), json.dumps(result)))
        task.check()
    task.tell(done=len(records), at_once=True)
    return dict(run=run)


@call
def reproduction_result(project, id, revision, run):
    if run != traces.field(run, 128, "a reproduction ID"):
        raise Problem("Choose the original reproduction ID.")
    with traces.store(project) as db:
        source = replay.source_case(db, id, revision)
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='reproductions'").fetchone():
            row = db.execute("SELECT summary, record FROM reproductions WHERE id=? AND source=?", (run, id)).fetchone()
            if row:
                summary = json.loads(row[0])
                result = json.loads(row[1])
                stale = summary["revision"] != source["revision"]
                if stale:
                    # The original is not duplicated. Never align cached indices to an edited trace.
                    result.pop("originalComparison", None)
                return dict(summary, **result, stale=stale)
        raise Problem("This reproduction is no longer available.", "not_found")


@call
def remove_reproduction(project, id, revision, run):
    if run != traces.field(run, 128, "a reproduction ID"):
        raise Problem("Choose the original reproduction ID.")
    if id != traces.field(id, 128, "a trace ID"):
        raise Problem("Choose the original trace ID.")
    with traces.store(project, writing=True) as db:
        traces.read(db, id, revision)
        if not db.execute("DELETE FROM reproductions WHERE id=? AND source=?", (run, id)).rowcount:
            raise Problem("This reproduction is no longer available.", "not_found")
    return {"removed": True}
