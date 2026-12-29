"""Exploratory checks on aligned numeric readings. The output contains no run or host identifiers."""

import math
from itertools import chain, product
from statistics import median
from typing import NamedTuple

from . import plan, training_metrics

INFERENCE = {
    "running": ("Running requests", ""),
    "waiting": ("Waiting requests", ""),
    "kvCachePct": ("KV cache used", "%"),
    "batchSize": ("Batch size", ""),
    "inputTokensPerSecond": ("Input rate", "tok/s"),
    "outputTokensPerSecond": ("Output rate", "tok/s"),
    "requestsPerSecond": ("Request rate", "req/s"),
    "tokensPerStep": ("Tokens per step", "tokens"),
    "prefixCacheHitPct": ("Prefix cache hit rate", "%"),
    "preemptionsPerSecond": ("Preemptions", "/s"),
    "failedPerSecond": ("Failed requests", "/s"),
    "inferencesPerSecond": ("Inferences", "/s"),
    "executionsPerSecond": ("Batch executions", "/s"),
    "batchMean": ("Mean execution batch", ""),
    "requestMeanMs": ("Mean request time", "ms"),
    "queueMeanMs": ("Mean queue time", "ms"),
    "ttftP95Ms": ("First token P95", "ms"),
    "queueP95Ms": ("Queue P95", "ms"),
    "prefillP95Ms": ("Prefill P95", "ms"),
    "decodeP95Ms": ("Decode P95", "ms"),
    "tpotP95Ms": ("Time per output token P95", "ms"),
    "itlP95Ms": ("Inter-token P95", "ms"),
    "e2eP95Ms": ("End-to-end P95", "ms"),
    "usedMemoryMiB": ("VRAM used", "MiB"),
    "totalMemoryMiB": ("VRAM capacity", "MiB"),
    "utilization": ("GPU busy", "%"),
    "memoryBusy": ("Memory busy", "%"),
    "powerWatts": ("Power draw", "W"),
    "temperatureC": ("GPU temperature", "°C"),
    "smClockMHz": ("SM clock", "MHz"),
    "memoryClockMHz": ("Memory clock", "MHz"),
    "smOccupancy": ("SM occupancy", "%"),
    "smActive": ("SM active", "%"),
    "tensorActive": ("Tensor active", "%"),
    "dramActive": ("DRAM active", "%"),
}


def _sentence(label):
    return label[0].lower() + label[1:] if label[1:2].islower() else label


_TRAINING = {
    f"{phase}/{name}": (prefix + " " + _sentence(label.removeprefix(prefix + " ")), unit)
    for phase, prefix in (("train", "Training"), ("validate", "Validation"))
    for name, (_, label, unit) in training_metrics._TAGS.items()
}
_WINDOW = 120


class _Pair(NamedTuple):
    code: str
    primary: tuple[str, ...]
    secondary: tuple[str, ...]
    hypothesis: str
    experiment: str
    guardrail: str


