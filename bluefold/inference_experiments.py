"""Compare recorded measurements under the same task and evidence rules as Verify."""

import json
import math
import uuid
from collections import defaultdict

from . import decision_report, traces
from .engine import Problem
from .engine.api import call
from .engine.files import digest, now


def _versions(db):
    versions = {}
    for row in traces.records(db, "regression", summaries=True):
        name = row["version"]
        info = versions.setdefault(name, dict(version=name, cases=0, sample=row["example"], trial=False, mixed=False))
        info["cases"] += 1
        info["trial"] |= bool(row.get("promptTrial") or row.get("experimentId") or row.get("trialEdited"))
        info["mixed"] |= info["sample"] != row["example"]
    return versions


@call
def inference_versions(project):
    """Return version names and counts only, in insertion order."""
    with traces.store(project) as db:
        return list(_versions(db).values())


def _signatures(db):
    """Check the registry in one scan, even if many comparisons reuse one baseline."""
    revisions = defaultdict(list)
    workflow_versions = defaultdict(set)
    for row in traces.records(db, "regression", summaries=True):
        version = row["version"]
        revisions[version].append((row["id"], row["revision"]))
        if row.get("workflowAttempts", 1) > 1:
            workflow_versions[row["workflowId"]].add(version)
    stamps = {version: digest(rows) for version, rows in revisions.items()}
    # Repeated workflows use *all* attempts. A sibling edit or deletion must
    # invalidate the saved comparison even when the selected attempt is intact.
    related = defaultdict(list)
    for names in workflow_versions.values():
        group = digest(sorted(stamps[v] for v in names))
        for name in names:
            related[name].append(group)
    return {version: digest([stamp, sorted(related[version])]) for version, stamp in stamps.items()}


def _stamp(signatures, before, after):
    return digest([before, signatures.get(before), after, signatures.get(after)])


def _side(stats, records):
    count = len(records)
    times = sorted(r["generationMs"] for r in records if r.get("generationMs") is not None)
    return dict(count=count, passed=stats["pass"], failed=stats["fail"], unverified=stats["unverified"],
                elapsedCount=stats["elapsedCount"], p95Ms=stats["p95Ms"] if stats["elapsedCount"] == count else None,
                generationCount=len(times), generationP95Ms=times[math.ceil(.95 * count) - 1] if count and len(times) == count else None,
                tokenCount=stats["tokenCount"], tokensPerPass=stats["tokensPerPass"], totalTokens=stats["totalTokens"],
                costCount=stats["costCount"], costPerPass=stats["costPerPass"], totalCostUsd=stats["totalCostUsd"])


def _case_links(pairs):
    """Resolve live links on demand. Do not persist case names or task identifiers."""
    rows = []
    for pair in pairs:
        if pair["change"] == "same" and pair["after"]["checked"] == "pass":
            continue
        row = pair["after"] or pair["before"]
        status = "failed" if pair["change"] == "same" else pair["change"]
        rows.append(dict(name=pair["name"], id=row["id"], change=status, reason=pair.get("evidenceReason")))
    order = ("regressed", "failed", "unknown", "changed", "missing", "fixed")
    return sorted(rows, key=lambda row: order.index(row["change"]))


def _preview(db, before, after):
    before = traces.field(before, 40, "a baseline")
    after = traces.field(after, 40, "a candidate")
    versions = _versions(db)
    if before not in versions or after not in versions:
        raise Problem("Choose two recorded regression versions in this project.")
    a, b = versions[before], versions[after]
    if a["trial"] or b["trial"]:
        raise Problem("Use recorded results for inference comparisons. Review simulated prompts in Agent.")
    if a["mixed"] or b["mixed"] or a["sample"] != b["sample"]:
        raise Problem("Keep sample and real results in separate comparisons.")
    pairs, _ = traces.comparison(db, before, after)
    context = decision_report.workflow_context(db, pairs, None)
    stale, _, cohorts = context
    card = decision_report.assessed_scorecard(pairs, None, context, None, None, False)
    pooled = "efficiency" in card
    repeated = any(t and t.get("workflowAttempts", 1) > 1 for p in pairs for t in (p["before"], p["after"]))
    measured = card.get("efficiency", card)
    matched = [p for p in pairs if p["change"] not in ("changed", "missing")]
    metrics = {}
    for side in ("before", "after"):
        runs = (cohorts.get(side) if pooled else None) or [p[side] for p in matched]
        metrics[side] = _side(measured[side], runs)
    sample = a["sample"]
    evidence = card["evidence"]
    # Never convert a selected attempt, changed grading rule, or incomplete
    # case coverage into a claim of lower latency or a cheaper passed task.
    complete = bool(card["cases"] and not (card["excluded"] or card["unknown"] or card["evidenceGaps"]
                    or card["checkGaps"] or stale or (repeated and not pooled)
                    or any(m["unverified"] for m in metrics.values())))
    telemetry = any(all(m[key] is not None for m in metrics.values())
                    for key in ("p95Ms", "generationP95Ms", "tokensPerPass", "costPerPass"))
    review = complete and telemetry and evidence["status"] == "review"
    return dict(before=before, after=after, sample=sample, cases=card["cases"], excluded=card["excluded"],
                unknown=card["unknown"], regressed=measured["regressed"], fixed=card["fixed"],
                evidenceGaps=card["evidenceGaps"], complete=complete, telemetry=telemetry,
                pooled=pooled, repeated=repeated, metrics=metrics, notes=evidence["reasons"],
                status="review" if review else "attention", rows=_case_links(pairs),
                stamp=_stamp(_signatures(db), before, after))


