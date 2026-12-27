"""Read-only release guidance. Export only aggregates and fixed, English descriptions."""

from . import agent_metrics, traces
from .engine import Problem
from .engine.files import digest

_STATUS = {"review": "Ready for human review", "blocked": "Blocked", "incomplete": "Incomplete evidence"}
_GOAL = {
    "correctness": "candidate pass rate",
    "latency": "reduction in P95 duration",
    "cost": "reduction in USD per passed task",
    "tokens": "reduction in tokens per passed task",
}


def _workflow_stale(db, pairs, plan):
    # Generic comparisons can omit plan_id. Validate the full linked workflow even then.
    candidate = next((p["after"] for p in pairs if p["after"] and p["after"].get("workflowId")), None)
    if not candidate:
        return False
    from . import workflows

    source = plan or next((p["before"] for p in pairs if p["before"] and p["before"]["id"] == candidate.get("trialSource")), None)
    if not source or (source["id"], source["revision"]) != (candidate.get("trialSource"), candidate.get("trialRevision")):
        return True
    try:
        workflows.require_current(db, source, candidate)
    except Problem:
        return True
    return False


def _assess(card, plan, stale_plan):
    n, limits = card["cases"], card["limits"]
    sides = (card["before"], card["after"])
    records = [row[side] for row in card["rows"] for side in ("before", "after") if row[side]]
    candidates = [row["after"] for row in card["rows"] if row["change"] not in ("missing", "changed")]
    blockers, gaps = [], []

    if not n:
        gaps.append("No comparable cases. Record both versions on the same tasks.")
    if card["excluded"]:
        gaps.append("Some cases are missing or differ in input, reference answer or origin.")
    if card["checkGaps"]:
        gaps.append("The candidate is missing external checks used by the baseline or another attempt. Rerun those checks.")
    if card["unknown"]:
        gaps.append("Verify the unknown task outcomes in both versions.")
    if limits["require_checks"] and any(s["externalChecks"] < n for s in sides):
        gaps.append("Required external checks are missing or unverified.")
    if card["regressed"]:
        blockers.append("Previously passing tasks now fail. Investigate the regressions.")
    if card["after"]["fail"] > card["regressed"]:
        blockers.append("Resolve the outstanding candidate failures before release.")
    if any(t["status"] == "error" for t in candidates):
        blockers.append("The candidate has runtime errors. Inspect the recorded failures.")
    if any(t["status"] == "unknown" and not t.get("answerOnly") for t in records):
        gaps.append("Some executions have no confirmed final runtime status.")

    # A task failure can mask a missing measurement or an overrun in the combined budget score.
    for limit, field, coverage, label in (
        (limits["deadline_ms"], "durationMs", "elapsedCount", "deadline"),
        (limits["budget_usd"], "costUsd", "costCount", "cost cap"),
    ):
        if limit is not None:
            if any(t.get(field) is not None and t[field] > limit for t in candidates):
                blockers.append(f"The candidate exceeded the per-request {label}.")
            if any(s[coverage] < n for s in sides):
                gaps.append(f"Some measurements needed to check the {label} are missing.")

    if any(t.get("example") or t.get("promptTrial") or t.get("experimentId") for t in records):
        gaps.append("Sample data or simulated prompt answers are included. Verify with real executions.")
    if any(t.get("trialEdited") or t.get("workflowEdited") for t in records):
        gaps.append("Trial results were edited. Run a fresh comparison.")
    if any(t.get("experimentArm") == "control" for t in candidates):
        gaps.append("The control did not test the proposed instruction. Select the candidate.")
    if stale_plan or any(t.get("experimentStale") or (
        plan and t.get("trialSource") and (t["trialSource"], t.get("trialRevision")) != (plan["id"], plan["revision"])
    ) for t in candidates):
        gaps.append("The plan or its linked evidence changed. Refresh the comparison.")

    goal = card.get("goal")
    if goal and goal["status"] == "missed":
        blockers.append("The candidate missed the suite goal.")
    elif goal and goal["status"] == "incomplete":
        gaps.append("The available evidence cannot establish the suite goal.")
    elif plan and not goal:
        metric = plan.get("changeMetric")
        if metric == "reliability":
            gaps.append("Reliability requires independent repeated trials.")
        elif metric in ("tokens", "cost", "latency"):
            key = {"tokens": "tokensPerPass", "cost": "costPerPass", "latency": "p95Ms"}[metric]
            if any(s[key] is None or metric == "latency" and s["elapsedCount"] < n for s in sides):
                gaps.append("The selected plan metric needs complete measurements on both sides.")

    status = "blocked" if blockers else "incomplete" if gaps else "review"
    reasons = blockers + gaps or ["Review the matched evidence and confirm the candidate contains the intended change."]
    if any(t.get("workflowAttempts", 1) > 1 for t in records):
        reasons.append("Only one attempt from a repeated workflow is shown. Check the full stability report before acting.")
    return status, reasons


def _number(value):
    return str(int(value)) if value == int(value) else str(value)


