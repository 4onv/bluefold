"""Choose a measured operating point under explicit quality and serving limits."""

from .engine import Problem

SIDES = ("before", "after")
OBJECTIVES = {"cost": "costPerPass", "throughput": "requestsPerSecond", "latency": "p95Ms", "goodput": "goodputPerSecond"}
MAXIMIZE = ("throughput", "goodput")
_LIMITS = {
    "maxP95Ms": ("P95 latency", "p95Ms", False),
    "maxTpotMs": ("P95 time per output token", "p95TpotMs", False),
    "maxTtftMs": ("P95 first token", "p95TtftMs", False),
    "minRequestsPerSecond": ("Throughput", "requestsPerSecond", True),
}


def _positive(value, name):
    if value is not None and (type(value) not in (int, float) or not 0 < value <= 1_000_000):
        raise Problem(f"Set {name} above 0 and at most 1,000,000.")
    return value


def settings(options, config):
    if not isinstance(options, dict) or options.keys() - {"levels", "goal", "stream", "gpu", "minPassRate", *_LIMITS}:
        raise Problem("Check the optimization settings.")
    levels = options.get("levels")
    if (not isinstance(levels, list) or not 2 <= len(levels) <= 8
            or any(type(n) is not int or not 1 <= n <= 8 for n in levels) or levels != sorted(set(levels))):
        raise Problem("Choose at least two different concurrency levels from 1 to 8 in increasing order.")
    gpu = options.get("gpu", False)
    stream = options.get("stream", False)
    if not isinstance(gpu, bool) or not isinstance(stream, bool):
        raise Problem("Choose whether to stream replies and sample GPUs.")
    if not stream and options.get("maxTtftMs") is not None:
        raise Problem("Enable streaming to set a first-token limit.")
    if not stream and options.get("maxTpotMs") is not None:
        raise Problem("Enable streaming to set a time per output token limit.")
    target = options.get("goal", "throughput")
    if not isinstance(target, str) or target not in OBJECTIVES:
        raise Problem("Choose cost, latency, throughput or goodput.")
    rate = options.get("minPassRate", 90)
    if type(rate) not in (int, float) or not 0 <= rate <= 100:
        raise Problem("Choose a minimum pass rate from 0 to 100 percent.")
    for key in SIDES:
        side = config[key]
        hourly = _positive(side["hourlyPrice"], "the hourly price")
        if hourly is not None and side["inputPrice"] is not None:
            raise Problem("Use hourly pricing or token pricing for each endpoint.")
        if target == "cost" and hourly is None and side["inputPrice"] is None:
            raise Problem("Supply prices for both endpoints to minimize cost per pass.")
    limits = {k: _positive(options.get(k), label) for k, (label, _, _) in _LIMITS.items()}
    if limits["maxTpotMs"] is None:  # Preserve the approval digest for pre-TPOT runs.
        del limits["maxTpotMs"]
    return dict(levels=levels, stream=stream, gpu=gpu, goal=target, minPassRate=rate, **limits)


def _reasons(metrics, expected, options):
    reasons = []
    if metrics["passed"] + metrics["failed"] != expected:
        reasons.append("Incomplete grades")
    elif not metrics["passed"]:
        reasons.append("No passes")
    elif 100 * metrics["passed"] < options["minPassRate"] * expected:
        reasons.append("Pass rate below target")
    if metrics["lost"]:
        reasons.append("Lost baseline passes")
    for key, (label, metric, minimum) in _LIMITS.items():
        bound = options.get(key)
        if bound is not None:
            value = metrics.get(metric)
            if value is None:
                reasons.append(f"{label} unavailable")
            elif (value < bound if minimum else value > bound):
                reasons.append(label + (" below target" if minimum else " above limit"))
    return reasons


def assess(options, results, complete):
    """Compare every attempt to the first baseline, even across concurrency levels.

    A configuration that drops a known pass cannot qualify by fixing an unrelated
    case. Never turn a cancelled sweep or a missing price into a cost win.
    """
    levels = []
    reference = results[0]["passes"]["before"] if results else set()
    for i, row in enumerate(results):
        level, summary = row["level"], row["summary"]
        levels.append(dict(level=level, summary=summary))
        for key in SIDES:
            metrics = summary[key]
            metrics["lost"] = [dict(case=c, attempt=a) for c, a in sorted(reference & row["failures"][key])]
            if i:
                # Retain this fact for local re-ranking. Equal pass counts can hide different failures.
                metrics["preservesPrevious"] = results[i - 1]["passes"][key] <= row["passes"][key]
    return rank(options, levels, complete)


