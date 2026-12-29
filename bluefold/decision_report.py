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


def _assess(card, plan, stale_plan, cohorts, *, allow_existing=False):
    n, limits = card["cases"], card["limits"]
    blockers, gaps = [], []
    efficiency = card.get("efficiency")
    measured = efficiency or card
    totals = [(measured[key], n * measured.get(key + "Attempts", 1)) for key in ("before", "after")]
    # Preserve exclusions on partial comparisons. Only validated groups can replace the selected rows.
    active = cohorts if efficiency else {}
    records = [t for side in ("before", "after")
               for t in (active.get(side) or [row[side] for row in card["rows"] if row[side]])]
    candidates = active.get("after") or [row["after"] for row in card["rows"] if row["change"] not in ("missing", "changed")]

    if not n:
        gaps.append("No comparable cases. Record both versions on the same tasks.")
    if card["excluded"]:
        gaps.append("Some cases are missing or differ in input, reference answer or origin.")
    if card["checkGaps"]:
        gaps.append("The candidate is missing external checks used by the baseline or another attempt. Rerun those checks.")
    if card["evidenceGaps"]:
        reasons = {r.get("evidenceReason") for r in card["rows"]}
        if card["checkChanges"]:
            gaps.append("The external check changed. Rerun both versions with the same check ID, rule and configuration.")
        if "check_unknown" in reasons:
            gaps.append("External grades lack a matching check identity. Supply the same check ID and fingerprint on both sides.")
        if card["replayCases"] or reasons & {"simulation", "source_changed"}:
            gaps.append("Replay, simulation or different evidence sources cannot verify a live change. Compare two live runs.")
        if reasons & {"state_missing", "state_reused", "run_unconfirmed", "state_conflict"}:
            gaps.append("State evidence is missing, reused or inconsistent. Read back each run’s result under the same rule.")
        if "attempt_mismatch" in reasons:
            gaps.append("Another workflow attempt lacks comparable evidence. Inspect every attempt before retrying.")
    if any(s["unverified"] for s, _ in totals):
        gaps.append("Verify the unknown task outcomes in both versions.")
    if limits["require_checks"] and any(s["externalChecks"] < count for s, count in totals):
        gaps.append("Required external checks are missing or unverified.")
    if measured["regressed"]:
        blockers.append("Previously passing tasks now fail. Investigate the regressions.")
    elif measured["after"]["fail"] and not allow_existing:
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
            if any(s[coverage] < count for s, count in totals):
                gaps.append(f"Some measurements needed to check the {label} are missing.")

    if any(t.get("example") or t.get("promptTrial") or t.get("experimentId") for t in records):
        gaps.append("Sample data or simulated prompt answers are included. Verify with real executions.")
    if any(t.get("trialEdited") or t.get("workflowEdited") for t in records):
        gaps.append("Trial results were edited. Run a fresh comparison.")
    if any(t.get("experimentArm") == "control" for t in candidates):
        gaps.append("The control did not test the proposed instruction. Select the candidate.")
    if plan and plan.get("readingBaselineChanged"):
        gaps.append("The saved baseline changed. Restore the original tasks or create a new plan.")
    elif stale_plan or any(t.get("experimentStale") or (
        plan and t.get("trialSource") and (t["trialSource"], t.get("trialRevision")) != (plan["id"], plan["revision"])
    ) for t in candidates):
        gaps.append("The plan or its linked evidence changed. Refresh the comparison.")

    goal = card.get("goal")
    if goal and goal["status"] == "missed":
        blockers.append("The selected case still fails." if goal["reason"] == "unresolved"
                        else "The candidate missed the suite goal.")
    elif goal and goal["status"] == "incomplete":
        gaps.append("The available evidence cannot establish the suite goal.")
    elif plan and not goal:
        metric = plan.get("changeMetric")
        if metric == "reliability":
            gaps.append("Reliability requires independent repeated trials.")
        elif metric in ("tokens", "cost", "latency"):
            key = {"tokens": "tokensPerPass", "cost": "costPerPass", "latency": "p95Ms"}[metric]
            if any(s[key] is None or metric == "latency" and s["elapsedCount"] < count for s, count in totals):
                gaps.append("The selected plan metric needs complete measurements on both sides.")

    status = "blocked" if blockers else "incomplete" if gaps else "review"
    reasons = blockers + gaps or ["Review the matched evidence and confirm the candidate contains the intended change."]
    if efficiency:
        reasons.append("Case details show one attempt per side. Efficiency includes all attempts. See the full stability report for consistency.")
    elif any(t.get("workflowAttempts", 1) > 1 for t in records):
        reasons.append("Case details show one attempt. Rebuild the full stability report before comparing efficiency.")
    return status, reasons


