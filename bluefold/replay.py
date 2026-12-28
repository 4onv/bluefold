"""Read-only comparisons of recorded cases. Playback never invokes a workflow."""

import json

from . import agent_metrics, replay_steps, traces, verification, workflows
from .engine import Problem
from .engine.api import call


def source_case(db, id, revision):
    if traces.field(id, 128, "a trace ID") != id:
        raise Problem("Choose the original trace ID.")
    trace = traces.read(db, id, revision)
    if trace["use"] != "regression" or not trace["prompt"] or not trace["expected"]:
        raise Problem("Label the task with an input and reference answer in Regression first.")
    return trace


def _matches(source, other):
    return all(source[key] == other[key] for key in ("name", "prompt", "expected", "example"))


@call
def replay_options(project, id, revision):
    """Only list other versions of the exact same task and this trace's local runs."""
    with traces.store(project) as db:
        source = source_case(db, id, revision)
        matches, history, excluded = [], [], 0
        rows = db.execute("""SELECT summary, json_extract(record,'$.prompt'), json_extract(record,'$.expected')
                             FROM traces WHERE json_extract(summary,'$.use')='regression'
                             AND json_extract(summary,'$.name')=? AND id!=? ORDER BY rowid DESC""", (source["name"], id))
        for raw, prompt, expected in rows:
            item = json.loads(raw)
            if not _matches(source, dict(item, prompt=prompt, expected=expected)):
                excluded += 1
                continue
            matches.append({key: item[key] for key in ("id", "revision", "version")})
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='reproductions'").fetchone():
            for row, in db.execute("SELECT summary FROM reproductions WHERE source=? ORDER BY rowid DESC", (id,)):
                item = json.loads(row)
                history.append(dict(item, stale=item["revision"] != revision))
        return dict(matches=matches, excluded=excluded, history=history)


def _related(db, trace):
    if trace.get("workflowAttempts", 1) <= 1:
        return []
    try:
        workflows._cohort(db, trace)
    except Problem:
        # An incomplete group must remain inconclusive in verification.compare.
        return []
    return [t for t in traces.records(db, "regression", summaries=True)
            if t.get("workflowId") == trace["workflowId"] and t["name"] == trace["name"]]


def observation(t):
    """Only expose the recorded answer, visible events and basic measurements."""
    public = traces.public_evidence(t)
    fields = ("actual", "answerOnly", "promptTrial", "status", "events", "durationMs", "toolCalls", "toolErrors", "toolCallsReported",
              "toolErrorsReported", "inputTokens", "outputTokens", "costUsd", "verdict", "checkKind", "stateSource")
    return {k: public[k] for k in fields if k in public}


def comparison(db, before, after, *, original=None):
    """Keep outcomes separate from observable step differences and check identity."""
    related = [*_related(db, before), *_related(db, after)]
    if original:
        related.extend([original, *_related(db, original)])
    # Both selections can come from one job. Count each stored execution
    # once while retaining distinct executions with a reused state.runId.
    unique = {record["id"]: record for record in related}
    evidence = verification.compare(before, after, list(unique.values()))
    # Recorded pairs may omit execution IDs. A fresh state retest needs a
    # distinct execution for every observation, even if all IDs are absent.
    if after.get("reproductionId") and after.get("state") and not after["state"].get("runId") and not evidence["evidenceReason"]:
        evidence["evidenceReason"] = "run_unconfirmed"
    if not evidence.get("evidenceReason") and bool(before.get("promptTrial")) != bool(after.get("promptTrial")):
        evidence["evidenceReason"] = "simulation"
    a = agent_metrics.checked_outcome(before)
    b = agent_metrics.checked_outcome(after, before.get("verdict") is not None)
    comparable = not evidence.get("evidenceReason") and "unknown" not in (a, b)
    return dict(before=a, after=b, comparable=comparable, sameAnswer=before["actual"] == after["actual"],
                steps=replay_steps.compare(before, after), **evidence)


@call
def replay_case(project, id, revision, other_id, other_revision):
    with traces.store(project) as db:
        source = source_case(db, id, revision)
        other = source_case(db, other_id, other_revision)
        if other["version"] == source["version"] or not _matches(source, other):
            raise Problem("Select another version of the same task, input, reference and origin.")
        return dict(other=observation(other), comparison=comparison(db, source, other))
