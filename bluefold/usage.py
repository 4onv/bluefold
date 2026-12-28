"""Local evidence for Usage. Never combine assistant questions, traces and benchmark requests."""

import json
import math

from . import benchmarks, choices, traces
from .engine.api import call


def _counts(rows, hourly=()):
    """Expose coverage alongside each subtotal. An explicit zero is a measurement."""
    count = token_count = tokens = 0
    prices = []
    for inputs, outputs, cost in rows:
        count += 1
        if inputs is not None and outputs is not None:
            tokens += inputs + outputs
            token_count += 1
        if cost is not None:
            prices.append(cost)
    cost_count = len(prices)
    for covered, cost in hourly:
        cost_count += covered
        prices.append(cost)
    return dict(count=count, tokenCount=token_count, totalTokens=tokens if token_count else None,
                costCount=cost_count, totalCostUsd=math.fsum(prices) if cost_count else None)


def _hourly_costs(db):
    # A side is priced by tokens OR by time. Hourly estimates exist only at
    # the level of a completed measurement, never on individual replies.
    for levels, in db.execute("SELECT json_extract(record, '$.optimization.levels') FROM inference_benchmarks"):
        if levels:
            for level in json.loads(levels):
                for side in ("before", "after"):
                    metrics = level["summary"][side]
                    if metrics.get("hourlyPrice") is not None and metrics["totalCostUsd"] is not None:
                        yield metrics["costCount"], metrics["totalCostUsd"]


def _inference(db):
    if not benchmarks._exists(db):
        return _counts(())
    # Exactly one row per measured attempt, across both endpoints and every
    # concurrency. Saved comparisons reuse these results. Warmups have no row.
    rows = db.execute("""SELECT json_extract(answer, '$.inputTokens'), json_extract(answer, '$.outputTokens'),
                                json_extract(answer, '$.costUsd') FROM benchmark_answers""")
    return _counts(rows, _hourly_costs(db))


@call
def usage_overview(project=None):
    """Cached program IDs and optional, all-time saved project measurements. No provider discovery or refresh."""
    cached = sorted(choices.ASK.keys() & choices.kept().keys())
    if project is None:
        return dict(cachedAgents=cached, project=None)
    with traces.store(project) as db:
        # Only original records. Avoid synthetic examples, assistant prompt
        # simulations, and the copies of metrics saved in comparisons.
        rows = ((t.get("inputTokens"), t.get("outputTokens"), t.get("costUsd"))
                for t in traces.records(db, summaries=True)
                if not (t["example"] or t.get("promptTrial") or t.get("experimentId")))
        return dict(cachedAgents=cached, project=dict(traces=_counts(rows), inference=_inference(db)))
