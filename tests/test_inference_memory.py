"""Reconstruct experiment history from current approved pairs. No additional inference requests."""

import json
from copy import deepcopy

import pytest

from bluefold import api, benchmarks, inference_memory, platforms, traces

from .test_benchmark_gpu_hypothesis import REF, experiment
from .test_benchmarks import config, finished, server, start, suite  # noqa: F401


def _observed(place, key):
    with traces.store(place, writing=True) as db:
        row = benchmarks.get(db, key)
        for level in row["optimization"]["levels"]:
            for arm in ("before", "after"):
                level["summary"][arm]["gpu"] = dict(identityComplete=True, samples=4,
                                                     devices=[dict(reference=REF, samples=4)])
        benchmarks.update(db, row)


@pytest.mark.skipif(platforms.WINDOWS, reason="GPU worker requires POSIX")
def test_scope_and_revalidation_of_past_verifications(place, config, server, monkeypatch):  # noqa: F811
    suite(place)
    monkeypatch.setenv("PATH", str(place))
    cfg = experiment(config["before"], version="suite",
                     optimization=dict(levels=[1, 2], gpu=True, goal="cost", minPassRate=50))
    original = finished(place, start(place, cfg), "done")
    key = original["id"]
    _observed(place, key)
    second = finished(place, start(place, dict(cfg, confirmOf=key)), "done")
    assert "memory" not in api.benchmark_result(place, key)["optimization"]
    _observed(place, second["id"])
    calls = len(server.calls)
    result = api.benchmark_result(place, key)
    item, = result["optimization"]["memory"]["trials"]
    assert item["status"] == "confirmed" and item["pattern"] == "inconclusive" and item["changePct"] is None
    assert REF not in json.dumps(item) and "127.0.0.1" not in json.dumps(item)
    with traces.store(place) as db:
        for change in (dict(gpuHypothesis="prefill"), dict(gpuReference="b"*64), dict(warmup=3)):
            record = dict(result, config=result["config"] | change)
            report = deepcopy(record["optimization"])
            report.pop("memory")
            inference_memory.recall(db, record, report)
            assert "memory" not in report
        report = dict(result["optimization"], refinement=dict(level=2))
        inference_memory.recall(db, result, report)
        assert "refinement" not in report and report["memory"]["alreadyMeasured"] == 2
    assert calls == len(server.calls)
    api.remove_benchmark(place, second["id"])
    assert "memory" not in api.benchmark_result(place, key)["optimization"]


@pytest.mark.parametrize(("goal", "expected"), [("throughput", 25), ("latency", -25)])
def test_only_changes_in_load_are_scored(goal, expected):
    row = dict(id="test", config=dict(concurrency=1))
    check = dict(repeat=dict(reference=100, selected=125), choice=dict(level=2),
                 status="confirmed", reason="ok", goal=goal)
    assert inference_memory._result(row, check)["changePct"] == expected
    check["choice"]["level"] = 1
    assert inference_memory._result(row, check)["changePct"] is None
