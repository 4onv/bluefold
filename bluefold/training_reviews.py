"""Local decisions on practice answers. Held-out verification is always a separate action."""

import json
import uuid

from . import traces
from .engine import Problem
from .engine.api import call
from .engine.files import now

_LABELS = {"advance": "Advance to held-out", "revise": "Revise", "keep_baseline": "Keep baseline"}


def _exists(db):
    return db is not None and db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='training_reviews'"
    ).fetchone()


def _comparison(project, candidate, baseline):
    from .training_comparison import training_comparison

    return training_comparison(project, candidate, baseline)


@call
def training_comparison(project, candidate, baseline=None):
    """Reopen an existing review only if it belongs to this exact pair of results."""
    result = _comparison(project, candidate, baseline)
    with traces.store(project) as db:
        saved = _exists(db) and db.execute("SELECT id FROM training_reviews WHERE stamp=?", (result["stamp"],)).fetchone()
        if saved:
            result["reviewId"] = saved[0]
    return result


@call
def record_training_review(project, candidate, stamp, decision, note="", baseline=None):
    """Bind a decision to a fresh local comparison. No weight changes or model calls."""
    if not isinstance(decision, str) or decision not in _LABELS:
        raise Problem("Choose advance, revise or keep_baseline.")
    note = traces.field(note, 2000, "a review note", optional=True, multiline=True)
    report = _comparison(project, candidate, baseline)
    if stamp != report["stamp"]:
        raise Problem("The practice evidence changed. Refresh the comparison before saving.", "not_ready")
    scores = report["practice"]
    if not scores["paired"]:
        raise Problem("Match at least one practice answer before saving a review.", "not_ready")
    if decision == "advance" and (not report["comparable"] or not scores["fixed"] or scores["regressed"]):
        raise Problem("Advancing needs complete comparable evidence with fixes and no regressions.", "not_ready")
    # Keep aggregates and setting differences. Never copy case IDs, questions or answers into the index.
    report.pop("cases")
    report.pop("followUp", None)
    with traces.store(project, writing=True) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS training_reviews (
            id TEXT PRIMARY KEY, stamp TEXT UNIQUE NOT NULL, record TEXT NOT NULL)""")
        prior = db.execute("SELECT id, record FROM training_reviews WHERE stamp=?", (stamp,)).fetchone()
        if prior:
            saved = json.loads(prior[1])
            if (decision, note) != (saved["decision"], saved["note"]):
                raise Problem("A review already exists for these results. Refresh to open it.", "not_ready")
            return dict(id=prior[0])
        key = uuid.uuid4().hex
        record = dict(id=key, created=now(), decision=decision, note=note, comparison=report)
        db.execute("INSERT INTO training_reviews VALUES(?,?,?)", (key, stamp, json.dumps(record)))
        return dict(id=key)


@call
def training_review(project, id):
    """Only a current comparison can supply live links to practice rows."""
    key = traces.field(id, 128, "a training review ID")
    with traces.store(project) as db:
        row = _exists(db) and db.execute("SELECT record FROM training_reviews WHERE id=?", (key,)).fetchone()
        if not row:
            raise Problem("This training review is no longer in the project.", "not_found")
        record = json.loads(row[0])
    report = record["comparison"]
    try:
        current = _comparison(project, report["candidate"], report["baseline"])
        stale = current["stamp"] != report["stamp"]
    except Problem:
        stale = True
    report["cases"] = [] if stale else current["cases"]
    # Only a fresh comparison can authorize another draft, even when the scores are unchanged.
    report.pop("followUp", None)
    if not stale and record["decision"] == "revise" and current.get("followUp"):
        report["followUp"] = current["followUp"]
    return dict(record, stale=stale)


def entries(db):
    """Index historical decisions without rescanning every run's answer files."""
    if not _exists(db):
        return
    for key, raw in db.execute("SELECT id,record FROM training_reviews ORDER BY rowid DESC"):
        record = json.loads(raw)
        report = record["comparison"]
        scores = report["practice"]
        before = report["baseline"] or "Base model"
        yield dict(id="training-review:" + key, workspace="training", kind="training_review",
                   title=f"{before} → {report['candidate']}", subtitle=_LABELS[record["decision"]],
                   status="decided", updatedAt=record["created"], ref=dict(reviewId=key),
                   detail=f"Practice at review · {scores['fixed']} fixed · {scores['regressed']} regressed · "
                          f"{scores['paired']}/{scores['total']} paired. Open to check current evidence.")
