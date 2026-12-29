"""A live GPU hypothesis needs four independent low-to-high comparisons."""

import json
import math
from copy import deepcopy

import pytest

from bluefold import benchmark_metrics, gpu_experiment

REFERENCE = "a" * 64
CODES = ("queue", "prefill", "decode_traffic", "memory_capacity", "thermal_clock")


def _card(high):
    def metric(low, busy):
        return dict(count=4, mean=busy if high else low)

    return dict(name="private-device-name", samples=4, reference=REFERENCE, totalMemoryMiB=10_000,
                peakMemoryMiB=9700 if high else 8000, meanUtilization=80, temperatureC=metric(65, 83),
                smClockMHz=metric(1600, 1360), memoryBusy=metric(40, 85))


def _level(code, level):
    high = level == 4
    first = 170 if high else 90
    queue = 70 if high and code == "queue" else 10
    gap = 24 if high else 12
    rows = [dict(side=side, case=i, attempt=0, status="passed", elapsedMs=first + gap + 5,
                 ttftMs=first, serverTtftMs=first - 10, serverQueueMs=queue, textChunks=2,
                 maxTextGapMs=gap, lastTextMs=first + gap)
            for i in range(8) for side in ("before", "after")]
    summary = benchmark_metrics.summarize(rows, 8, 1, 1, 1)
    for side in ("before", "after"):
        summary[side]["gpu"] = dict(samples=4, identityComplete=True, devices=[_card(high)])
    return dict(level=level, summary=summary)


def _sweeps(code, levels=(1, 4)):
    original = dict(optimization=dict(levels=[_level(code, level) for level in levels]))
    return original, deepcopy(original)


def _point(run, side="after", level=-1):
    return run["optimization"]["levels"][level]["summary"][side]


def _check(runs, code):
    return gpu_experiment.check(*runs, code, REFERENCE)


@pytest.mark.parametrize("code", CODES)
@pytest.mark.parametrize("levels", [(1, 4), (1, 2, 4)])
def test_repeated_pattern_across_both_arms(code, levels):
    runs = _sweeps(code, levels)
    saved = deepcopy(runs)
    result = _check(runs, code)
    assert result["status"] == "consistent"
    assert runs == saved
    encoded = json.dumps(result, allow_nan=False)
    assert REFERENCE not in encoded and "private-device-name" not in encoded


@pytest.mark.parametrize("run,side", [(0, "before"), (0, "after"), (1, "before"), (1, "after")])
@pytest.mark.parametrize("code", CODES)
def test_a_single_disagreeing_comparison_cannot_be_outvoted(code, run, side):
    runs = _sweeps(code)
    high = _point(runs[run], side)
    high.update(deepcopy(_point(runs[run], side, 0)))
    assert _check(runs, code)["status"] == "not_reproduced"


@pytest.mark.parametrize("field,value", [
    ("p95TtftMs", 110),  # A 20 ms increase from 90 ms falls short of 25 percent.
    ("p95ServerQueueMs", 14),  # A 40 percent increase from 10 ms falls short of 5 ms.
])
def test_queue_rise_must_clear_absolute_and_relative_thresholds(field, value):
    runs = _sweeps("queue")
    _point(runs[1])[field] = value
    assert _check(runs, "queue")["status"] == "not_reproduced"


def test_prefill_cannot_be_confirmed_by_queue_growth():
    runs = _sweeps("queue")
    assert _check(runs, "prefill")["status"] == "not_reproduced"


@pytest.mark.parametrize("code,field", [
    ("queue", "ttftCount"), ("queue", "serverQueueCount"),
    ("prefill", "ttftCount"), ("prefill", "serverQueueCount"), ("prefill", "serverTtftCount"),
    ("decode_traffic", "gapCount"),
])
def test_incomplete_timing_coverage_is_inconclusive_even_with_a_saved_percentile(code, field):
    runs = _sweeps(code)
    _point(runs[0], "before", 0)[field] = 7
    assert _check(runs, code)["status"] == "inconclusive"


