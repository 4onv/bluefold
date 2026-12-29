"""Compare task outcomes and resource use on the same set of regression cases."""

import math
from collections import Counter

from . import verification
from .engine import Problem
from .engine.files import digest
from .repeats import judge


def checked_outcome(trace, require_checks=False):
    verdict = trace.get("verdict")
    if require_checks and verdict is None:
        verdict = "unknown"
    return judge(trace["outcome"], verdict)


def _check(trace, deadline_ms, budget_usd, require_checks):
    outcome = checked_outcome(trace, require_checks)
    budget = outcome
    for field, limit in (("durationMs", deadline_ms), ("costUsd", budget_usd)):
        if limit is None or budget == "fail":
            continue
        value = trace.get(field)
        if value is None:
            budget = "unknown"
        elif value > limit:
            # A known overrun is decisive even when another check lacks evidence.
            budget = "fail"
    return dict(outcome=outcome, budget=budget)


def _side(traces, checks):
    outcomes = Counter(check["outcome"] for check in checks)
    budgets = Counter(check["budget"] for check in checks)
    passed = outcomes["pass"]
    elapsed = sorted(t["durationMs"] for t in traces if t.get("durationMs") is not None)
    tokens = [t["inputTokens"] + t["outputTokens"] for t in traces
              if t.get("inputTokens") is not None and t.get("outputTokens") is not None]
    prices = [t["costUsd"] for t in traces if t.get("costUsd") is not None]
    # Count resources consumed by failures and unverified cases too. Partial sums
    # would make versions with missing telemetry appear more efficient.
    total_tokens = sum(tokens) if tokens and len(tokens) == len(traces) else None
    total_cost = math.fsum(prices) if prices and len(prices) == len(traces) else None
    return {
        "pass": passed, "fail": outcomes["fail"], "unverified": outcomes["unknown"],
        "externalChecks": sum(t.get("verdict") in ("pass", "fail") for t in traces),
        "elapsedCount": len(elapsed), "tokenCount": len(tokens), "costCount": len(prices),
        "p95Ms": elapsed[math.ceil(95 * len(elapsed) / 100) - 1] if elapsed else None,
        "totalTokens": total_tokens,
        "tokensPerPass": total_tokens / passed if passed and total_tokens is not None else None,
        "totalCostUsd": total_cost,
        "costPerPass": total_cost / passed if passed and total_cost is not None else None,
        "withinBudget": budgets["pass"], "budgetUnknown": budgets["unknown"],
    }


def measurements(traces, *, checked_cases=()):
    """Use the same pass and resource accounting for Monitor and regression comparisons."""
    side = _side(traces, [_check(t, None, None, t.get("name") in checked_cases) for t in traces])
    return {k: v for k, v in side.items() if k not in ("withinBudget", "budgetUnknown")}


def summarize(rows, deadline_ms=None, budget_usd=None, require_checks=False, *, checked_cases=(), baseline_checks=(), cohorts=None):
    """Assess rows from traces.compare. Keep unknown outcomes for coverage and cost.

    Deadlines and dollar caps are inclusive per request. They filter observed results
    without changing task judgments or simulating an early stop.
    """
    for name, limit in (("deadline in milliseconds", deadline_ms), ("budget in USD", budget_usd)):
        if limit is not None and (type(limit) not in (int, float) or not 0 <= limit < 2**53):
            raise Problem(f"Give the {name} as a nonnegative number below 2^53 or omit it")

    pairs = [r for r in rows if r["change"] not in ("missing", "changed")]
    attempts = verification.group_attempts(cohorts or {})
    assessed = []
    gaps = 0
    for pair in pairs:
        before = _check(pair["before"], deadline_ms, budget_usd, require_checks or pair["name"] in baseline_checks)
        # A candidate must still satisfy the baseline's checks. New checks on
        # the candidate can expose a regression even if the baseline had none.
        checked = pair["before"].get("verdict") is not None or pair["name"] in checked_cases
        if pair["after"].get("checkMissing") or (checked and pair["after"].get("verdict") is None):
            gaps += 1
        after = _check(pair["after"], deadline_ms, budget_usd, require_checks or checked)
        if "unknown" in (before["outcome"], after["outcome"]):
            change = "unknown"
        elif before["outcome"] == after["outcome"]:
            change = "same"
        else:
            change = "fixed" if after["outcome"] == "pass" else "regressed"
        evidence = verification.compare(pair["before"], pair["after"], attempts.get(pair["name"], ()))
        if evidence:
            evidence["gradeChange"] = change
            if evidence["evidenceReason"]:
                change = "unknown"
        assessed.append(dict(name=pair["name"], before=before, after=after, change=change, **evidence))
    changes = Counter(r["change"] for r in assessed)
    result = dict(cases=len(pairs), excluded=len(rows) - len(pairs), rows=assessed, checkGaps=gaps,
                  evidenceGaps=sum(bool(row.get("evidenceReason")) for row in assessed),
                  checkChanges=sum(row.get("checkComparison") == "changed" or row.get("attemptCheckChanged", False)
                                   for row in assessed),
                  replayCases=sum(row.get("hasReplay", False) for row in assessed),
                  fixed=changes["fixed"], regressed=changes["regressed"],
                  unchanged=changes["same"], unknown=changes["unknown"])
    for side in ("before", "after"):
        result[side] = _side([r[side] for r in pairs], [r[side] for r in assessed])
    return result


