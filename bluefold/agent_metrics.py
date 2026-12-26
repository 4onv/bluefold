"""Compare task outcomes and resource use on the same set of regression cases."""

import math
from collections import Counter

from .engine import Problem
from .repeats import judge


def _check(trace, deadline_ms, budget_usd, require_checks):
    verdict = trace.get("verdict")
    if require_checks and verdict is None:
        verdict = "unknown"
    outcome = judge(trace["outcome"], verdict)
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


def summarize(rows, deadline_ms=None, budget_usd=None, require_checks=False):
    """Assess rows from traces.compare. Keep unknown outcomes for coverage and cost.

    Deadlines and dollar caps are inclusive per request. They filter observed results
    without changing task judgments or simulating an early stop.
    """
    for name, limit in (("deadline in milliseconds", deadline_ms), ("budget in USD", budget_usd)):
        if limit is not None and (type(limit) not in (int, float) or not 0 <= limit < 2**53):
            raise Problem(f"Give the {name} as a nonnegative number below 2^53 or omit it")

    pairs = [r for r in rows if r["change"] not in ("missing", "changed")]
    assessed = []
    for pair in pairs:
        before = _check(pair["before"], deadline_ms, budget_usd, require_checks)
        after = _check(pair["after"], deadline_ms, budget_usd, require_checks)
        if "unknown" in (before["outcome"], after["outcome"]):
            change = "unknown"
        elif before["outcome"] == after["outcome"]:
            change = "same"
        else:
            change = "fixed" if after["outcome"] == "pass" else "regressed"
        assessed.append(dict(name=pair["name"], before=before, after=after, change=change))
    changes = Counter(r["change"] for r in assessed)
    result = dict(cases=len(pairs), excluded=len(rows) - len(pairs), rows=assessed,
                  fixed=changes["fixed"], regressed=changes["regressed"],
                  unchanged=changes["same"], unknown=changes["unknown"])
    for side in ("before", "after"):
        result[side] = _side([r[side] for r in pairs], [r[side] for r in assessed])
    return result
