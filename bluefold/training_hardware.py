"""Summarize logged training hardware without probing a host or matching by row position."""

from statistics import median

from . import logs

# Map explicit source units to display units. Keep aggregate throughput and allocator
# peaks separate from per-GPU throughput and current device-wide memory use.
_FIELDS = {
    "gpu/utilization_pct": ("gpuUtilizationPct", 1),
    "gpu/memory_gib": ("memoryUsedGiB", 1),
    "gpu/memory_used_mib": ("memoryUsedGiB", 1 / 1024),
    "gpu/memory_total_gib": ("memoryTotalGiB", 1),
    "gpu/memory_total_mib": ("memoryTotalGiB", 1 / 1024),
    "gpu/memory_used_pct": ("memoryPct", 1),
    "gpu/memory_usage": ("memoryPct", 100),
    "gpu/memory_busy_pct": ("memoryBusyPct", 1),
    "gpu/power_w": ("powerWatts", 1),
    "gpu/temperature_c": ("temperatureC", 1),
    "gpu/sm_clock_mhz": ("smClockMHz", 1),
    "gpu/sample_age_s": ("sampleAgeSeconds", 1),
    "perf/max_memory_allocated_gb": ("peakAllocatedGiB", 1),
    "perf/max_memory_reserved_gb": ("peakReservedGiB", 1),
    "tokens_per_second": ("tokensPerSecond", 1),
    "perf/throughput": ("tokensPerGpuSecond", 1),
    "samples_per_second": ("samplesPerSecond", 1),
    "perf/total_num_tokens": ("batchTokens", 1),
    "step_time": ("stepSeconds", 1),
    "step_time_ms": ("stepSeconds", .001),
    "timing_s/step": ("stepSeconds", 1),
    "perf/time_per_step": ("stepSeconds", 1),
    "timing_s/communication": ("communicationSeconds", 1),
    "communication_time_ms": ("communicationSeconds", .001),
    "timing_s/data": ("dataSeconds", 1),
    "data_time_ms": ("dataSeconds", .001),
}
_LABELS = {
    "gpuUtilizationPct": ("GPU busy", "%"), "memoryPct": ("VRAM used", "%"),
    "memoryUsedGiB": ("Used memory", "GiB"), "memoryTotalGiB": ("GPU capacity", "GiB"),
    "memoryBusyPct": ("Memory busy", "%"), "powerWatts": ("Power", "W"),
    "temperatureC": ("Temperature", "°C"), "smClockMHz": ("SM clock", "MHz"),
    "peakAllocatedGiB": ("Peak allocated", "GiB"), "peakReservedGiB": ("Peak reserved", "GiB"),
    "stepSeconds": ("Step time", "s"), "communicationSeconds": ("Communication", "s"),
    "dataSeconds": ("Data wait", "s"), "communicationPct": ("Communication / step", "%"),
    "dataPct": ("Data wait / step", "%"), "batchTokens": ("Batch tokens", "tokens"),
    "tokensPerSecond": ("Token rate", "tok/s"), "tokensPerGpuSecond": ("Per GPU", "tok/s/GPU"),
    "samplesPerSecond": ("Sample rate", "samples/s"), "sampleAgeSeconds": ("Sample age", "s"),
}
_RATES = ("tokensPerSecond", "tokensPerGpuSecond", "samplesPerSecond")