def _efficiency(pairs, cohorts, deadline_ms, budget_usd, require_checks, *, for_regression=False):
    """Pool executions on each side, preserving failures in the resource totals."""
    group, checked, passing, regressions = {}, set(), set(), set()
    for side in ("before", "after"):
        records = cohorts.get(side) or [p[side] for p in pairs]
        # Carry baseline requirements forward. A new candidate check is not retroactive.
        checked.update(t["name"] for t in records if t.get("verdict") is not None)
        checks = [_check(t, deadline_ms, budget_usd, require_checks or t["name"] in checked) for t in records]
        for t, check in zip(records, checks, strict=True):
            if side == "before" and check["outcome"] == "pass":
                passing.add(t["name"])
            elif side == "after" and check["outcome"] == "fail" and t["name"] in passing:
                regressions.add(t["name"])
        stats = _side(records, checks)
        if stats["elapsedCount"] < len(records):
            stats["p95Ms"] = None
        group[side] = stats
        group[side + "Attempts"] = records[0].get("workflowAttempts", 1)
    # A failure on a different check still counts in the observed totals.
    # It cannot establish that this version regressed.
    regressions.difference_update(p["name"] for p in pairs if p.get("evidenceReason"))
    if for_regression:
        group["regressedNames"] = sorted(regressions)
    return dict(group, regressed=len(regressions))


def _goal(report, plan, stale=False):
    """Evaluate the numerical goal and, for a reading experiment, its linked failure."""
    metric, threshold = plan["changeMetric"], plan["changeThreshold"]
    comparison = report.get("efficiency", report) if metric != "correctness" else report
    before, after, n = comparison["before"], comparison["after"], report["cases"]
    goal = dict(metric=metric, threshold=threshold, value=None)
    stale = stale or any(
        t.get("experimentArm") == "control" or t.get("experimentStale") or
        t.get("trialSource") and (t["trialSource"], t.get("trialRevision")) != (plan["id"], plan["revision"])
        for pair in report["rows"] if (t := pair["after"])
    )
    if stale:
        reason = "stale"
    elif not n or report["excluded"] or report["evidenceGaps"] or before["unverified"] or after["unverified"]:
        reason = "coverage"
    elif any(side and side.get("trialEdited") for pair in report["rows"] for side in (pair["before"], pair["after"])):
        reason = "edited"
    elif metric == "correctness":
        goal["value"] = 100 * after["pass"] / n
        reason = "met" if goal["value"] >= threshold else "threshold"
    else:
        key = {"latency": "p95Ms", "tokens": "tokensPerPass", "cost": "costPerPass"}[metric]
        a, b = before[key], after[key]
        if a is None or b is None or (metric == "latency" and min(before["elapsedCount"], after["elapsedCount"]) < n):
            reason = "measurements"
        elif a == 0:
            reason = "zero"
        else:
            # Compare directly so e.g. $0.10 to $0.09 meets a 10% reduction.
            limit = a * ((100 - threshold) / 100)
            reason = "met" if b <= limit or math.isclose(b, limit, rel_tol=1e-14) else "threshold"
            reduction = 100 * (a - b) / a
            if math.isfinite(reduction):
                goal["value"] = reduction
    # Another case can lift the aggregate score without fixing the selected failure.
    if reason == "met" and plan.get("changeReading"):
        linked = next((row for row in report["rows"] if row["before"]["id"] == plan["id"]), None)
        if not linked or linked["before"]["checked"] != "fail":
            reason = "stale"
        elif linked["change"] != "fixed":
            reason = "unresolved"
    # A confirmed new failure is decisive even when another row is incomplete.
    if comparison["regressed"] and not stale:
        reason = "regression"
    status = "met" if reason == "met" else "missed" if reason in ("regression", "threshold", "unresolved") else "incomplete"
    return dict(**goal, status=status, reason=reason)


def scorecard(pairs, plan, deadline_ms, budget_usd, require_checks, *, cohorts, stale, for_regression=False):
    """Use the same scoring path for an interactive preview and the final decision."""
    if type(require_checks) is not bool:
        raise Problem("Choose whether to require external checks")
    baseline = {t["name"] for t in cohorts.get("before", []) if t.get("verdict") is not None}
    checked = baseline | {t["name"] for t in cohorts.get("after", []) if t.get("verdict") is not None}
    result = summarize(pairs, deadline_ms, budget_usd, require_checks=require_checks,
                       checked_cases=checked, baseline_checks=baseline, cohorts=cohorts)
    checks = {row["name"]: row for row in result["rows"]}
    for pair in pairs:
        if row := checks.get(pair["name"]):
            pair.update({key: value for key, value in row.items() if key not in ("before", "after")})
            for side in ("before", "after"):
                pair[side].update(checked=row[side]["outcome"], budget=row[side]["budget"])
    result["rows"] = pairs
    if cohorts and result["cases"] and not result["excluded"] and not stale:
        result["efficiency"] = _efficiency(pairs, cohorts, deadline_ms, budget_usd, require_checks, for_regression=for_regression)
    if plan and "changeThreshold" in plan:
        result["goal"] = _goal(result, plan, stale)
    # Include excluded and unverified rows too. Any edit can change the comparison.
    revisions = [[t and (t["id"], t["revision"]) for t in (p["before"], p["after"])] for p in pairs]
    limits = dict(deadline_ms=None if deadline_ms is None else float(deadline_ms),
                  budget_usd=None if budget_usd is None else float(budget_usd), require_checks=require_checks)
    result["limits"] = limits
    result["stamp"] = digest([revisions, limits, result.get("goal")])
    return result
