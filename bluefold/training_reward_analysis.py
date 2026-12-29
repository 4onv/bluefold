"""Replay fixed rollout scores. Aggregate summaries never contain completions or prompts."""

import math
import statistics
from decimal import Decimal

from .engine import Problem

# Deliberately small, inspectable sensitivity sweep. A alone always uses the same
# retained answers as B, including when B was missing on some original rows.
WEIGHTS = (0, 25, 50, 75, 100)


def _blend(scores, weight):
    if weight == 0:
        return [a for a, _, _ in scores]
    if weight == 100:
        return [b for _, b, _ in scores]
    # Preserve decimal ties such as 25% of 0.3 vs. 75% of 0.1.
    return [float((Decimal(str(a)) * (100 - weight) + Decimal(str(b)) * weight) / 100) for a, b, _ in scores]


def _detail(scores, weight):
    values = _blend(scores, weight)
    # The standardized score is descriptive. A trainer may use an epsilon, a batch
    # denominator, token masks or a different grouping altogether.
    try:
        avg = statistics.mean(values)
        centered = [v - avg for v in values]
        std = statistics.stdev(values) if len(values) > 1 else 0
        scaled = [v / std for v in centered] if std else None
        if not all(math.isfinite(v) for v in [*centered, std, *(scaled or [])]):
            raise OverflowError
    except OverflowError:
        raise Problem("Choose smaller reward values to display centered scores.") from None
    return dict(weightB=weight, scores=values, centered=centered, standardized=scaled)


def details(scores, comparing):
    return [_detail(scores, w) for w in (WEIGHTS if comparing else (0,))]


def _summary(groups, weight):
    history, lost, gained, switched = {}, [], [], []
    active = ties = longer = shorter = equal = 0
    for item, _, scores in groups:
        if len(scores) < 2:
            continue
        values = _blend(scores, weight)
        low, high = min(values), max(values)
        was_flat = item["min"] == item["max"]
        step = history.setdefault(item["step"], dict(step=item["step"], groups=0, active=0))
        step["groups"] += 1
        top = [i for i, v in enumerate(values) if v == high]
        ties += len(top) > 1
        if low == high:
            if not was_flat:
                lost.append(item["id"])
            continue
        active += 1
        step["active"] += 1
        if was_flat:
            gained.append(item["id"])
        elif all(scores[i][0] != item["max"] for i in top):
            switched.append(item["id"])
        # Compare mean character lengths at the extremes, with one vote per
        # non-flat prompt. Cross multiplication keeps length ties exact.
        bottom = [i for i, v in enumerate(values) if v == low]
        delta = sum(scores[i][2] for i in top) * len(bottom) - sum(scores[i][2] for i in bottom) * len(top)
        longer += delta > 0
        shorter += delta < 0
        equal += delta == 0
    points = sorted(history.values(), key=lambda item: item["step"])
    if len(points) > 120:
        points = [points[round(i * (len(points) - 1) / 119)] for i in range(120)]
    return dict(weightB=weight, active=active, ties=ties, lost=lost, gained=gained, switched=switched,
                longer=longer, shorter=shorter, equal=equal, stepCount=len(history), history=points)


def summaries(groups, comparing):
    return [_summary(groups, w) for w in (WEIGHTS if comparing else (0,))]