def _window(values, keys, latest):
    """Take up to twelve complete reports, aligned by optimizer step without interpolation."""
    if any(k not in values for k in keys):
        return None
    common = set.intersection(*(set(values[k]) for k in keys))
    count = min(12, len(common) // 2 * 2)
    if count < 6 or max(common) != latest:
        return None
    steps = sorted(common)[-count:]
    rows = [tuple(values[k][step] for k in keys) for step in steps]
    half = count // 2
    signals = []
    for k, col in zip(keys, zip(*rows, strict=True), strict=True):
        label, unit = _LABELS[k]
        signals.append(dict(key=k, label=label, unit=unit, before=median(col[:half]), after=median(col[half:])))
    return dict(n=count, signals=signals, firstStep=steps[0], lastStep=steps[-1]), rows[half:]


def _diagnose(values, settings, latest):
    batch = settings.get("batch")
    if type(batch) is not int or not 1 <= batch <= 4096:
        batch = None
    rate = next((k for k in _RATES if k in values and latest in values[k]), None)
    if aligned := _window(values, ("memoryPct",), latest):
        facts, recent = aligned
        if all(v >= 92 for v, in recent):
            change = dict(batch=batch // 2) if batch and batch > 1 else None
            if rate and (paired := _window(values, ("memoryPct", rate), latest)) and paired[0]["n"] == facts["n"]:
                facts = paired[0]
            return dict(**facts, code="hardware_memory", title="Limited GPU memory headroom",
                        observation="VRAM use reached 92% or more in every recent reading.",
                        alternative="Other processes or memory reserved by the allocator can raise usage.",
                        experiment=("Halve the batch size, rounding down. Hold sequence length, precision and seed fixed."
                                    if change else "Repeat the same batch on an isolated GPU. Record peak allocated and reserved memory."),
                        check="Compare peak VRAM and tokens per second at equal token counts. Reject new practice failures.",
                        change=change)
    for key, name, test in (
        ("communicationPct", "Communication",
         "Change only the gradient synchronization bucket size in a short distributed replay."),
        ("dataPct", "Data wait", "Change only the number of loader workers. Fix storage, sample order and sequence lengths."),
    ):
        aligned = _window(values, (key, "stepSeconds"), latest)
        if not aligned:
            continue
        facts, recent = aligned
        time = facts["signals"][1]["before"]
        if time <= 0 or not all(pct >= 30 and dt >= 1.2 * time for pct, dt in recent):
            continue
        return dict(**facts, code="hardware_" + key[:-3], title=name + " coincides with slower steps",
                    observation=name + " time reached at least 30% of each recent step as step duration rose by at least 20%.",
                    alternative="Timers may overlap computation. A longer sequence mix can also slow training.",
                    experiment=test,
                    check="Compare step time and this timer at equal batch tokens. Inspect overlap in a trace and check practice scores.",
                    change=None)
    if rate and (aligned := _window(values, ("gpuUtilizationPct", "memoryPct", rate), latest)):
        facts, recent = aligned
        baseline = facts["signals"][2]["before"]
        if baseline > 0 and all(busy <= 50 and memory <= 50 and 0 < speed <= .8 * baseline for busy, memory, speed in recent):
            change = dict(batch=batch * 2) if batch and batch <= 2048 else None
            return dict(**facts, code="hardware_batch", title="GPU activity is low as throughput falls",
                        observation="Reported throughput fell by at least 20% with GPU activity and VRAM use at or below 50%.",
                        alternative="Data stalls, padding or synchronization may be limiting GPU work.",
                        experiment=("Test twice the batch size in a short run. Stop if memory headroom disappears."
                                    if change else "Profile loader wait and collective time before changing batch size."),
                        check="Compare throughput and peak VRAM at equal token counts. Check for new failures on the same practice rows.",
                        change=change)


def measurements(validated):
    """Full-resolution training counters, before chart downsampling."""
    values, ambiguous = {}, set()
    latest = None
    for _, phase, name, _, points in validated:
        if phase != "train":
            continue
        if name in ("loss", "gpt_loss", "loss_mean") or name in _FIELDS:
            latest = max(latest or 0, points[-1][0])
        if name not in _FIELDS:
            continue
        key, factor = _FIELDS[name]
        if key in values:
            ambiguous.add(key)
        values[key] = {step: value * factor for step, value in points if 0 <= value <= 1e15}
    for key in ambiguous:
        del values[key]

    for key, a, b in (("memoryPct", "memoryUsedGiB", "memoryTotalGiB"),
                      ("communicationPct", "communicationSeconds", "stepSeconds"),
                      ("dataPct", "dataSeconds", "stepSeconds")):
        if a not in values or b not in values or key in ambiguous:
            continue
        if key == "memoryPct" and len(set(values[b].values())) > 1:
            ambiguous.add(key)
            values.pop(key, None)
            continue
        ratios = {s: v / values[b][s] * 100 for s, v in values[a].items()
                  if s in values[b] and 0 < values[b][s] and v <= values[b][s]}
        if key in values:
            if any(s not in ratios or abs(values[key][s] - ratios[s]) > 1
                   for s in values[key].keys() & values[a].keys() & values[b].keys()):
                del values[key]
                ambiguous.add(key)
        else:
            values[key] = ratios
    return values, ambiguous, latest


def analyze(validated, settings):
    """One run only. Ignore validation, final test and unscoped host memory."""
    values, ambiguous, latest = measurements(validated)
    metrics = []
    for key, (label, unit) in _LABELS.items():
        if points := values.get(key):
            last = max(points)
            metrics.append(dict(key=key, label=label, unit=unit, count=len(points), lastStep=last, last=points[last],
                                min=min(points.values()), max=max(points.values()),
                                points=[list(p) for p in logs.fewer(sorted(points.items()), most=120)]))
    return dict(metrics=metrics, ambiguous=len(ambiguous), diagnosis=_diagnose(values, settings, latest))


def summary(report):
    """The optional agent only receives static keys and finite values. Do not include paths or source tags."""
    result = {m["key"]: dict(step=m["lastStep"], value=m["last"], unit=m["unit"]) for m in report["metrics"]}
    if diagnosis := report["diagnosis"]:
        result["screen"] = {k: diagnosis[k] for k in ("code", "signals", "n", "firstStep", "lastStep")}
    return result
