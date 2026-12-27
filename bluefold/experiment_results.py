"""Read the two saved arms by ID. Names and versions can be reused after deletion."""

import json

from . import traces
from .engine import Problem
from .repeats import judge


def _available(db):
    return db is not None and db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='experiments'").fetchone()


def listing(project, source):
    """Keep instruction text and answers out of the list view."""
    with traces.store(project) as db:
        if not _available(db):
            return []
        rows = db.execute("SELECT record FROM experiments WHERE source=? ORDER BY rowid DESC", (source,))
        return [dict({k: item[k] for k in ("id", "createdAt", "scope", "version", "agent", "model")}, effort=item.get("effort"))
                for item in (json.loads(row[0]) for row in rows)]


def _read(db, id):
    row = db.execute("SELECT record FROM experiments WHERE id=?", (id,)).fetchone() if _available(db) else None
    if not row:
        raise Problem("This experiment is no longer available.", "not_found")
    return json.loads(row[0])


def _arm(db, ref, record, arm):
    try:
        trace = traces.read(db, ref["id"], ref["revision"])
    except Problem as exc:
        raise Problem("An experiment answer changed or was deleted. Run a new comparison.", "not_ready") from exc
    if (trace.get("experimentId") != record["id"] or trace.get("experimentArm") != arm
            or trace.get("trialEdited") or trace["use"] != "regression"):
        raise Problem("The experiment answers no longer match the saved comparison.", "not_ready")
    return trace


def _rows(db, record):
    for refs in record["cases"]:
        before = _arm(db, refs["control"], record, "control")
        after = _arm(db, refs["candidate"], record, "candidate")
        if any(before[k] != after[k] for k in ("name", "prompt", "expected", "example")):
            raise Problem("The two answers no longer use the same case.", "not_ready")
        a, b = (judge(t["outcome"], t.get("verdict")) for t in (before, after))
        change = "unknown" if "unknown" in (a, b) else "same" if a == b else "fixed" if b == "pass" else "regressed"
        yield dict(name=before["name"], input=before["prompt"], expected=before["expected"], change=change,
                   control=dict(id=before["id"], answer=before["actual"], outcome=a),
                   candidate=dict(id=after["id"], answer=after["actual"], outcome=b))


def _current(db, record):
    baseline = traces.regression(db, record["baseline"], summaries=True)
    candidate_ids = {t["id"] for t in traces.regression(db, record["version"], summaries=True).values()}
    return (traces.suite_stamp(baseline) == record["stamp"] and
            candidate_ids == {refs["candidate"]["id"] for refs in record["cases"]})


def result(project, id):
    """A changed source invalidates verification but preserves the completed historical comparison."""
    with traces.store(project) as db:
        record = _read(db, id)
        rows = list(_rows(db, record))
        current = _current(db, record)
    details = {key: record[key] for key in (
        "id", "source", "agent", "model", "createdAt", "baseline", "control", "version", "current", "instruction", "scope"
    )}
    return dict(**details, effort=record.get("effort"), rows=rows, canVerify=current,
                controlPass=sum(r["control"]["outcome"] == "pass" for r in rows),
                candidatePass=sum(r["candidate"]["outcome"] == "pass" for r in rows),
                fixed=sum(r["change"] == "fixed" for r in rows), regressed=sum(r["change"] == "regressed" for r in rows))


def require_candidate(db, candidate):
    """Only a complete, unedited candidate can stand for the approved change."""
    if candidate.get("experimentArm") == "control":
        raise Problem("The control did not use the proposed instruction. Choose the candidate instead.")
    if not candidate.get("experimentId"):
        if any(t.get("experimentId") for t in traces.records(db, "regression", candidate["version"], summaries=True)):
            raise Problem("The experiment contains unrelated answers. Run a new comparison.", "not_ready")
        return
    record = _read(db, candidate["experimentId"])
    if not _current(db, record):
        raise Problem("The original or candidate suite changed. Run the experiment again before deciding.", "not_ready")
    ids = {row["candidate"]["id"] for row in _rows(db, record)}
    if candidate["id"] not in ids:
        raise Problem("The candidate suite changed. Run the experiment again before deciding.", "not_ready")