_LOAD = "Replay the same prompts at lower concurrency. Keep the engine, model and generation settings fixed."
_SERVICE = "Repeat on the same cases. Check first-token P95, on-time passes per second and new answer regressions."
_RATE = "Reduce only the learning rate and repeat from the same initial weights, data order and seed."
_PRACTICE = "Compare matched practice answers. Require a fix with no regressions before adopting a change."
_REWARDS = ("train/reward", "train/reward/mean", "train/critic/rewards/mean", "train/objective/rlhf_reward")
_LOSS = ("train/loss", "train/gpt_loss", "train/loss_mean")
_GRAD = ("train/grad_norm", "train/actor/grad_norm")
_TIME = ("train/step_time", "train/perf/time_per_step", "train/timing_s/step")
_THROUGHPUT = ("train/tokens_per_second", "train/perf/throughput", "train/samples_per_second")
_STEPS = "Test one smaller batch on the same hardware, split and seed. Track how many tokens each run sees."
_SPEED = "Match token budgets when comparing throughput. Check peak memory and practice regressions."
# Alternatives represent different trainer exports. A finding always names its exact two sources.
_INFERENCE_PAIRS = (
    _Pair("queue_latency", ("ttftP95Ms", "e2eP95Ms"), ("waiting", "queueP95Ms"),
          "Request overlap may affect scheduling delay. A different prompt mix could also explain the pattern.", _LOAD, _SERVICE),
    _Pair("queue_pressure", ("waiting", "queueP95Ms"), ("running", "batchSize"),
          "The scheduler may have little capacity for another request.", _LOAD, _SERVICE),
    _Pair("cache_queue", ("waiting", "queueP95Ms"), ("kvCachePct",),
          "Cached sequences may compete for memory while requests wait.", _LOAD,
          "Check queue time and cache use together. Reject losses in answer quality or on-time throughput."),
    _Pair("prefix_reuse", ("prefillP95Ms", "ttftP95Ms"), ("prefixCacheHitPct",),
          "A different mix of reusable prompt prefixes may affect prefill time.",
          "Repeat the same requests at fixed concurrency with a cold cache and then with primed prefixes.",
          "Compare cached token fractions, first-token latency and output quality. Keep prompt lengths matched."),
    _Pair("cache_preemption", ("waiting", "ttftP95Ms", "kvCachePct"), ("preemptionsPerSecond",),
          "KV cache pressure may cause preemptions. A change in active sequence lengths can also affect queueing.", _LOAD,
          "Compare preemptions per second and first-token P95 at matched prompt and output lengths. Check for lost passes."),
    _Pair("triton_queue", ("requestMeanMs",), ("queueMeanMs", "waiting"),
          "Scheduling delay may contribute to request time. Check worker load and batching.", _LOAD,
          "Check mean queue and request times, failure count and examples per second for the same inputs."),
    _Pair("triton_batch", ("inferencesPerSecond",), ("batchMean",),
          "Batch composition can affect processing rate. Cache hits bypass model executions.",
          "Change only the dynamic batching delay and keep request shapes, arrival rate and input batch fixed.",
          "Compare executed examples per second, queue time, failures and output correctness."),
    _Pair("prefill_latency", ("ttftP95Ms",), ("prefillP95Ms", "inputTokensPerSecond"),
          "Prompt processing may account for some delay before the first token.", _LOAD,
          "Compare prefill and first-token P95 with the same input lengths. Check for lost passes."),
    _Pair("decode_latency", ("tpotP95Ms", "itlP95Ms", "decodeP95Ms"), ("running", "batchSize", "dramActive"),
          "Decode work may be sharing device bandwidth with other sequences.", _LOAD,
          "Match output lengths. Check token latency, throughput and answer regressions."),
    _Pair("gpu_throughput", ("outputTokensPerSecond",), ("smOccupancy", "utilization", "smActive", "tensorActive", "dramActive"),
          "Device activity may reflect the serving load or other processes using this GPU.", _LOAD,
          "Isolate other workloads. Compare output rate, first-token P95 and answer quality on the same cases."),
    _Pair("batch_throughput", ("outputTokensPerSecond",), ("batchSize", "tokensPerStep", "running"),
          "The scheduler may trade individual response time for batched throughput.", _LOAD, _SERVICE),
    _Pair("gpu_latency", ("ttftP95Ms", "tpotP95Ms", "e2eP95Ms"), ("utilization", "smOccupancy", "memoryBusy", "dramActive"),
          "The service may be sharing device capacity with another workload. Device-wide readings cannot identify a specific request.",
          _LOAD, "Keep other GPU activity stable. Compare latency at matched prompt lengths and check for lost passes."),
    _Pair("cache_memory", ("kvCachePct",), ("usedMemoryMiB",),
          "Device memory pressure may vary with the active context. Other processes can affect the memory reading.", _LOAD,
          "Compare peak VRAM and cache use at matched input lengths. Check on-time passes per second."),
    _Pair("gpu_activity", ("smOccupancy",), ("utilization", "dramActive", "tensorActive"),
          "The kernel mix or another process may change device activity and warp occupancy together.", _LOAD,
          "Keep other GPU work fixed. Compare kernel profiles and check for lost passes or higher latency."),
    _Pair("thermal_clock", ("smClockMHz",), ("temperatureC", "powerWatts"),
          "Workload changes can affect both signals. Check power and thermal limits separately.", _LOAD,
          "Hold other GPU work fixed. Compare clocks and temperature alongside on-time passes per second."),
)
_TRAINING_PAIRS = (
    _Pair("preference_gap", ("train/rewards/accuracies",), ("train/rewards/margins",),
          "The model may be separating preference pairs unevenly. Larger margins alone cannot establish generalization.",
          _RATE, "Compare accuracy and margins on the same unseen practice pairs. Check for lost passes."),
    _Pair("reward_kl", _REWARDS, ("train/kl", "train/actor/kl", "train/objective/kl"),
          "Reward improvements could come with drift from the reference policy.", _RATE,
          "Compare KL at matched steps and reward on the same practice prompts. Inspect new failures."),
    _Pair("reward_clipping", _REWARDS, ("train/completions/clipped_ratio", "train/response_length/clip_ratio"),
          "A response limit may be changing which completions receive useful rewards.",
          "Raise only the completion token budget for the same rollout prompts and seed.",
          "Check termination, reward spread and token cost. Confirm gains on matched practice answers."),
    _Pair("reward_length", _REWARDS, ("train/completions/mean_length", "train/response_length/mean"),
          "The reward function may be sensitive to response length.",
          "Vary only the response limit and rescore the same prompts with the original reward function.",
          "Compare correctness and tokens per correct answer. Inspect changes in termination."),
    _Pair("reward_spread", ("train/frac_reward_zero_std",), ("train/reward_std", *_REWARDS),
          "Tied scores within a prompt group may leave little signal for policy updates.",
          "Increase only the number of samples per prompt on a fixed set of prompts.",
          "Check within-prompt reward spread, practice accuracy and rollout cost."),
    _Pair("policy_clipping", ("train/actor/pg_clipfrac", "train/clip_ratio/region_mean"),
          ("train/actor/kl", "train/kl", "train/actor/entropy", "train/entropy"),
          "Larger policy updates may be changing how often the clipping rule applies.", _RATE,
          "Compare clipping at matched steps alongside reward variance and practice accuracy."),
    _Pair("gradient_loss", _LOSS, _GRAD,
          "Difficult minibatches or unstable updates could affect loss and gradient magnitude.", _RATE,
          "Compare loss and gradient peaks at matched steps. Reject nonfinite loss or new practice failures."),
    _Pair("training_throughput", _THROUGHPUT, _TIME + ("train/gpu/memory_gib", "train/perf/max_memory_allocated_gb"),
          "Batch shape may affect step duration and device memory demand.", _STEPS, _SPEED),
    _Pair("rollout_time", _TIME, ("train/timing_s/gen", "train/timing_s/update_actor", "train/timing_s/update_critic"),
          "One phase may account for much of the variation in step duration.", _STEPS, _SPEED),
)


