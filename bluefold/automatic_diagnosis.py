"""Local, read-only failure triage. Keep grades distinct from possible explanations."""

import json

from . import replay, traces
from .agent_metrics import checked_outcome
from .diagnostic_retests import CHECK_GUIDANCE, summarize
from .diagnostic_signals import classify
from .engine import Problem
from .engine.api import call
from .engine.files import digest

_LIMIT = 100


@call
def diagnosis_groups(project, version, example=False):
    """Group the latest failures by the primary observation, never by a guessed cause."""
    version = traces.field(version, 40, "a version")
    if type(example) is not bool:
        raise Problem("Choose whether to inspect sample data")
    groups = {}
    with traces.store(project) as db:
        if db is not None:
            rows = db.execute("""SELECT record FROM traces
                WHERE json_extract(summary,'$.version')=? AND json_extract(summary,'$.example')=?
                AND (json_extract(summary,'$.outcome')='fail' OR json_extract(summary,'$.verdict')='fail')
                ORDER BY rowid DESC LIMIT ?""", (version, example, _LIMIT))
            for raw, in rows:
                trace = json.loads(raw)
                signal = classify(trace)
                group = groups.setdefault(signal["code"], dict(code=signal["code"], title=signal["title"], cases=[]))
                group["cases"].append(dict(id=trace["id"], revision=trace["revision"]))
    return sorted(groups.values(), key=lambda group: -len(group["cases"]))


def _runtime_peer(source, other):
    # An answer-only record and a workflow that reports totals cannot tell
    # us whether an error preceded the reply. Don't dilute the denominator.
    if other.get("answerOnly") or other.get("promptTrial") or other.get("trialEdited") or other.get("checkMissing"):
        return False
    if other.get("workflowId") and not other.get("workflowSteps"):
        return False
    if other.get("state", {}).get("source") in ("simulation", "replay"):
        return False
    if other.get("check", {}).get("kind") == "state" and not other.get("state"):
        return False
    # Two *different* tasks may use different check IDs. Only compare the
    # same kind of grading, and never infer that their rules were identical.
    if other.get("check", {}).get("kind") != source.get("check", {}).get("kind"):
        return False
    if (other.get("verdict") is None) != (source.get("verdict") is None):
        return False
    return checked_outcome(other) != "unknown"


def _peers(db, trace, pattern, revisions):
    if not pattern or not _runtime_peer(trace, trace):
        return None
    rows = db.execute("""SELECT summary FROM traces
        WHERE json_extract(summary,'$.use')='regression' AND json_extract(summary,'$.version')=?
        AND json_extract(summary,'$.example')=? AND id!=? ORDER BY rowid DESC""",
                      (trace["version"], trace["example"], trace["id"]))
    peers = dict(checked=0, partial=False, matched=0, passed=0, failed=0, passingId=None, failingId=None)
    for raw, in rows:
        item = json.loads(raw)
        if not _runtime_peer(trace, item):
            continue
        if peers["checked"] == _LIMIT:
            peers["partial"] = True
            break
        revisions.append((item["id"], item["revision"]))
        peers["checked"] += 1
        if pattern not in classify(traces.read(db, item["id"]))["signals"]:
            continue
        peers["matched"] += 1
        passed = checked_outcome(item) == "pass"
        peers["passed" if passed else "failed"] += 1
        key = "passingId" if passed else "failingId"
        if peers[key] is None:
            peers[key] = item["id"]
    return peers


def _difference(steps):
    index = steps["firstDifference"]
    if index is None:
        return None
    row = steps["rows"][index]
    if row["before"] is None:
        return f"The first visible difference is an extra step in the passing run (step {row['after'] + 1})."
    if row["after"] is None:
        return f"Step {row['before'] + 1} is the first difference. It is absent from the passing run."
    return f"First visible difference at step {row['before'] + 1}."


def _recorded_pass(db, trace, revisions):
    """A matching observation can guide inspection. It is never a fresh test."""
    if trace.get("trialEdited") or trace.get("promptTrial"):
        return None, None
    excluded = None
    rows = db.execute("""SELECT record FROM traces WHERE json_extract(summary,'$.use')='regression'
        AND json_extract(summary,'$.name')=? AND json_extract(summary,'$.version')!=?
        AND json_extract(summary,'$.example')=? AND json_extract(summary,'$.outcome')='pass'
        ORDER BY rowid DESC LIMIT 10""", (trace["name"], trace["version"], trace["example"]))
    for raw, in rows:
        item = json.loads(raw)
        if item.get("trialEdited") or item.get("promptTrial") or not replay._matches(trace, item):
            continue
        if checked_outcome(item) != "pass":
            continue
        result = replay.comparison(db, trace, item)
        if result["comparable"] and result["after"] == "pass":
            revisions.append((item["id"], item["revision"]))
            return dict(id=item["id"], sameAnswer=result["sameAnswer"], difference=_difference(result["steps"])), None
        if not excluded and result.get("evidenceReason"):
            excluded = dict(id=item["id"], revision=item["revision"], reason=result["evidenceReason"])
    return None, excluded


def _action(trace, report):
    if trace["use"] != "regression":
        return "inspect"
    tests = report["retests"]
    if tests["status"] in ("mixed", "not_reproduced", "different_failure", "inconclusive", "new_failure") or tests["mixedEffects"]:
        return "reproduce"
    if checked_outcome(trace) != "fail":
        return "inspect"
    if report["comparisonGap"] and not tests["count"]:
        return "inspect"
    if trace.get("changeKind"):
        if tests["status"] == "reproduced" and tests["effect"] == "passed_retest":
            return "verify"
        return "improve" if tests["effect"] == "still_fails" else "reproduce"
    return "plan" if report["proposal"] else "inspect"


def report_for(db, trace):
    """Use one database snapshot, also when revalidating a proposed change."""
    revisions = [(trace["id"], trace["revision"])]
    report = classify(trace)
    report.pop("signals")
    report.update(retests=summarize(db, trace), peers=None, recorded=None, comparisonGap=None)
    if trace["use"] == "regression" and checked_outcome(trace) == "fail":
        report["peers"] = _peers(db, trace, report["pattern"], revisions)
        report["recorded"], report["comparisonGap"] = _recorded_pass(db, trace, revisions)
        if gap := report["comparisonGap"]:
            report["nextCheck"] = CHECK_GUIDANCE[gap["reason"]]
        elif report["peers"] and report["peers"]["passingId"]:
            report["nextCheck"] = ("Compare the fallback in the passing case with the reply here. Which result justified each answer?"
                                   if report["pattern"] == "reply_after_error" else
                                   "Inspect how the passing case handled the same symptom before changing this step.")
    report["action"] = _action(trace, report)
    if report["action"] != "plan":
        report["proposal"] = None
    report["stamp"] = digest([revisions, report])
    return report


@call
def automatic_diagnosis(project, id, revision):
    """Explain the current record without running an agent or changing the project."""
    if traces.field(id, 128, "a trace ID") != id:
        raise Problem("Choose the original trace ID.")
    with traces.store(project) as db:
        return report_for(db, traces.read(db, id, revision))
