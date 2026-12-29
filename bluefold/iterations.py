"""A project-local record of decisions on matched regression cases."""

import json
import uuid

from . import (
    agent_metrics,
    decision_report,
    experiment_results,
    traces,
    verification,
    workflows,
)
from .agent_run import review_stamp
from .engine import Problem
from .engine.files import now


def _value(trace, metric, outcome):
    if metric == "correctness":
        return int(outcome == "pass")
    if metric == "latency":
        return trace.get("durationMs")
    if metric == "cost":
        return trace.get("costUsd")
    if metric == "tokens" and trace.get("inputTokens") is not None and trace.get("outputTokens") is not None:
        return trace["inputTokens"] + trace["outputTokens"]
    # Missing measurements stay unknown. One observation cannot establish repeatability.
    return None


def _side(trace, metric, require_check=False):
    outcome = agent_metrics.checked_outcome(trace, require_check)
    if outcome == "unknown":
        raise Problem("Verify both task results before recording a decision")
    # Keep a small allowlist. Never copy answers, event data, reviews or a candidate's plan.
    side = dict(id=trace["id"], revision=trace["revision"], name=trace["name"], version=trace["version"],
                example=trace["example"], outcome=outcome, value=_value(trace, metric, outcome))
    if trace.get("promptTrial"):
        side["promptTrial"] = True
        if trace.get("trialEdited"):
            side["trialEdited"] = True
    return side


def _snapshot(db, source, candidate, stamp, deadline_ms, budget_usd, require_checks):
    pairs, plan = traces.comparison(db, source["version"], candidate["version"], source["id"])
    context = decision_report.workflow_context(db, pairs, plan)
    _, _, cohorts = context
    report = decision_report.assessed_scorecard(pairs, plan, context, deadline_ms, budget_usd, require_checks)
    if stamp != report["stamp"]:
        raise Problem("The suite or scoring rules changed. Reload the comparison before deciding.", "not_ready")
    focus = next(row for row in pairs if row["name"] == source["name"])
    if focus["change"] == "unknown":
        raise Problem("Verify both task results under the selected scoring rules before recording a decision")
    # Save aggregates and a few links, never other case names, answers or task text.
    keys = ("cases", "excluded", "fixed", "regressed", "unknown", "limits", "goal", "checkGaps", "evidence", "efficiency",
            "evidenceGaps", "checkChanges", "replayCases")
    snapshot = {k: report[k] for k in keys if k in report}
    for side in ("before", "after"):
        snapshot[side] = {k: report[side][k] for k in (
            "pass", "withinBudget", "budgetUnknown", "tokensPerPass", "costPerPass", "p95Ms", "elapsedCount",
        )}
    if report["evidence"]["status"] == "review":
        matched = [p[side] for p in pairs for side in ("before", "after") if p[side]]
        matched.extend(t for group in cohorts.values() for t in group)
        snapshot["reviewStamp"] = review_stamp(matched, closing=source["id"])
    snapshot["regressions"] = [dict(id=p["after"]["id"], revision=p["after"]["revision"])
                               for p in pairs if p["change"] == "regressed"][:5]
    return snapshot


def record(project, id, revision, candidate_id, candidate_revision, decision, note,
           stamp=None, deadline_ms=None, budget_usd=None, require_checks=False):
    if decision not in ("keep", "revise", "revert"):
        raise Problem("Choose whether to keep, revise or revert the change")
    note = traces.field(note, 2000, "a reason for the decision", multiline=True)
    with traces.store(project, writing=True) as db:
        source = traces.read(db, id, revision)
        candidate = traces.read(db, candidate_id, candidate_revision)
        if not source.get("changeKind"):
            raise Problem("Plan a change on the original trace first")
        if source["use"] != "regression" or candidate["use"] != "regression":
            raise Problem("Use two regression traces")
        if source["version"] == candidate["version"]:
            raise Problem("Choose two different versions")
        if source["example"] != candidate["example"]:
            raise Problem("Compare sample traces only with other samples")
        if any(source[key] != candidate[key] for key in ("name", "prompt", "expected")):
            raise Problem("Choose the same case, input and expected answer in both versions")

        if candidate.get("trialSource") and candidate.get("trialEdited"):
            raise Problem("This trial was edited. Test the prompt again before deciding.")
        if candidate.get("trialSource") and (candidate["trialSource"] != id or candidate.get("trialRevision") != revision):
            raise Problem("This trial used a different plan. Test the current prompt again.")

        experiment_results.require_candidate(db, candidate)
        workflows.require_current(db, source, candidate)

        # Plans saved before metrics were introduced default to correctness.
        metric = source.get("changeMetric", "correctness")
        entry = dict(id=uuid.uuid4().hex, createdAt=now(), source=_side(source, metric),
                     candidate=_side(candidate, metric, require_check=source.get("verdict") is not None),
                     kind=source["changeKind"], proposal=source["changeNote"], metric=metric,
                     target=source.get("changeTarget", ""), paper=source.get("changePaper"), decision=decision, note=note)
        if source.get("changeReportId"):
            entry["reportId"] = source["changeReportId"]
        if reading := source.get("changeReading"):
            # Retain the method and baseline counts, not the other case names.
            entry["reading"] = {k: v for k, v in reading.items() if k not in ("protected", "baseline")}
        if source.get("changeHarness"):
            entry["harness"] = source["changeHarness"]
        if stamp is not None:
            entry["suite"] = _snapshot(db, source, candidate, stamp, deadline_ms, budget_usd, require_checks)
        elif "changeThreshold" in source or deadline_ms is not None or budget_usd is not None or require_checks is not False:
            raise Problem("Review the suite goal and scoring rules first. Save with the current scorecard stamp.")
        elif verification.compare(source, candidate).get("evidenceReason"):
            raise Problem("Verify both task results with comparable checks and fresh evidence before recording a decision")
        elif any(t.get("workflowAttempts", 1) > 1 for t in (source, candidate)):
            raise Problem("Review all attempts first. Save with the current scorecard stamp.")
        db.execute("INSERT INTO iterations(id,source,candidate,record) VALUES(?,?,?,?)",
                   (entry["id"], id, candidate_id, json.dumps(entry)))
        traces.clear_change(source)
        traces.persist(db, source)
        return entry


def listing(project):
    with traces.store(project) as db:
        # Viewing history must also work in an older read-only project.
        if db is None or not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='iterations'").fetchone():
            return []
        return [json.loads(row) for row, in db.execute("SELECT record FROM iterations ORDER BY rowid DESC")]


def remove(project, id):
    with traces.store(project, writing=True) as db:
        if db.execute("DELETE FROM iterations WHERE id=?", (id,)).rowcount != 1:
            raise Problem("This decision is no longer in the project", "not_found")
    return {"removed": True}
