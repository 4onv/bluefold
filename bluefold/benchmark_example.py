"""Explore an inference sweep offline with simulated answers, token counts and timings."""

from . import benchmark_metrics, benchmark_optimization, benchmarks
from .benchmark_optimization import SIDES
from .benchmark_runner import _outcomes
from .engine import Problem
from .engine.api import call

_SERVING = {
    "before": dict(quantization="BF16", hourlyPrice=2.40, inputPrice=None),
    "after": dict(quantization="INT4", hourlyPrice=1.20, inputPrice=None),
}
_LIMITS = {"goal", "minPassRate", "maxP95Ms", "maxTtftMs", "maxTpotMs", "minRequestsPerSecond"}
_REPLIES = ("settled", "pending", "unknown", "settled", "unknown", "pending", "settled", "unknown")
# One simulated request per refund. Two requests miss the 250 ms budget at load four.
_ELAPSED_MS = {
    1: (116, 124, 118, 128, 125, 130, 134, 125),
    2: (153, 160, 145, 155, 158, 165, 140, 160),
    3: (165, 170, 183, 188, 175, 166, 189, 180),
    4: (215, 224, 235, 255, 204, 251, 210, 245),
}


def _answer(side, level, index, case):
    elapsed = _ELAPSED_MS[level][index]
    response = _REPLIES[index]
    if side == "after":
        elapsed = round(elapsed * 0.65)
        if index == 0:
            response = "pending"
    # A one-token stream has a first-token time and no gap between output tokens.
    first = elapsed - 6 - index % 4
    return dict(response=response, status="passed" if response == case["expected"] else "failed",
                inputTokens=12 + len(case["prompt"].split()), outputTokens=1, capped=False,
                ttftMs=first, lastTextMs=first, textChunks=1, maxTextGapMs=None,
                elapsedMs=elapsed, error=None, costUsd=None)


def _load(level, cases, options):
    observations, seconds = [], {}
    for side in SIDES:
        replies = [_answer(side, level, i, case) for i, case in enumerate(cases)]
        observations.extend(dict(case=i, attempt=0, side=side, **reply) for i, reply in enumerate(replies))
        # Concurrent requests overlap. The next wave starts when the slowest reply arrives.
        seconds[side] = sum(max(r["elapsedMs"] for r in replies[start:start + level])
                            for start in range(0, len(cases), level)) / 1000
    summary = benchmark_metrics.summarize(
        observations, len(cases), 1, seconds["before"], seconds["after"], options=options,
        before_hourly=_SERVING["before"]["hourlyPrice"], after_hourly=_SERVING["after"]["hourlyPrice"],
    )
    for side in SIDES:
        config = _SERVING[side]
        summary[side].update(quantization=config["quantization"], hourlyPrice=config["hourlyPrice"], gpu=None)
    return dict(level=level, summary=summary, passes=_outcomes(observations, "passed"), failures=_outcomes(observations, "failed"))


@call
def benchmark_example(limits=None, refine=False, case=None, level=None, attempt=0):
    """Rank a simulated sweep or inspect one pair. No project, saved profiles or requests."""
    if limits is None:
        limits = {}
    if not isinstance(limits, dict) or limits.keys() - _LIMITS:
        raise Problem("Only the optimization goal and limits can be changed in this example.")
    if type(refine) is not bool:
        raise Problem("Choose whether to include the simulated third load.")
    if type(attempt) is not int or attempt != 0:
        raise Problem("The example has one attempt per case.")
    levels = [1, 2, 3, 4] if refine else [1, 2, 4]
    settings = dict(levels=levels, stream=True, goal="throughput", minPassRate=85, maxP95Ms=250)
    options = benchmark_optimization.settings(settings | limits, _SERVING)
    cases = benchmarks._workload(None, None)
    if case is not None or level is not None:
        if type(case) is not int or not 0 <= case < len(cases) or type(level) is not int or level not in levels:
            raise Problem("Choose a case and concurrency level from this example.")
        item = cases[case]
        return dict(item, **{side: _answer(side, level, case, item) for side in SIDES})
    results = [_load(n, cases, options) for n in levels]
    return dict(optimization=benchmark_optimization.assess(options, results, complete=True),
                names=[item["name"] for item in cases], repeats=1, before="Receipt 8B · BF16", after="Receipt 8B · INT4")