def _number(value):
    return str(int(value)) if value == int(value) else str(value)


def _markdown(card, status, reasons):
    n, limits = card["cases"], card["limits"]
    sides = (card["before"], card["after"])
    repeated = any(t and t.get("workflowAttempts", 1) > 1 for row in card["rows"] for t in (row["before"], row["after"]))
    checked = any(r.get("checkComparison") for r in card["rows"])
    coverage = "Matched tasks" if checked else "Comparable cases"
    lines = [
        "# Change review", "", f"**{_STATUS[status]}**", "",
        *(f"- {reason}" for reason in reasons), "",
        f"{coverage} {n} of {n + card['excluded']} · Excluded {card['excluded']}",
        "", f"Fixed {card['fixed']} · Regressed {card['regressed']} · Unchanged {card['unchanged']} · Unknown {card['unknown']}",
    ]
    if checked:
        lines.extend(["", f"Evidence gaps {card['evidenceGaps']} · Changed checks {card['checkChanges']} · Cases with replay {card['replayCases']}",
                      "Pass and fail counts show individual grades. Only comparable evidence counts toward fixes and regressions."])
    if n:
        heading = "Selected attempt" if repeated else "Matched cases"
        lines.extend(["", f"| {heading} | Baseline | Candidate |", "| --- | ---: | ---: |"])
        for key, label in (("pass", "Passed"), ("fail", "Failed"), ("unverified", "Unverified"), ("externalChecks", "External checks")):
            lines.append(f"| {label} | {sides[0][key]} | {sides[1][key]} |")
        if limits["deadline_ms"] is not None or limits["budget_usd"] is not None:
            lines.append(f"| Passed within limits | {sides[0]['withinBudget']} | {sides[1]['withinBudget']} |")

    if n and ("efficiency" in card or not repeated):
        counts = (n, n)
        if group := card.get("efficiency"):
            sides = (group["before"], group["after"])
            counts = (n * group["beforeAttempts"], n * group["afterAttempts"])
            lines.extend(["", f"Cases regressed across attempts · {group['regressed']}", "",
                          "| All attempts | Baseline | Candidate |", "| --- | ---: | ---: |",
                          f"| Attempts | {group['beforeAttempts']} | {group['afterAttempts']} |",
                          f"| Executions | {counts[0]} | {counts[1]} |",
                          f"| Passed | {sides[0]['pass']} | {sides[1]['pass']} |"])
        # Avoid reporting a partial P95 or implying that unreported usage was free.
        for coverage, key, label in (
            ("elapsedCount", "p95Ms", "P95 duration (ms)"),
            ("tokenCount", "tokensPerPass", "Tokens per passed task"),
            ("costCount", "costPerPass", "Cost per passed task (USD)"),
        ):
            if all(s[coverage] == count and s[key] is not None and (key == "p95Ms" or not s["unverified"])
                   for s, count in zip(sides, counts, strict=True)):
                lines.append(f"| {label} | {sides[0][key]:.6g} | {sides[1][key]:.6g} |")
            else:
                lines.append(f"| {label} | — ({sides[0][coverage]}/{counts[0]} measured) | — ({sides[1][coverage]}/{counts[1]} measured) |")
    lines.extend(["", "External checks required." if limits["require_checks"] else "External checks applied when supplied."])
    if limits["deadline_ms"] is not None:
        lines.append(f"Deadline {_number(limits['deadline_ms'])} ms per request.")
    if limits["budget_usd"] is not None:
        lines.append(f"Cost cap {_number(limits['budget_usd'])} USD per request.")
    if goal := card.get("goal"):
        lines.append(f"Suite goal · At least {_number(goal['threshold'])}% {_GOAL[goal['metric']]} with no regressions.")
        if card.get("efficiency") and goal["metric"] != "correctness":
            value = goal["value"]
            observed = "unavailable" if value is None else f"{abs(value):.6g}% {'increase' if value < 0 else 'reduction'}"
            lines.append(f"All attempts · {observed} · Goal {goal['status']}.")
    if any(t and t.get("answerOnly") for row in card["rows"] for t in (row["before"], row["after"])):
        lines.extend(["", "Includes answer-only records. Verify tool behavior separately."])
    lines.extend(["", "This report covers the recorded comparison only. A human must decide whether to release."])
    return "\n".join(lines) + "\n"