def _finite(value):
    return type(value) in (int, float) and -1e308 <= value <= 1e308


def _clean(raw, unit):
    by_step = {}
    for point in raw if isinstance(raw, (tuple, list)) else ():
        if not isinstance(point, (tuple, list)) or len(point) < 2:
            continue
        x, value = point[:2]
        if type(x) not in (float, int) or not 0 <= x < 2**53 or int(x) != x:
            continue
        if (not _finite(value) or unit == "ratio" and not 0 <= value <= 1
                or unit == "%" and not 0 <= value <= 100):
            by_step.pop(x, None)
        else:
            by_step[int(x)] = value
    return by_step


def _center(values):
    # Scale first so covariance products stay finite for very small or large numbers.
    scale = max(map(abs, values)) or 1
    scaled = [v / scale for v in values]
    center = math.fsum(scaled) / len(values)
    return [v - center for v in scaled]


def coefficient(points):
    """Pearson r on six or more distinct, already aligned points. A constant series has no r."""
    if len(points) < 6 or any(not isinstance(row, (tuple, list)) or len(row) != 3 or not all(map(_finite, row))
                              for row in points):
        return None
    if len({row[0] for row in points}) != len(points):
        return None
    return _pearson(points)


def _pearson(points):
    a, b = (_center([row[index] for row in points]) for index in (1, 2))
    scale = math.hypot(*a) * math.hypot(*b)
    if not scale:
        return None
    result = math.fsum(x * y for x, y in zip(a, b, strict=True)) / scale
    return min(1.0, max(-1.0, result))


def _finding(code, primary, secondary, points, at, title, detail, hypothesis, experiment, guardrail, correlation=None):
    labels = INFERENCE if primary in INFERENCE else _TRAINING
    name, unit = labels[primary]
    other, other_unit = labels.get(secondary, (None, ""))
    return dict(code=code, primary=primary, primaryLabel=name, primaryUnit=unit, secondary=secondary,
                secondaryLabel=other, secondaryUnit=other_unit, title=title, detail=detail, hypothesis=hypothesis,
                experiment=experiment, guardrail=guardrail, severity="warning" if correlation is None else "info",
                at=at, n=len(points), points=points, correlation=correlation)


def _aligned(data, a, b):
    left, right = data.get(a, {}), data.get(b, {})
    return [[step, left[step], right[step]] for step in sorted(left.keys() & right.keys())[-_WINDOW:]]


def _divergence(data):
    # Only compare actual validation steps. A sparse evaluation has no implied intermediate values.
    for a, b in (("validate/loss", "train/loss"), ("validate/gpt_loss", "train/gpt_loss"),
                 ("validate/eval gpt_loss", "train/gpt_loss")):
        points = _aligned(data, a, b)
        if len(points) < 3 or points[-1][0] != max(data[a]):
            continue
        best, low, train = min(points, key=lambda p: p[1])
        last, current, now = points[-1]
        if (best == 0 or low != min(data[a].values()) or now >= train
                or min(points[-2][1], current) <= low + abs(low) * plan.CLEAR):
            continue
        return _finding(
            "validation_divergence", a, b, points, last, "Validation loss rose while training loss fell",
            f"From step {best} to {last}, validation loss rose from {low:.5g} to {current:.5g} "
            f"while training loss fell from {train:.5g} to {now:.5g}.",
            "Later updates may fit training examples at the expense of generalization.",
            f"Compare a run stopped at step {best} with step {last}. Keep the model, seed, splits and other settings fixed.",
            _PRACTICE,
        )