@pytest.mark.parametrize("fault", ["missing", "interrupted", "wrong", "multiple", "sample_count"])
def test_each_observation_needs_a_single_complete_matching_gpu(fault):
    runs = _sweeps("queue")
    point = _point(runs[1], "before", 0)
    gpu = point["gpu"]
    if fault == "missing":
        del point["gpu"]
    elif fault == "interrupted":
        gpu["identityComplete"] = False
    elif fault == "wrong":
        gpu["devices"][0]["reference"] = "b" * 64
    elif fault == "multiple":
        gpu["devices"].append(dict(_card(False), reference="b" * 64))
    else:
        gpu["devices"][0]["samples"] = 3
    assert _check(runs, "queue")["status"] == "inconclusive"


@pytest.mark.parametrize("code,field", [
    ("decode_traffic", "memoryBusy"), ("thermal_clock", "temperatureC"), ("thermal_clock", "smClockMHz"),
])
@pytest.mark.parametrize("bad", [dict(count=3), dict(mean=None), dict(mean=math.nan), dict(mean=True)])
def test_partial_or_non_numeric_card_statistics_are_inconclusive(code, field, bad):
    runs = _sweeps(code)
    _point(runs[0])["gpu"]["devices"][0][field].update(bad)
    assert _check(runs, code)["status"] == "inconclusive"


@pytest.mark.parametrize("code,field,value", [
    ("memory_capacity", "totalMemoryMiB", 10_100),
    ("memory_capacity", "peakMemoryMiB", 10_001),
    ("thermal_clock", "meanUtilization", 68),
    ("thermal_clock", "meanUtilization", 98),
])
def test_capacity_and_clock_comparisons_need_a_stable_reference(code, field, value):
    runs = _sweeps(code)
    _point(runs[1])["gpu"]["devices"][0][field] = value
    assert _check(runs, code)["status"] == "inconclusive"


@pytest.mark.parametrize("code", ["decode_traffic", "memory_capacity", "thermal_clock"])
def test_two_samples_do_not_establish_a_host_trend(code):
    runs = _sweeps(code)
    gpu = _point(runs[1])["gpu"]
    card = gpu["devices"][0]
    gpu["samples"] = card["samples"] = 2
    for metric in ("temperatureC", "smClockMHz", "memoryBusy"):
        card[metric]["count"] = 2
    assert _check(runs, code)["status"] == "inconclusive"


def test_same_extremes_are_required_even_when_middle_loads_are_available():
    runs = _sweeps("queue", (1, 2, 4))
    runs[1]["optimization"]["levels"][-1]["level"] = 8
    assert _check(runs, "queue")["status"] == "inconclusive"


def test_decode_reports_text_chunk_gap_and_memory_activity_separately():
    runs = _sweeps("decode_traffic")
    _point(runs[1])["gpu"]["devices"][0]["memoryBusy"]["mean"] = 40
    result = _check(runs, "decode_traffic")
    assert result["status"] == "not_reproduced"
    assert (result["low"], result["high"]) == (1, 4)
    # A high median can coexist with one failed replication.
    assert [(r["unit"], r["low"], r["high"]) for r in result["rows"]] == [("ms", 12, 24), ("%", 40, 85)]


@pytest.mark.parametrize("code,signals", [
    ("decode_traffic", ["tpotP95Ms", "dramActive"]),
    ("decode_traffic", ["itlP95Ms", "memoryBusy"]),
    ("queue", ["ttftP95Ms", "waiting"]),
    ("prefill", ["ttftP95Ms", "prefillP95Ms"]),
    ("memory_capacity", ["usedMemoryMiB", "totalMemoryMiB", "kvCachePct"]),
])
def test_live_replay_proxies_cannot_confirm_or_refute_original_signals(code, signals):
    runs = _sweeps(code)
    result = gpu_experiment.replay(*runs, code, REFERENCE, signals)
    assert result["status"] == "inconclusive" and result["rows"] and "proxies" in result["reason"]
    assert gpu_experiment.replay(*runs, code, REFERENCE, None)["status"] == "inconclusive"


def test_live_replay_server_queue_needs_server_ttft_instead_of_client_first_text():
    runs = _sweeps("queue")
    signals = ["ttftP95Ms", "queueP95Ms"]
    matched = gpu_experiment.replay(*runs, "queue", REFERENCE, signals)
    assert matched["status"] == "consistent" and matched["rows"][0]["label"] == "Server first token P95"
    _point(runs[0])["serverTtftCount"] = 0
    assert gpu_experiment.replay(*runs, "queue", REFERENCE, signals)["status"] == "inconclusive"
