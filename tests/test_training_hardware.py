"""Post-training hardware evidence, step alignment and the reviewed trial path."""

import json
import sqlite3

import pytest

from bluefold import api, training_hardware, training_metrics
from bluefold.engine import Problem, metrics
from bluefold.engine.project import Project

from .conftest import write


def analyze(series, batch=4):
    validated = list(training_metrics.readings(series))
    data = training_hardware.analyze(validated, {"batch": batch})
    json.dumps(data, allow_nan=False)
    return data["diagnosis"], {m["key"]: m for m in data["metrics"]}


def steps(*values):
    return list(enumerate(values, 1))


def memory():
    return {"gpu_memory_used_mib": steps(8192, 8192, 8192, 15360, 15360, 15360),
            "gpu/memory_total_gib": steps(*[16] * 6), "tokens_per_second": steps(10, 12, 14, 8, 7, 6)}


def test_capacity_requires_stable_exact_steps_and_explicit_units():
    report, readings = analyze(memory())
    assert report["change"] == {"batch": 2} and report["n"] == 6
    assert report["signals"][0] == dict(label="VRAM used", key="memoryPct", before=50, after=93.75, unit="%")
    assert report["signals"][1]["after"] == 7
    assert readings["memoryUsedGiB"]["max"] == 15 and readings["memoryPct"]["count"] == 6
    assert analyze(memory(), batch=1)[0]["change"] is None
    assert analyze(memory() | {"gpu/memory_used_pct": steps(*[40] * 6)})[0] is None
    assert analyze(memory() | {"loss": [(7, 1.9)]})[0] is None
    assert analyze(memory() | {"gpu/memory_total_gib": [(7, 16)]})[0] is None
    assert analyze(memory() | {"gpu/memory_total_gib": steps(*[0] * 6)})[0] is None
    assert analyze(memory() | {"gpu/memory_total_gib": steps(12, 12, 12, 16, 16, 16)})[0] is None


@pytest.mark.parametrize("prefix", ["test/", "eval/", "private/", "validation/", "train/test/"])
def test_never_include_validation_or_unknown_tags(prefix):
    assert analyze({prefix + tag: points for tag, points in memory().items()}) == (None, {})


def test_ambiguous_tags_and_invalid_units_stay_out_of_hardware_decisions():
    data = memory() | {"gpu/memory_gib": steps(*[16] * 6),
                       "gpu/utilization_pct": steps(76, -1, 102, float("nan"), True, 82, None),
                       "gpu/memory_usage": steps(91, 93), "gpu/0/PRIVATE": steps(42),
                       "memory": steps(90), "system/memory_gib": steps(200)}
    report = training_hardware.analyze(list(training_metrics.readings(data)), {})
    assert report["ambiguous"] == 1 and report["diagnosis"] is None
    keys = {m["key"]: m for m in report["metrics"]}
    assert "memoryUsedGiB" not in keys and "memoryPct" not in keys
    assert keys["gpuUtilizationPct"]["points"] == [[1, 76], [6, 82]]
    assert "PRIVATE" not in json.dumps(report)


@pytest.mark.parametrize(("tag", "code"), [("communication_time_ms", "hardware_communication"), ("data_time_ms", "hardware_data")])
def test_phase_pressure_requires_sustained_overlap_and_does_not_auto_change_batch(tag, code):
    series = {"train/step_time_ms": steps(100, 100, 100, 150, 150, 150),
              tag: steps(10, 10, 10, 60, 60, 60)}
    report, readings = analyze(series)
    assert readings["stepSeconds"]["last"] == .15
    assert report["code"] == code and report["change"] is None and report["signals"][0]["after"] == 40
    for bad in (10, 200, float("inf")):
        assert analyze(series | {tag: steps(10, 10, 10, 60, 60, bad)})[0] is None


