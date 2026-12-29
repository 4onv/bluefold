"""Check a preselected load-sensitive pattern separately from the winning service setting."""

import re
from statistics import median

from . import gpu_diagnosis

# Benchmarks have request timings and sampled host readings. Keep proxy labels explicit.
_LABELS = {
    "queue": (("First text P95", "ms"), ("Server queue P95", "ms")),
    "prefill": (("First text P95", "ms"), ("Server first token P95", "ms"), ("Server queue P95", "ms")),
    "decode_traffic": (("Longest text gap P95", "ms"), ("Mean memory busy", "%")),
    "memory_capacity": (("Peak VRAM", "MiB"), ("Visible capacity", "MiB")),
    "thermal_clock": (("Mean SM clock", "MHz"), ("Mean temperature", "°C"), ("Mean GPU busy", "%")),
}
_NOTES = {
    "queue": "Compare server queue time with client first text. Require per-request queue timings and streaming.",
    "prefill": "Server first-token time is a proxy. Check prefill time and cache hits separately in Live monitor.",
    "decode_traffic": "Text chunks can contain several tokens. Check per-token traffic in a kernel profile.",
    "memory_capacity": "Reserved memory can grow without allocation failures. Check KV cache and rejection counts.",
    "thermal_clock": "Start at comparable temperatures and inspect throttle flags to distinguish heat from power limits.",
}


def _valid(value, maximum=1e12):
    return type(value) in (int, float) and 0 <= value <= maximum


def _card(gpu):
    if not isinstance(gpu, dict) or gpu.get("identityComplete") is not True:
        return None
    samples, devices = gpu.get("samples"), gpu.get("devices")
    if type(samples) is not int or samples < 1 or not isinstance(devices, list) or len(devices) != 1:
        return None
    card = devices[0]
    if (not isinstance(card, dict) or type(card.get("samples")) is not int or card["samples"] != samples
            or not isinstance(card.get("reference"), str) or not re.fullmatch("[0-9a-f]{64}", card["reference"])):
        return None
    return card


def hardware(original, repeat, reference):
    """Inspect every load, even when the recommended setting is the baseline itself."""
    complete = True
    for record in (original, repeat):
        for level in record["optimization"]["levels"]:
            for side in ("before", "after"):
                card = _card(level["summary"][side].get("gpu"))
                if card is None:
                    complete = False
                elif card["reference"] != reference:
                    return dict(status="changed", reason="At least one measured load showed a different GPU from the monitored device.")
    if not complete:
        return dict(status="inconclusive", reason="Both arms need uninterrupted single-device samples at every load in both sweeps.")
    return dict(status="matched", reason="Only the monitored GPU was observed at every load in both sweeps. "
                "Host samples cannot establish which device served a request.")


def _read(summary, side, reference, code, server_first):
    point = summary[side]
    card = _card(point.get("gpu"))
    if not card or card["reference"] != reference:
        return None
    samples = card["samples"]

    def timing(metric, count):
        expected = summary.get("expected")
        if (type(expected) is int and expected > 0 and type(point.get(count)) is int
                and point[count] == expected and _valid(point.get(metric))):
            return point[metric]

    def activity(metric, limit):
        stats = card.get(metric) or {}
        if (type(stats.get("count")) is int and stats["count"] == samples and _valid(stats.get("mean"), limit)):
            return stats["mean"]

    if code in ("queue", "prefill"):
        first = timing("p95ServerTtftMs", "serverTtftCount") if server_first else timing("p95TtftMs", "ttftCount")
        queue = timing("p95ServerQueueMs", "serverQueueCount")
        if code == "queue":
            return first, queue
        return first, timing("p95ServerTtftMs", "serverTtftCount"), queue
    if samples < 3:
        return None
    if code == "decode_traffic":
        return timing("p95MaxTextGapMs", "gapCount"), activity("memoryBusy", 100)
    if code == "memory_capacity":
        peak, total = card.get("peakMemoryMiB"), card.get("totalMemoryMiB")
        if _valid(total) and total and _valid(peak, total):
            return peak, total
    if code == "thermal_clock" and _valid(card.get("meanUtilization"), 100):
        return activity("smClockMHz", 100_000), activity("temperatureC", 255), card["meanUtilization"]


def _supports(code, pairs):
    if code == "prefill" and pairs[2][1] - pairs[2][0] >= 5:
        return False
    # Apply the live thresholds to the named proxies. No inferred counters.
    return gpu_diagnosis.matches(code, pairs)


def replay(original, repeat, code, reference, signals):
    """Never treat text chunks, client timings or memory activity as a different signal."""
    if not gpu_diagnosis.valid_signals(code, signals):
        return dict(status="inconclusive", reason="The original live signal names are unavailable. Start from Live monitor.")
    queue = signals == ["ttftP95Ms", "queueP95Ms"]
    result = check(original, repeat, code, reference, server_first=queue)
    if queue or code == "thermal_clock" or (code == "memory_capacity" and len(signals) == 2):
        return result
    # Retain proxy measurements for inspection, but never infer a positive or negative reproduction.
    result.update(status="inconclusive", reason="The sweep cannot measure the original combination of " +
                  ", ".join(gpu_diagnosis.INFERENCE[k][0] for k in signals) +
                  ". Any rows shown are proxies. Recheck these signals in Live monitor at each load.")
    return result


def check(original, repeat, code, reference, *, server_first=False):
    """Use both arms at preselected extremes, regardless of the recommendation or winning goal."""
    note = "Check the server queue and first-token times on both arms." if server_first else _NOTES[code]

    def unknown(reason):
        return dict(status="inconclusive", reason=reason + " " + note)

    trials = []
    capacities = set()
    try:
        low = original["optimization"]["levels"][0]["level"]
        high = original["optimization"]["levels"][-1]["level"]
        for record in (original, repeat):
            levels = record["optimization"]["levels"]
            if low >= high or (levels[0]["level"], levels[-1]["level"]) != (low, high):
                return unknown("Repeat the same low and high loads.")
            for side in ("before", "after"):
                values = [_read(row["summary"], side, reference, code, server_first) for row in (levels[0], levels[-1])]
                if any(not row or None in row for row in values):
                    return unknown("The two sweeps lack complete measurements on the monitored GPU at both loads.")
                pairs = list(zip(*values, strict=True))
                if code == "thermal_clock" and (min(pairs[2]) < 70 or abs(pairs[2][1] - pairs[2][0]) > 10):
                    return unknown("Compare clocks only at similar, sustained GPU activity.")
                if code == "memory_capacity":
                    capacities.update(pairs[1])
                trials.append(pairs)
    except (KeyError, TypeError, AttributeError, IndexError, ValueError):
        return unknown("The required benchmark evidence is incomplete.")
    if len(capacities) > 1:
        return unknown("Visible GPU capacity changed between measurements.")
    hits = sum(_supports(code, trial) for trial in trials)
    labels = (("Server first token P95", "ms"), _LABELS[code][1]) if server_first else _LABELS[code]
    rows = [dict(label=label, unit=unit, low=median(t[i][0] for t in trials), high=median(t[i][1] for t in trials))
            for i, (label, unit) in enumerate(labels)]
    return dict(status="consistent" if hits == 4 else "not_reproduced", low=low, high=high, rows=rows,
                reason=f"The predicted change appeared in {hits} of 4 paired comparisons across both sweeps. " + note)
