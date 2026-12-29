"""Live GPU triage only compares recent, aligned readings from the selected device."""

import json
import math
from collections import deque

import pytest

from bluefold import gpu_diagnosis, inference_live, metric_loop

DEVICE = "private-gpu-uuid"
OTHER = "other-device"
START = 1_750_000_000_000


def history(engine=None, gpu=None, size=6):
    def point(values, index):
        return {k: v[index >= size // 2] for k, v in (values or {}).items()}

    return deque((START + i * 2000, point(engine, i), {DEVICE: point(gpu, i)}) for i in range(size))


def test_queue_summary_and_agent_packet_exclude_private_content():
    rows = history(dict(waiting=(1, 5), ttftP95Ms=(100, 230), private=(123, 456)), size=8)
    rows[-1][1]["waiting"] = 900
    result = gpu_diagnosis.analyze(rows, DEVICE)
    assert result["code"] == "queue" and result["component"] == "scheduler"
    assert result["at"] == rows[-1][0] and result["n"] == 8
    assert result["primary"] == "ttftP95Ms" and result["secondary"] == "waiting"
    assert result["signals"][0] == dict(key="ttftP95Ms", label="First token P95", unit="ms", before=100, after=230)
    assert "private" not in json.dumps(result)
    result["signals"][0].update(label="private", unit="private")
    result.update(title="private", observation="private", alternative="private", experiment="private")
    assert gpu_diagnosis.evidence(result) == dict(
        code="queue", test="concurrency", n=8, signals=[
            dict(key="ttftP95Ms", before=100, after=230),
            dict(key="waiting", before=1, after=5),
        ])
    for invalid in (dict(code="private"), dict(n=True), dict(n=90), dict(test="private"), dict(signals=None)):
        assert gpu_diagnosis.evidence(dict(result, **invalid)) is None
    for invalid in (dict(key="private"), dict(before=math.nan), dict(after="private"), dict(after=True)):
        modified = [dict(result["signals"][0], **invalid), result["signals"][1]]
        assert gpu_diagnosis.evidence(dict(result, signals=modified)) is None


@pytest.mark.parametrize("engine,gpu,code,component,secondary", [
    (dict(ttftP95Ms=(20, 75), waiting=(1, 3), queueP95Ms=(1, 23)), {}, "queue", "scheduler", "queueP95Ms"),
    (dict(ttftP95Ms=(20, 75), waiting=(1, 3), prefillP95Ms=(7, 55)), {}, "prefill", "compute", "prefillP95Ms"),
    (dict(tpotP95Ms=(5, 10)), dict(dramActive=(40, 88)), "decode_traffic", "memory", "dramActive"),
    (dict(itlP95Ms=(5, 10)), dict(memoryBusy=(40, 88)), "decode_traffic", "memory", "memoryBusy"),
    (dict(kvCachePct=(70, 97)), dict(usedMemoryMiB=(970, 970), totalMemoryMiB=(1000, 1000)),
     "memory_capacity", "memory", "totalMemoryMiB"),
    (dict(running=(3, 3)), dict(smClockMHz=(1400, 1100), temperatureC=(65, 82), utilization=(90, 93)),
     "thermal_clock", "power", "temperatureC"),
])
def test_service_and_device_hypotheses(engine, gpu, code, component, secondary):
    result = gpu_diagnosis.analyze(history(engine, gpu), DEVICE)
    assert result["code"] == code and result["test"] == "concurrency"
    assert result["component"] == component and result["secondary"] == secondary
    assert result["alternative"] and result["observation"] and result["verification"]
    assert "concurrency" in result["experiment"] and "lost passes" in result["verification"]
    assert gpu_diagnosis.evidence(result)["code"] == code
    if code == "decode_traffic":
        assert "cannot establish bandwidth" in result["observation"]


def test_device_only_isolation_never_suggests_an_endpoint():
    rows = history(gpu=dict(usedMemoryMiB=(750, 980), totalMemoryMiB=(1000, 1000)), size=120)
    result = gpu_diagnosis.analyze(list(rows)[:66], DEVICE)
    assert result["code"] == "memory_capacity" and result["test"] == "isolate" and result["n"] == 12
    assert gpu_diagnosis.analyze(rows, DEVICE)["code"] == "unknown"  # Already at a steady plateau.


@pytest.mark.parametrize("engine,gpu", [
    ({}, {}),
    (dict(waiting=(1, 10)), dict(utilization=(0, 100))),
    (dict(ttftP95Ms=(100, 105), waiting=(1, 10)), {}),
    (dict(tpotP95Ms=(10, 25)), dict(dramActive=(97, 98))),
    (dict(tpotP95Ms=(10, 25)), dict(usedMemoryMiB=(200, 350), totalMemoryMiB=(1000, 1000))),
    (dict(decodeP95Ms=(100, 300)), dict(dramActive=(10, 90))),
    ({}, dict(usedMemoryMiB=(500, 960), totalMemoryMiB=(500, 1000))),
    ({}, dict(usedMemoryMiB=(500, 1100), totalMemoryMiB=(1000, 1000))),
    ({}, dict(smClockMHz=(1400, 1100), temperatureC=(65, 82), utilization=(90, 10))),
    ({}, dict(smClockMHz=(1400, 1390), temperatureC=(65, 82), utilization=(90, 95))),
])
def test_high_activity_or_incomplete_evidence_cannot_identify_a_bottleneck(engine, gpu):
    result = gpu_diagnosis.analyze(history(engine, gpu), DEVICE)
    assert result["code"] == "unknown" and result["test"] == "collect" and result["component"] is None
    assert not result["signals"] and gpu_diagnosis.evidence(result) is None


def test_readings_must_change_together_on_the_same_device():
    rows = history(dict(tpotP95Ms=(10, 25)), dict(dramActive=(20, 85)))
    for i, (_, engine, devices) in enumerate(rows):
        devices[OTHER] = dict(dramActive=50, tpotP95Ms=30)
        engine["dramActive"] = 30
        if i % 2:
            devices[DEVICE] = devices.pop(DEVICE)
    assert gpu_diagnosis.analyze(rows, DEVICE)["code"] == "decode_traffic"
    for selected in (None, OTHER, "gone"):
        assert gpu_diagnosis.analyze(rows, selected)["code"] == "unknown"
    del rows[2][2][DEVICE]
    assert gpu_diagnosis.analyze(rows, DEVICE)["code"] == "unknown"
    rows = history(dict(tpotP95Ms=(10, 25)), dict(dramActive=(20, 85)))
    rows[3][1]["tpotP95Ms"] = 10
    rows[4][2][DEVICE]["dramActive"] = 20
    assert gpu_diagnosis.analyze(rows, DEVICE)["code"] == "unknown"


@pytest.mark.parametrize("invalid", [None, True, "bad", -1, 110, math.nan, math.inf, 10**500])
def test_missing_invalid_and_stale_samples_are_never_filled(invalid):
    rows = history(dict(tpotP95Ms=(10, 25)), dict(dramActive=(20, 85)), size=10)
    rows[-1][2][DEVICE]["dramActive"] = invalid
    assert gpu_diagnosis.analyze(rows, DEVICE)["code"] == "unknown"


def test_single_spike_or_discontinuity_cannot_drive_a_finding():
    rows = history(dict(waiting=(1, 1), ttftP95Ms=(100, 100)))
    rows[-1][1].update(waiting=50, ttftP95Ms=300)
    assert gpu_diagnosis.analyze(rows, DEVICE)["code"] == "unknown"
    for delta in (0, -2, 75_001):
        rows = history(dict(waiting=(1, 5), ttftP95Ms=(100, 230)))
        rows[-1] = (rows[-2][0] + delta, *rows[-1][1:])
        assert gpu_diagnosis.analyze(rows, DEVICE)["code"] == "unknown"


def test_session_reset_stops_old_diagnosis():
    state = inference_live._Session({}, {}, previous={"source": "engine"})
    for at, metrics, devices in history(dict(tpotP95Ms=(10, 25)), dict(dramActive=(20, 85))):
        sample = dict(engine=dict(metrics=metrics), host=dict(devices=[dict(uuid=DEVICE, **devices[DEVICE])]), at=at)
        metric_loop.observe(state, sample, DEVICE, "engine", "session")
    assert gpu_diagnosis.analyze(state.history, DEVICE)["code"] == "decode_traffic"
    state.previous["counterReset"] = True
    metric_loop.observe(state, dict(sample, at=sample["at"] + 2000), DEVICE, "engine", "session")
    result = gpu_diagnosis.analyze(state.history, DEVICE)
    assert result["code"] == "unknown" and result["n"] == 1