def _association(data, labels, pair):
    for a, b in product(pair.primary, pair.secondary):
        points = _aligned(data, a, b)
        r = coefficient(points)
        if r is None or abs(r) < .75:
            continue
        # An isolated extreme can produce |r| near 1 even for two otherwise flat signals.
        # Check that the direction survives dropping the most influential joint deviation.
        x, y = (_center([p[index] for p in points]) for index in (1, 2))
        peak = max(range(len(points)), key=lambda i: abs(x[i] * y[i]))
        rest = points[:peak] + points[peak + 1:]
        # Six original pairs leave just five. Evaluate the same Pearson statistic on this
        # sensitivity subset without lowering the minimum support for displayed correlations.
        other = _pearson(rest)
        if other is None or other * math.copysign(1, r) < .5:
            continue
        first, second = labels[a][0], labels[b][0]
        title = f"{first} and {_sentence(second)} " + ("move together" if r > 0 else "move in opposite directions")
        detail = (f"Pearson r = {r:+.2f} across {len(points)} matched readings. "
                  "Shared trends or changes in workload can create this association.")
        return _finding(pair.code, a, b, points, points[peak][0], title, detail,
                        pair.hypothesis, pair.experiment, pair.guardrail, r)


def _alert(key, readings, labels, drop, experiment, guardrail):
    points = [[x, readings[x], None] for x in sorted(readings)[-_WINDOW:]]
    label, unit = labels[key]
    floor = 2 if key == "waiting" else 1 if unit == "ms" else 0
    # Compare with earlier measurements only. A warning marks the most recent qualifying event.
    for index in range(len(points) - 1, 4, -1):
        at, value, _ = points[index]
        baseline = [p[1] for p in points[max(0, index - 12):index]]
        center = median(baseline)
        mad = median([abs(v - center) for v in baseline])
        delta = center - value if drop else value - center
        if delta <= max(floor, abs(center) * .4, 5 * mad):
            continue
        kind = "drop" if drop else "spike"
        detail = f"The reading was {value:.5g}. The previous {len(baseline)} readings had a median of {center:.5g}."
        return _finding(f"{kind}_{key.replace('/', '_')}", key, None, points, at, f"{label} {kind}", detail,
                        "A workload change or a transient event could explain this reading. Check whether it repeats.",
                        experiment, guardrail)


def analyze(domain, series):
    """Return up to six checks on at most 120 aligned observations each, in priority order."""
    if domain == "training":
        labels, pairs = _TRAINING, _TRAINING_PAIRS
        alerts = ((False, (*_GRAD, *_LOSS, "validate/loss", "train/kl", "train/actor/kl"), _RATE, _PRACTICE),
                  (True, _THROUGHPUT, _STEPS, _SPEED), (False, _TIME, _STEPS, _SPEED))
    elif domain == "inference":
        labels, pairs = INFERENCE, _INFERENCE_PAIRS
        alerts = ((False, ("ttftP95Ms", "queueP95Ms", "e2eP95Ms", "tpotP95Ms", "itlP95Ms", "waiting", "preemptionsPerSecond", "failedPerSecond", "queueMeanMs", "requestMeanMs"), _LOAD, _SERVICE),
                  (True, ("outputTokensPerSecond", "requestsPerSecond"), _LOAD, _SERVICE))
    else:
        return []
    requested = {"validate/loss", "validate/gpt_loss", "validate/eval gpt_loss"} if domain == "training" else set()
    for pair in pairs:
        requested.update(chain(pair.primary, pair.secondary))
    for _, keys, _, _ in alerts:
        requested.update(keys)
    data = {key: _clean(series[key], labels[key][1]) for key in requested if key in series}
    results = []
    if domain == "training" and (divergence := _divergence(data)):
        results.append(divergence)
    related = [row for pair in pairs if (row := _association(data, labels, pair))]
    if related and related[0]["code"] == "queue_latency":
        results.append(related.pop(0))
    for drop, keys, experiment, guardrail in alerts:
        for key in keys:
            if key in data and (alert := _alert(key, data[key], labels, drop, experiment, guardrail)):
                results.append(alert)
    return (results + related)[:6]
