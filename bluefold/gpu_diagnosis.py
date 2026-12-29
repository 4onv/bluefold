"""Local triage for one live engine window and one GPU. Never infer device ownership."""

from itertools import islice
from statistics import median
from typing import NamedTuple

from .metric_relations import INFERENCE

# Compare short, consecutive windows. The session resets on engine changes and counter resets.
_MIN = 6
_MAX = 12
_DEVICE = {"smClockMHz", "temperatureC", "utilization", "usedMemoryMiB", "totalMemoryMiB", "dramActive", "memoryBusy"}
_ENGINE = {
    "waiting", "running", "queueP95Ms", "ttftP95Ms", "prefillP95Ms", "tpotP95Ms", "itlP95Ms", "kvCachePct",
    "batchSize", "inputTokensPerSecond", "outputTokensPerSecond", "requestsPerSecond", "tokensPerStep",
    "decodeP95Ms", "e2eP95Ms",
}


class _Check(NamedTuple):
    component: str
    title: str
    observation: str
    alternative: str
    experiment: str
    verification: str


_CHECKS = {
    "queue": _Check(
        "scheduler", "Possible queue pressure",
        "Waiting increased alongside first-token latency. Requests may be spending longer in the scheduler.",
        "Longer prompts or a burst of arrivals can also delay the first token.",
        "Test a lower client concurrency cap on the same requests. Keep the scheduler settings and prompt order fixed.",
        "Check that queue and first-token P95 both fall on a repeat run. Track on-time passes per second."),
    "prefill": _Check(
        "compute", "Possible prefill delay",
        "Prompt processing and first-token P95 both rose. Prefill may contribute to the delay.",
        "Longer inputs or fewer prefix cache hits can raise prefill time even with spare compute capacity.",
        "Replay the same long prompts at concurrency 1 and higher loads. Hold prefix cache warmup and output limits fixed.",
        "Look for lower prefill and first-token P95 at lower load. Check that the queue alone cannot explain the change."),
    "decode_traffic": _Check(
        "memory", "Possible decode memory pressure",
        "Token latency rose with memory activity on this GPU. Activity alone cannot establish bandwidth saturation.",
        "Another GPU process or a different mix of context lengths could produce the same pattern.",
        "Increase client concurrency from 1 for long generations on an isolated GPU. Fix prompts, sampling settings and output limits.",
        "Match output lengths. Check whether token P95 and memory activity rise together again as generations overlap."),
    "memory_capacity": _Check(
        "memory", "Limited GPU memory headroom",
        "Most device memory is in use. Allocations alone cannot establish an engine memory bottleneck.",
        "The engine may reserve memory ahead of use. Other processes can also hold allocations.",
        "Reduce client concurrency on the same long-context suite. Keep precision, KV policy and token limits fixed.",
        "Check peak memory and KV cache use for more headroom. Watch for allocation failures and request rejections."),
    "thermal_clock": _Check(
        "power", "Falling SM clock under load",
        "SM clocks fell as the GPU warmed under sustained load. Check the device for throttle reasons.",
        "Power management and changes in the kernel mix can also reduce clock speed.",
        "Vary only concurrency on a sustained replay. Start each trial at a comparable temperature with the same power policy.",
        "Compare SM clocks and temperature at matched GPU activity. Check thermal throttle flags before attributing the drop to heat."),
}
# Prefer direct timing measurements over queue depth and whole-device activity proxies.
_RULES = (
    ("thermal_clock", ("smClockMHz", "temperatureC", "utilization")),
    ("queue", ("ttftP95Ms", "queueP95Ms")),
    ("prefill", ("ttftP95Ms", "prefillP95Ms")),
    ("queue", ("ttftP95Ms", "waiting")),
    ("decode_traffic", ("tpotP95Ms", "dramActive")),
    ("decode_traffic", ("itlP95Ms", "dramActive")),
    ("decode_traffic", ("tpotP95Ms", "memoryBusy")),
    ("decode_traffic", ("itlP95Ms", "memoryBusy")),
    ("memory_capacity", ("usedMemoryMiB", "totalMemoryMiB", "kvCachePct")),
    ("memory_capacity", ("usedMemoryMiB", "totalMemoryMiB")),
)


def valid_signals(code, signals):
    """Only accept the ordered metric keys emitted by an actual screening rule."""
    return isinstance(signals, list) and (code, tuple(signals)) in _RULES


def _valid(key, value):
    upper = 100 if INFERENCE[key][1] == "%" else 1e12
    return type(value) in (int, float) and 0 <= value <= upper