def _markdown(card, status, reasons):
    n, limits = card["cases"], card["limits"]
    sides = (card["before"], card["after"])
    lines = [
        "# Change review", "", f"**{_STATUS[status]}**", "",
        *(f"- {reason}" for reason in reasons), "",
        f"Comparable cases {n} of {n + card['excluded']} · Excluded {card['excluded']}",
        "", f"Fixed {card['fixed']} · Regressed {card['regressed']} · Unchanged {card['unchanged']} · Unknown {card['unknown']}",
    ]
    if n:
        lines.extend(["", "| Matched cases | Baseline | Candidate |", "| --- | ---: | ---: |"])
        for key, label in (("pass", "Passed"), ("fail", "Failed"), ("unverified", "Unverified"), ("externalChecks", "External checks")):
            lines.append(f"| {label} | {sides[0][key]} | {sides[1][key]} |")
        if limits["deadline_ms"] is not None or limits["budget_usd"] is not None:
            lines.append(f"| Passed within limits | {sides[0]['withinBudget']} | {sides[1]['withinBudget']} |")

        # Avoid reporting a partial P95 or implying that unreported usage was free.
        for coverage, key, label in (
            ("elapsedCount", "p95Ms", "P95 duration (ms)"),
            ("tokenCount", "tokensPerPass", "Tokens per passed task"),
            ("costCount", "costPerPass", "Cost per passed task (USD)"),
        ):
            if all(s[coverage] == n and s[key] is not None for s in sides) and (key == "p95Ms" or not card["unknown"]):
                lines.append(f"| {label} | {sides[0][key]:.6g} | {sides[1][key]:.6g} |")
            else:
                lines.append(f"| {label} | — ({sides[0][coverage]}/{n} measured) | — ({sides[1][coverage]}/{n} measured) |")
    lines.extend(["", "External checks required." if limits["require_checks"] else "External checks applied when supplied."])
    if limits["deadline_ms"] is not None:
        lines.append(f"Deadline {_number(limits['deadline_ms'])} ms per request.")
    if limits["budget_usd"] is not None:
        lines.append(f"Cost cap {_number(limits['budget_usd'])} USD per request.")
    if goal := card.get("goal"):
        lines.append(f"Suite goal · At least {_number(goal['threshold'])}% {_GOAL[goal['metric']]} with no regressions.")
    if any(t and t.get("answerOnly") for row in card["rows"] for t in (row["before"], row["after"])):
        lines.extend(["", "Includes answer-only records. Verify tool behavior separately."])
    lines.extend(["", "This report covers the recorded comparison only. A human must decide whether to release."])
    return "\n".join(lines) + "\n"


def workflow_context(db, pairs, plan, *, missing_plan=False):
    """Collect related attempts under the same database snapshot as the selected pair."""
    stale = missing_plan or _workflow_stale(db, pairs, plan)
    repeated = next((r["after"] for r in pairs if r["after"] and r["after"].get("workflowAttempts", 1) > 1), None)
    cohort = []
    if repeated and not stale:
        cohort = [t for t in traces.records(db, "regression", summaries=True) if t.get("workflowId") == repeated["workflowId"]]
    return stale, repeated, cohort


def assessed_scorecard(pairs, plan, context, deadline_ms, budget_usd, require_checks):
    """Use the same evidence for the preview, saved decision and aggregate export."""
    stale, repeated, cohort = context
    checked = {t["name"] for t in cohort if t.get("verdict") is not None}
    card = agent_metrics.scorecard(pairs, plan, deadline_ms, budget_usd, require_checks, checked_cases=checked)
    status, reasons = _assess(card, plan, stale)
    evidence = {}
    if cohort:
        checked.update(p["name"] for p in pairs if p["before"] and p["before"].get("verdict") is not None)
        judged = [agent_metrics._check(t, deadline_ms, budget_usd, require_checks or t["name"] in checked) for t in cohort]
        passed = sum(check["budget"] == "pass" for check in judged)
        evidence["repeats"] = dict(attempts=repeated["workflowAttempts"], selected=repeated["workflowAttempt"],
                                   passed=passed, total=len(cohort))
        reasons.append(f"Across all {repeated['workflowAttempts']} attempts, {passed} of {len(cohort)} executions passed within limits.")
        if any(check["budget"] == "fail" for check in judged):
            status = "blocked"
            reasons.insert(0, "At least one repeated execution failed or exceeded the selected limits.")
        elif passed != len(cohort):
            if status == "review":
                status = "incomplete"
            reasons.insert(0, "Some repeated executions lack required evidence.")
    evidence.update(status=status, reasons=reasons)
    card["evidence"] = evidence
    # Changing another attempt must invalidate a pending decision, even if its score stayed the same.
    card["stamp"] = digest([card["stamp"], evidence, sorted((t["id"], t["revision"]) for t in cohort)])
    return card


def preview(project, before, after, plan_id, deadline_ms, budget_usd, require_checks, *, allow_missing_plan=False):
    with traces.store(project) as db:
        try:
            pairs, plan = traces.comparison(db, before, after, plan_id)
        except Problem as error:
            if not allow_missing_plan or error.code != "not_ready" or plan_id is None:
                raise
            # A removed plan must not silently turn into a successful unplanned comparison.
            pairs, plan = traces.comparison(db, before, after)
        context = workflow_context(db, pairs, plan, missing_plan=plan_id is not None and plan is None)
    return assessed_scorecard(pairs, plan, context, deadline_ms, budget_usd, require_checks)


def report(project, before, after, plan_id=None, deadline_ms=None, budget_usd=None, require_checks=False, stamp=None):
    """Use one current scorecard and never serialize raw rows, user-supplied text or identifiers."""
    card = preview(project, before, after, plan_id, deadline_ms, budget_usd, require_checks, allow_missing_plan=True)
    if stamp is not None and stamp != card["stamp"]:
        raise Problem("The comparison changed. Reload the scorecard before exporting.", "not_ready")
    status, reasons = card["evidence"]["status"], card["evidence"]["reasons"]
    return dict(status=status, reasons=reasons, markdown=_markdown(card, status, reasons),
                cases=card["cases"], excluded=card["excluded"], fixed=card["fixed"],
                regressed=card["regressed"], unknown=card["unknown"])