def test_low_utilization_needs_rate_and_headroom():
    series = {"gpu/memory_usage": steps(*[.4] * 6), "gpu_utilization_pct": steps(80, 80, 80, 40, 40, 40),
              "perf/throughput": steps(1400, 1400, 1400, 940, 995, 999)}
    report, metrics = analyze(series)
    assert report["code"] == "hardware_batch" and report["change"] == {"batch": 8}
    assert metrics["tokensPerGpuSecond"]["unit"] == "tok/s/GPU" and metrics["memoryPct"]["last"] == 40
    for key in series:
        assert analyze({k: v for k, v in series.items() if k != key})[0] is None
    assert analyze(series, batch=4096)[0]["change"] is None


def test_native_record_and_imported_trackio_use_the_same_bounded_per_run_sample(tmp_path):
    source = tmp_path / "trl.db"
    db = sqlite3.connect(source)
    db.execute("CREATE TABLE metrics(id INTEGER, timestamp TEXT, step INTEGER, metrics TEXT, run_id TEXT, run_name TEXT)")
    db.execute("CREATE TABLE system_metrics(id INTEGER, timestamp TEXT, metrics TEXT, run_id TEXT)")
    base = "2026-01-01T00:00:"
    counters = {"gpu/0/utilization": 72, "gpu/0/memory_utilization": 50, "gpu/0/allocated_memory": 8,
                "gpu/0/total_memory": 24, "gpu/0/memory_usage": 1/3, "gpu/0/PRIVATE": 200}
    for i, sec in enumerate(("01", "02", "13", "21", "22"), 1):
        db.execute("INSERT INTO metrics VALUES (?, ?, ?, ?, ?, ?)",
                   (i, base+sec+"Z", i, json.dumps({"train/loss": .8}), "a", "one"))
    for i, (sec, data, run) in enumerate([("00", counters, "a"), ("01", {"gpu/0/power": 99}, "b"),
                                         ("20", dict(counters, **{"gpu/1/utilization": 42}), "a"),
                                         ("22", {"gpu/0/utilization": 82}, "a")]):
        db.execute("INSERT INTO system_metrics VALUES (?, ?, ?, ?)", (i, base+sec+"Z", json.dumps(data), run))
    db.commit()
    db.close()
    rows = metrics.Trackio(tmp_path).new()
    assert rows[0]["gpu/sample_age_s"] == 1 and rows[0]["gpu/memory_busy_pct"] == 50
    assert all("gpu/utilization_pct" not in row for row in rows[1:4])
    assert rows[4]["gpu/utilization_pct"] == 82 and "gpu/power_w" not in rows[0]
    report = api.training_log(str(source))["workflow"]
    readings = {m["key"]: m for m in report["hardware"]["metrics"]}
    assert readings["gpuUtilizationPct"]["points"] == [[1, 72], [5, 82]]
    assert readings["memoryPct"]["last"] == pytest.approx(100/3)
    assert "PRIVATE" not in json.dumps([rows, report])
    assert "gpuUtilizationPct" in report["review"]["message"]


def test_batch_draft_uses_latest_hardware_evidence_and_never_starts(place, new):
    new()
    p, run = Project(place), "run-0001"
    with p.lock():
        p.add("ended", run, state="finished", endedBy="done", step=6)
    rows = [dict(step=i, loss=2/i, **{"gpu/memory_used_pct": 96}) for i in range(1, 7)]
    metrics_file = p.folder(run) / "metrics.jsonl"
    write(metrics_file, rows)
    report = api.training_workflow(str(place), run)
    assert report["experiment"]["code"] == "hardware_memory"
    trial = report["trial"]
    assert trial["setting"] == "batch"
    with pytest.raises(Problem, match="Review"):
        api.draft_training_trial(str(place), run, trial["stamp"])
    write(metrics_file, [dict(row, **{"gpu/memory_used_pct": 94}) for row in rows])
    with pytest.raises(Problem, match="changed"):
        api.draft_training_trial(str(place), run, trial["stamp"], approved=True)
    current = api.training_workflow(str(place), run)
    job = api.draft_training_trial(str(place), run, current["trial"]["stamp"], approved=True)
    assert api.run(str(place), job["run"])["state"] == "ready"
    assert api.run(str(place), job["run"])["settings"]["batch"] == trial["after"]