def _aligned(window, code, keys):
    """Take the latest complete suffix for exactly these counters, without filling gaps."""
    rows = []
    for _, engine, gpu in window:
        values = [(gpu if key in _DEVICE else engine).get(key) for key in keys]
        if not all(_valid(k, v) for k, v in zip(keys, values, strict=True)):
            break
        rows.append(values)
    half = len(rows) // 2
    if half < _MIN // 2:
        return None
    rows = rows[:2 * half]
    if "totalMemoryMiB" in keys and (len({row[1] for row in rows}) != 1 or any(row[0] > row[1] for row in rows)):
        return None
    # The latest poll is first. Compare equally sized halves so a single noisy sample cannot drive a finding.
    columns = zip(*rows, strict=True)
    pairs = [(median(col[half:]), median(col[:half])) for col in columns]
    if not matches(code, pairs, waiting=keys[1] == "waiting"):
        return None
    # Marginal medians can move together even if the underlying changes alternate between polls.
    support = sum(matches(code, [(pair[0], v) for pair, v in zip(pairs, row, strict=True)], waiting=keys[1] == "waiting")
                  for row in rows[:half])
    return (2 * half, pairs) if 3 * support >= 2 * half else None


def _rising(pair, floor):
    before, after = pair
    return after - before >= max(floor, before * .25)


def matches(code, pairs, *, waiting=False):
    # These are screening thresholds, not vendor limits or estimates of peak bandwidth.
    (x, y), (a, b) = pairs[:2]
    if code == "thermal_clock":
        return 0 < y <= .9 * x and b >= 75 and b - a >= 5 and min(pairs[2]) >= 70
    if code == "memory_capacity":
        if b <= 0 or y < .95 * b:
            return False
        if len(pairs) == 2:
            return y - x >= .05 * b
        early, late = pairs[2]
        return late >= 90 and late - early >= 10
    if code == "decode_traffic":
        return _rising(pairs[0], 1) and b >= 70 and b - a >= 10
    return _rising(pairs[0], 5) and _rising(pairs[1], 1 if waiting else 5)


def analyze(history, uuid):
    """Screen the current engine session, selecting device readings by UUID at every poll."""
    window = []
    for at, engine, devices in islice(reversed(history), _MAX):
        if type(at) is not int or not 0 <= at < 2**53 or (window and not 0 < window[-1][0] - at <= 75_000):
            break
        window.append((at, engine, devices.get(uuid, {}) if uuid else {}))
    at = window[0][0] if window else None
    for code, keys in _RULES:
        aligned = _aligned(window, code, keys)
        if not aligned:
            continue
        n, pairs = aligned
        check = _CHECKS[code]
        signals = [dict(key=k, label=INFERENCE[k][0], unit=INFERENCE[k][1], before=a, after=b)
                   for k, (a, b) in zip(keys, pairs, strict=True)]
        serving = any(_valid(k, window[0][1].get(k)) for k in _ENGINE)
        if serving:
            test = "concurrency"
            experiment = check.experiment
            guard = " Require no lost passes and maintain the throughput target."
        else:
            test = "isolate"
            experiment = ("Repeat without other GPU jobs at the same initial temperature, load and power policy."
                          if code == "thermal_clock" else
                          "Remove other GPU jobs and replay the same workload at fixed batch size and context length.")
            guard = " Check service latency and answer quality separately before adopting a change."
        return dict(code=code, component=check.component, title=check.title, observation=check.observation,
                    alternative=check.alternative, test=test, experiment=experiment, verification=check.verification + guard,
                    n=n, at=at, signals=signals, primary=keys[0], secondary=keys[1])
    return dict(code="unknown", component=None, title="No clear bottleneck", n=len(window), at=at, signals=[],
                primary=None, secondary=None, test="collect",
                observation="No sustained change is clear in the available readings.",
                alternative="Sparse counters, a steady load or work on another GPU can hide a bottleneck.",
                experiment="Collect at least six consecutive samples under a repeatable load with engine and GPU metrics.",
                verification="Check for a repeatable shift in service timing alongside the suspected resource.")


def evidence(diagnosis):
    """Only static codes and numeric summaries may enter a reviewed agent packet."""
    if not isinstance(diagnosis, dict):
        return None
    code, test, n = (diagnosis.get(k) for k in ("code", "test", "n"))
    signals = diagnosis.get("signals")
    if (test not in ("concurrency", "isolate") or type(n) is not int or not _MIN <= n <= _MAX or n % 2
            or not isinstance(signals, list) or not 2 <= len(signals) <= 3 or not all(isinstance(s, dict) for s in signals)):
        return None
    keys = tuple(s.get("key") for s in signals)
    if (code, keys) not in _RULES:
        return None
    pairs = [(s.get("before"), s.get("after")) for s in signals]
    if not all(_valid(k, v) for k, pair in zip(keys, pairs, strict=True) for v in pair):
        return None
    safe = [dict(key=k, before=a, after=b) for k, (a, b) in zip(keys, pairs, strict=True)]
    return dict(code=code, test=test, n=n, signals=safe)
