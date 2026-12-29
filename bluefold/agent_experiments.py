"""Read the agent experiment index from a single project snapshot.

Keep only display metadata and navigation references. Saved results and
decisions stay attached to their original revisions, even after edits.
"""

import json
from collections import defaultdict

from . import agent_metrics, decision_report, experiment_results, traces
from .engine import Problem

_CHANGES = {
    "prompt": "Prompt", "context": "Context", "workflow": "Workflow", "memory": "Memory",
    "tools": "Tools", "routing": "Routing", "data": "Data", "finetune": "Fine-tuning",
    "rl": "Reinforcement learning", "model": "Model", "other": "Other",
}
_CONTROLS = {
    "reproduced": "Failure reproduced", "not_reproduced": "Failure did not recur",
    "different_failure": "Different failure", "passed": "Control passed",
    "new_failure": "New failure", "inconclusive": "Inconclusive retest",
}
_EFFECTS = {
    "passed_retest": "Passed with the change", "still_fails": "Still failing",
    "still_passes": "Both runs passed", "regressed": "Regressed", "inconclusive": "Inconclusive pair",
}


def _entry(kind, key, title, subtitle, status, when, detail, ref, metric=None):
    row = dict(id=f"{kind}:{key}", workspace="agent", kind=kind, title=title, subtitle=subtitle,
               status=status, updatedAt=when, detail=detail, ref=ref)
    if metric:
        row["metric"] = metric
    return row


def _plan(db, item):
    # A full trace can contain thousands of steps. Read plan metadata only.
    start, updated, metric, patch, linked = db.execute("""
        SELECT json_extract(record,'$.changeStartRevision'), json_extract(record,'$.changeUpdatedAt'),
               json_extract(record,'$.changeMetric'), json_extract(record,'$.changeHarness') IS NOT NULL,
               json_extract(record,'$.changeReportId') IS NOT NULL OR json_extract(record,'$.changePaper') IS NOT NULL
               OR json_type(record,'$.changeReading') = 'object'
        FROM traces WHERE id=?""", (item["id"],)).fetchone()
    kind = "Harness" if patch else _CHANGES.get(item["changeKind"], "Other")
    label = f"{kind} change · {item['version']}"
    if linked:
        label += " · Research linked"
    detail = ("Review the plan and test it against the baseline." if item["use"] == "regression"
              else "Review this case before choosing a regression baseline.")
    ref = dict(traceId=item["id"], revision=item["revision"])
    return _entry("plan", f"{item['id']}:{start or item['revision']}", item["name"], label, "planned",
                  updated or item["createdAt"], detail, ref, metric or "correctness")


def _current(source, revision):
    return bool(source and source.get("changeKind") and source["revision"] == revision and source["use"] == "regression")


def _prompt(db, record, source, versions):
    ref = dict(traceId=record["source"], revision=record["revision"], version=record["version"])
    status, detail = "stale", "An answer was edited or removed. Run a new comparison."
    try:
        pairs = list(experiment_results._rows(db, record))
    except Problem:
        # Do not offer a results link that can no longer be opened.
        pass
    else:
        ref["experimentId"] = record["id"]
        # Match experiment_results._current using the index we already read.
        baseline = versions[record["baseline"]]
        candidate_ids = {t["id"] for t in versions[record["version"]].values()}
        if (_current(source, record["revision"]) and traces.suite_stamp(baseline) == record["stamp"]
                and candidate_ids == {refs["candidate"]["id"] for refs in record["cases"]}):
            regressed = sum(p["change"] == "regressed" for p in pairs)
            unknown = sum(p["change"] == "unknown" for p in pairs)
            status = "attention" if regressed or unknown else "review"
            detail = f"Text only · {len(pairs)} compared · {regressed} regressed · {unknown} unverified"
        else:
            detail = "Historical comparison. The plan or suite changed."
    return _entry("prompt", record["id"], source["name"], f"{record['control']} → {record['version']}",
                  status, record["createdAt"], detail, ref)


def _workflow(db, source, candidate):
    """Use Verify's assessment of the entire job, including unselected attempts."""
    pairs, plan = traces.comparison(db, source["version"], candidate["version"], source["id"])
    context = decision_report.workflow_context(db, pairs, plan)
    if context[0]:
        return "stale", "The baseline or a workflow attempt changed. Run a new comparison."
    card = decision_report.assessed_scorecard(pairs, plan, context, None, None, False)
    evidence = card["evidence"]
    if evidence["status"] != "review":
        return "attention", evidence["reasons"][0]
    return "review", "Review the full comparison and record a decision."


