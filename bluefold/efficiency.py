"""Local measurements and one proposed experiment for a single version."""

from . import agent_metrics
from .engine import Problem

_RESOURCES = (("cost", "costUsd"), ("tokens", "tokens"), ("duration", "durationMs"))


def _row(t):
    incoming, outgoing = t.get("inputTokens"), t.get("outputTokens")
    # An answer has no spans. Workflows may default unreported counters to zero.
    calls = None if t.get("answerOnly") else t.get("toolCalls") or None
    return dict(id=t["id"], name=t["name"], outcome=agent_metrics.checked_outcome(t),
                tokens=incoming + outgoing if None not in (incoming, outgoing) else None,
                costUsd=t.get("costUsd"), durationMs=t.get("durationMs"),
                toolCalls=calls, toolErrors=t.get("toolErrors") if calls and t.get("toolErrorsReported", True) else None)


def _rank(rows):
    # Prefer a complete series. A partial one is useful for inspection only.
    partial = None
    for metric, field in _RESOURCES:
        if any(r[field] for r in rows):
            if all(r[field] is not None for r in rows):
                return metric, field
            if partial is None:
                partial = metric, field
    if partial:
        return partial
    return ("calls" if any(r["toolCalls"] for r in rows) else None), "toolCalls"


def _experiment(rows, records, ranked_by, field):
    eligible = {t["id"]: t for t in records if t.get("use") == "regression" and not (
        t.get("changeKind") or t.get("reviewedWith") or t.get("trialEdited") or t.get("promptTrial") or t.get("workflowEdited")
    )}
    for r in rows:
        if r["id"] in eligible and r["outcome"] == "fail" and r["toolErrors"]:
            return dict(id=r["id"], kind="tools", metric="correctness",
                        note="Test an explicit fallback rule for a failed tool call. Keep the model and retry limit fixed.",
                        target="Pass this case and retain every previous pass on the same inputs and checks.")
    if ranked_by not in ("cost", "tokens", "duration") or any(r[field] is None for r in rows):
        return None

    metric = "latency" if ranked_by == "duration" else ranked_by
    goal = {"cost": "cost per pass", "tokens": "tokens per pass", "latency": "p95 latency"}[metric]
    for r in rows:
        if r["id"] not in eligible or r["outcome"] != "pass" or not r[field]:
            continue
        t = eligible[r["id"]]
        if r["toolCalls"] and r["toolCalls"] > 1:
            kind = "tools"
            note = "Test reusing a valid result for identical read-only calls within one task. Keep write calls unchanged."
        elif r["tokens"]:
            if t["inputTokens"] > t["outputTokens"]:
                kind = "context"
                note = "Test a smaller optional context budget. Preserve the task input and required evidence."
            else:
                kind = "prompt"
                note = "Test one instruction to omit optional explanation. Preserve the required output format."
        else:
            continue
        return dict(id=r["id"], kind=kind, metric=metric, note=note,
                    target=f"Reduce {goal} on the same inputs and checks while retaining every previous pass.")
    return None


def analyze(records):
    """Accept trace summaries. Return aggregate coverage and at most five local case links."""
    records = list(records)
    if len({(t["version"], bool(t.get("example"))) for t in records}) > 1:
        raise Problem("Select one version and keep examples separate from imported runs")
    metrics = agent_metrics.measurements(records)
    rows = [_row(t) for t in records]
    total = metrics["totalTokens"]
    failed = sum(r["tokens"] for r in rows if r["outcome"] == "fail") if total is not None else None
    ranked_by, field = _rank(rows)
    # Unmeasured cases can still show a failed tool call. Keep them out of the ranking.
    rows.sort(key=lambda r: (r[field] is None, -(r[field] or 0), r["name"], r["id"]))
    return dict(cases=len(rows), metrics=metrics, failedTokens=failed, failedTokenShare=failed / total if total else None,
                toolTraces=sum(bool(r["toolCalls"]) for r in rows), toolCalls=sum(r["toolCalls"] or 0 for r in rows),
                toolErrors=(sum(r["toolErrors"] or 0 for r in rows)
                            if all(t.get("toolErrorsReported", True) for t in records) else None),
                errorTraces=sum(bool(r["toolErrors"]) for r in rows),
                rankedBy=ranked_by, top=[r for r in rows[:5] if r[field] is not None],
                experiment=_experiment(rows, records, ranked_by, field))