def workflow_context(db, pairs, plan, *, missing_plan=False):
    """Collect related attempts under the same database snapshot as the selected pair."""
    from . import workflows

    stale = missing_plan or bool(plan and plan.get("readingBaselineChanged")) or _workflow_stale(db, pairs, plan)
    repeated = {side: next((r[side] for r in pairs if r[side] and r[side].get("workflowAttempts", 1) > 1), None)
                for side in ("before", "after")}
    if repeated["before"] and not stale:
        # A previous candidate can become the next baseline after its original plan closes.
        try:
            workflows._cohort(db, repeated["before"])
        except Problem:
            stale = True
    cohorts = {}
    if any(repeated.values()) and not stale:
        jobs = {row["workflowId"]: side for side, row in repeated.items() if row}
        for t in traces.records(db, "regression", summaries=True):
            if side := jobs.get(t.get("workflowId")):
                cohorts.setdefault(side, []).append(t)
    return stale, repeated["after"], cohorts


def assessed_scorecard(pairs, plan, context, deadline_ms, budget_usd, require_checks, *, for_regression=False):
    """Use the same evidence for the preview, saved decision and aggregate export."""
    stale, repeated, cohorts = context
    cohort = cohorts.get("after")
    card = agent_metrics.scorecard(pairs, plan, deadline_ms, budget_usd, require_checks, cohorts=cohorts, stale=stale,
                                   for_regression=for_regression)
    status, reasons = _assess(card, plan, stale, cohorts)
    evidence = {}
    if cohort and "efficiency" in card:
        stats = card["efficiency"]["after"]
        passed = stats["withinBudget"]
        evidence["repeats"] = dict(attempts=repeated["workflowAttempts"], selected=repeated["workflowAttempt"],
                                   passed=passed, total=len(cohort))
        reasons.append(f"Across all {repeated['workflowAttempts']} attempts, {passed} of {len(cohort)} executions passed within limits.")
        if passed + stats["budgetUnknown"] < len(cohort):
            status = "blocked"
            reasons.insert(0, "At least one repeated execution failed or exceeded the selected limits.")
        elif passed != len(cohort):
            if status == "review":
                status = "incomplete"
            reasons.insert(0, "Some repeated executions lack required evidence.")
    evidence.update(status=status, reasons=reasons)
    card["evidence"] = evidence
    # Changing another attempt must invalidate a pending decision, even if its score stayed the same.
    revisions = sorted((t["id"], t["revision"]) for group in cohorts.values() for t in group)
    card["stamp"] = digest([card["stamp"], evidence, revisions])
    if for_regression:
        # A caller with an explicit pass-rate floor can tolerate an existing failure.
        # Preserve every other Verify rule and evaluate all attempts. The original
        # evidence and stamp still refer to the strict, interactive comparison.
        status, reasons = _assess(card, plan, stale, cohorts, allow_existing=True)
        evidence.update(regressionStatus=status, regressionReasons=reasons)
    return card


def preview(project, before, after, plan_id, deadline_ms, budget_usd, require_checks, *, allow_missing_plan=False, for_regression=False):
    with traces.store(project) as db:
        try:
            pairs, plan = traces.comparison(db, before, after, plan_id)
        except Problem as error:
            if not allow_missing_plan or error.code != "not_ready" or plan_id is None:
                raise
            # A removed plan must not silently turn into a successful unplanned comparison.
            pairs, plan = traces.comparison(db, before, after)
        context = workflow_context(db, pairs, plan, missing_plan=plan_id is not None and plan is None)
    card = assessed_scorecard(pairs, plan, context, deadline_ms, budget_usd, require_checks, for_regression=for_regression)
    traces.public_pairs(card["rows"])
    return card


def report(project, before, after, plan_id=None, deadline_ms=None, budget_usd=None, require_checks=False, stamp=None):
    """Use one current scorecard and never serialize raw rows, user-supplied text or identifiers."""
    card = preview(project, before, after, plan_id, deadline_ms, budget_usd, require_checks, allow_missing_plan=True)
    if stamp is not None and stamp != card["stamp"]:
        raise Problem("The comparison changed. Reload the scorecard before exporting.", "not_ready")
    status, reasons = card["evidence"]["status"], card["evidence"]["reasons"]
    result = dict(status=status, reasons=reasons, markdown=_markdown(card, status, reasons),
                  cases=card["cases"], excluded=card["excluded"], fixed=card["fixed"],
                  regressed=card["regressed"], unknown=card["unknown"], checkChanges=card["checkChanges"],
                  evidenceGaps=card["evidenceGaps"], replayCases=card["replayCases"])
    if "efficiency" in card:
        result.update({k: card[k] for k in ("efficiency", "goal") if k in card})
    return result