def _group(db, rows, source):
    # A repeated workflow produces a version per attempt and a row per task.
    # A single-arm trial has no job ID. Its first saved reply is stable
    # across source edits and will never be reused by a future version.
    first = min(rows, key=lambda r: r.get("workflowAttempt", 1))
    workflow = first.get("workflowId")
    selected = next((r for r in rows if source and r["version"] == first["version"] and r["name"] == source["name"]), None)
    candidate = selected or first
    ref = dict(traceId=first["trialSource"], revision=first["trialRevision"], candidateId=candidate["id"], version=first["version"])
    status, detail = "stale", "The original plan or results changed. Inspect the saved run."
    if _current(source, ref["revision"]) and selected:
        if workflow:
            status, detail = _workflow(db, source, selected)
        elif not any(t.get("trialEdited") or t["use"] != "regression" or t["revision"] != 1 for t in rows):
            passed = sum(agent_metrics.checked_outcome(t) == "pass" for t in rows)
            status = "review" if passed == len(rows) else "attention"
            detail = f"Text only · {passed} of {len(rows)} saved replies passed their checks."
    title = source["name"] if source else candidate["name"]
    label = f"{source['version']} → {first['version']}" if source else first["version"]
    if first.get("workflowAttempts", 1) > 1:
        label += f" · {first['workflowAttempts']} attempts"
    if first.get("example"):
        label += " · Sample"
    return _entry("workflow" if workflow else "trial", workflow or first["id"], title, label, status,
                  max(t["createdAt"] for t in rows), detail, ref)


def _retest(source, run, effect):
    ref = dict(traceId=source["id"], revision=run["revision"])
    if source["use"] == "regression":
        ref["reproductionId"] = run["id"]
    label = "Paired retest" if run["paired"] else "Control only"
    if source["revision"] != run["revision"] or source["use"] != "regression":
        status, detail = "stale", "The case or plan changed after this test."
    else:
        control = run["status"]
        status = "review" if control in ("reproduced", "passed") and effect in (None, "passed_retest", "still_passes") else "attention"
        detail = _CONTROLS[control]
        if effect:
            detail += " · " + _EFFECTS[effect]
        detail += ". One case only."
    return _entry("retest", run["id"], source["name"], f"{label} · {source['version']}",
                  status, run["createdAt"], detail, ref)


def _decision(item, by_id):
    a, b = item["source"], item["candidate"]
    ref = dict(traceId=a["id"], revision=a["revision"], version=b["version"], decisionId=item["id"])
    # Saving a decision closes the plan, advancing the source revision once.
    changed = (by_id.get(a["id"], {}).get("revision") != a["revision"] + 1 or
               by_id.get(b["id"], {}).get("revision") != b["revision"])
    label = {"keep": "Keep", "revise": "Revise", "revert": "Revert"}[item["decision"]]
    detail = "Recorded decision. The underlying case changed." if changed else "Recorded decision for this comparison."
    return _entry("decision", item["id"], a["name"], f"{label} · {a['version']} → {b['version']}",
                  "decided", item["createdAt"], detail, ref, item.get("metric"))


def entries(db):
    """Return saved agent experiments without migrations, jobs or external calls."""
    if db is None:
        return []
    tables = {name for name, in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if "traces" not in tables:
        return []
    rows = []
    by_id = {}
    versions = defaultdict(dict)
    groups = defaultdict(list)
    for item in traces.records(db, summaries=True):
        by_id[item["id"]] = item
        if item["use"] == "regression":
            versions[item["version"]][item["name"]] = item
        if item.get("changeKind"):
            rows.append(_plan(db, item))
        if not item.get("trialSource") or "trialRevision" not in item or item.get("experimentId"):
            continue
        if item.get("workflowId"):
            groups[("workflow", item["workflowId"])].append(item)
        elif item.get("promptTrial"):
            groups[("trial", item["trialSource"], item["trialRevision"], item["version"])].append(item)
    for group in groups.values():
        rows.append(_group(db, group, by_id.get(group[0]["trialSource"])))
    if "experiments" in tables:
        for source, raw in db.execute("SELECT source, record FROM experiments"):
            if source in by_id:
                rows.append(_prompt(db, json.loads(raw), by_id[source], versions))
    if "reproductions" in tables:
        for source, raw, effect in db.execute("SELECT source, summary, json_extract(record,'$.effect') FROM reproductions"):
            if source in by_id:
                rows.append(_retest(by_id[source], json.loads(raw), effect))
    if "iterations" in tables:
        for raw, in db.execute("SELECT record FROM iterations"):
            rows.append(_decision(json.loads(raw), by_id))
    return sorted(rows, key=lambda row: row["updatedAt"], reverse=True)