@call
def inference_preview(project, before, after):
    """Compare recorded versions locally. No generation or model server is involved."""
    with traces.store(project) as db:
        return _preview(db, before, after)


@call
def save_inference_comparison(project, before, after, stamp):
    """Recheck both suites in the write transaction and retain only the aggregates."""
    with traces.store(project, writing=True) as db:
        report = _preview(db, before, after)
        if stamp != report.pop("stamp"):
            raise Problem("The comparison changed. Refresh both versions before saving.", "not_ready")
        if not report["cases"]:
            raise Problem("Match at least one case with the same input and reference before saving.")
        report.pop("rows")
        db.execute("""CREATE TABLE IF NOT EXISTS inference_comparisons (
            id TEXT PRIMARY KEY, stamp TEXT UNIQUE NOT NULL, record TEXT NOT NULL)""")
        saved = db.execute("SELECT id FROM inference_comparisons WHERE stamp=?", (stamp,)).fetchone()
        if saved:
            return dict(id=saved[0])
        key = uuid.uuid4().hex
        report.update(id=key, createdAt=now())
        db.execute("INSERT INTO inference_comparisons VALUES(?,?,?)", (key, stamp, json.dumps(report)))
        return dict(id=key)


def _exists(db):
    return db is not None and db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='inference_comparisons'"
    ).fetchone()


@call
def inference_comparison(project, id):
    """Open the saved snapshot. Only current runs can supply links to individual cases."""
    id = traces.field(id, 128, "a comparison ID")
    with traces.store(project) as db:
        row = _exists(db) and db.execute("SELECT stamp, record FROM inference_comparisons WHERE id=?", (id,)).fetchone()
        if not row:
            raise Problem("This inference comparison is no longer in the project.", "not_found")
        stamp, raw = row
        saved = json.loads(raw)
        stale = stamp != _stamp(_signatures(db), saved["before"], saved["after"])
        links = [] if stale else _preview(db, saved["before"], saved["after"])["rows"]
        return dict(saved, stale=stale, rows=links)


def entries(db):
    """Return project experiment rows without reading prompts or answers."""
    if not _exists(db):
        return []
    signatures = _signatures(db)
    entries = []
    for stamp, raw in db.execute("SELECT stamp,record FROM inference_comparisons ORDER BY rowid DESC"):
        record = json.loads(raw)
        before, after = record["before"], record["after"]
        stale = stamp != _stamp(signatures, before, after)
        a, b = record["metrics"]["before"], record["metrics"]["after"]
        caption = f"{a['passed']}/{a['count']} → {b['passed']}/{b['count']} passed"
        if record["sample"]:
            caption += " · Sample"
        if stale:
            detail = "The source records changed. Review the saved snapshot or compare again."
        elif record["regressed"]:
            detail = "Previously passing cases failed. Check the regressions before comparing efficiency."
        elif not record["complete"]:
            detail = "Resolve the differences in coverage or grading before comparing efficiency."
        elif record["sample"]:
            detail = "This example uses simulated data. Compare real requests before deciding."
        elif not record["telemetry"]:
            detail = "Add matching duration, token or cost measurements to compare resource use."
        elif record["status"] == "attention":
            detail = record["notes"][0]
        else:
            detail = "Review resource use alongside task outcomes."
        key = record["id"]
        entries.append(dict(id="inference:" + key, workspace="inference", kind="comparison",
                            title=f"{before} → {after}", subtitle=caption, status="stale" if stale else record["status"],
                            updatedAt=record["createdAt"], ref=dict(comparisonId=key), detail=detail))
    return entries