def _refinement(options, levels, choice):
    """Probe a gap only when timing limits alone disqualify the adjacent higher load."""
    if options["goal"] not in MAXIMIZE or not any(options.get(key) is not None for key in ("maxP95Ms", "maxTtftMs", "maxTpotMs")):
        return None
    lower, side = choice["level"], choice["side"]
    index = options["levels"].index(lower)
    if index + 1 == len(levels) or (upper := levels[index + 1]["level"]) - lower < 2:
        return None
    expected = levels[0]["summary"]["expected"]
    for row in levels:
        summary = row["summary"]
        if summary["expected"] != expected or summary["paired"] != expected:
            return None
        for key in SIDES:
            point = summary[key]
            if (point["passed"] + point["failed"] != expected or point["requestsPerSecond"] is None
                    or options["maxP95Ms"] is not None and point["p95Ms"] is None
                    or options.get("maxTpotMs") is not None and point.get("p95TpotMs") is None
                    or options["maxTtftMs"] is not None and point["p95TtftMs"] is None):
                return None
    higher = levels[index + 1]["summary"][side]
    if higher["passed"] != expected and not higher.get("preservesPrevious"):
        return None
    if not higher["reasons"] or _reasons(higher, expected, dict(options, maxP95Ms=None, maxTtftMs=None, maxTpotMs=None)):
        return None
    return dict(level=(lower + upper) // 2, lower=lower, upper=upper, side=side)


def rank(options, levels, complete):
    """Rank stored measurements locally. Never send requests or read model profiles."""
    eligible = []
    unknown = False
    goal = options["goal"]
    field = OBJECTIVES[goal]
    for row in levels:
        level, summary = row["level"], row["summary"]
        for key in SIDES:
            metrics = summary[key]
            reasons = _reasons(metrics, summary["expected"], options)
            value = metrics.get(field)
            if value is None:
                if not reasons or goal == "goodput":
                    unknown = True
                reasons.append({"cost": "Cost unavailable", "latency": "Latency unavailable",
                                "throughput": "Throughput unavailable", "goodput": "Goodput unavailable"}[goal])
            elif goal == "goodput" and not value:
                reasons.append("No passes within budget")
            metrics["reasons"] = reasons
            if not reasons:
                eligible.append((-value if goal in MAXIMIZE else value, level, key))
    choice = None
    expected = levels[0]["summary"]["expected"] if levels else 0
    baseline = levels[0]["summary"]["before"] if levels else None
    if not complete or [r["level"] for r in levels] != options["levels"]:
        reason = "The run stopped early. Finish all levels before choosing a configuration."
    elif baseline["passed"] + baseline["failed"] != expected:
        reason = "The first baseline has missing grades. Resolve errors or truncation and run again."
    elif unknown and goal == "goodput":
        reason = "Goodput needs complete grades, request timings and positive active time at every load."
    elif unknown:
        reason = "Some qualifying settings lack the measurement needed to rank them. Check usage and pricing."
    elif not eligible:
        reason = "No measured configuration met every limit while preserving baseline passes."
    else:
        # Stable order breaks exact ties by lower concurrency, then the baseline.
        eligible.sort(key=lambda entry: entry[0])
        value, level, side = eligible[0]
        choice = dict(level=level, side=side)
        reason = {"cost": "Lowest estimated cost per pass", "latency": "Lowest P95 latency",
                  "throughput": "Highest measured throughput", "goodput": "Most in-budget passes per second"}[goal] + " among qualifying settings."
        if len(eligible) > 1 and eligible[1][0] == value:
            reason += " Ties favor lower concurrency, then the baseline."
    report = dict(levels=levels, settings=options, complete=complete, recommendation=choice, reason=reason)
    if choice and (refinement := _refinement(options, levels, choice)):
        report["refinement"] = refinement
    return report
