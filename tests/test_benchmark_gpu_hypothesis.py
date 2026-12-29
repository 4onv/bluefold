"""A monitored hypothesis travels with its approved single-variable experiment."""

import json

import pytest

from bluefold import api, benchmarks, platforms, traces
from bluefold.engine import Problem

from .test_benchmarks import config, finished, server, start, suite  # noqa: F401 - shared loopback fixtures

REF = "a" * 64


def experiment(side, **changes):
    settings = dict(before=side, after=side, gpuReference=REF, gpuHypothesis="queue",
                    optimization=dict(levels=[1, 4], gpu=True, goal="throughput", minPassRate=50, maxP95Ms=100))
    return settings | changes


@pytest.mark.parametrize("code", ["queue", "prefill", "decode_traffic", "memory_capacity", "thermal_clock"])
def test_hypotheses_compare_normalized_sides(code):
    side = dict(target=dict(server="test"))
    cfg = experiment(side, gpuHypothesis=code, after=dict(side, maxTokens=128, temperature=0, servingNote=""))
    result = benchmarks._settings(cfg)
    assert result["gpuHypothesis"] == code and result["before"] == result["after"]
    assert benchmarks._settings(result) == result


def test_hypothesis_needs_an_opted_in_device_and_only_one_variable():
    side = dict(target=dict(server="test"))
    settings = experiment(side)
    for code in (None, False, [], {}, "Queue", "PRIVATE_UNREVIEWED", "unknown"):
        with pytest.raises(Problem, match="GPU hypothesis"):
            benchmarks._settings(dict(settings, gpuHypothesis=code))
    with pytest.raises(Problem, match="monitored device"):
        benchmarks._settings({k: v for k, v in settings.items() if k != "gpuReference"})
    with pytest.raises(Problem, match="sampling"):
        benchmarks._settings(dict(settings, optimization=dict(settings["optimization"], gpu=False)))
    for patch in (dict(target=dict(server="changed")), dict(maxTokens=256), dict(temperature=.2), dict(servingNote="other"),
                  dict(quantization="fp8"), dict(hourlyPrice=1), dict(inputPrice=1, outputPrice=2)):
        different = dict(settings, after=dict(side, **patch))
        with pytest.raises(Problem, match="identical"):
            benchmarks._settings(different)
        del different["gpuHypothesis"]
        assert "gpuHypothesis" not in benchmarks._settings(different)


@pytest.mark.skipif(platforms.WINDOWS, reason="GPU worker requires POSIX")
def test_review_verify_and_refine_keep_the_approved_hypothesis(place, config, server, monkeypatch):  # noqa: F811
    suite(place)
    monkeypatch.setenv("PATH", str(place))  # Deliberately no nvidia-smi. No real hardware or telemetry.
    cfg = experiment(config["before"], version="suite")
    preview = api.benchmark_preview(place, cfg)
    assert preview["gpuHypothesis"] == "queue" and "queue pressure" in " ".join(preview["warnings"])
    assert REF not in json.dumps(preview)
    with pytest.raises(Problem, match="changed"):
        api.run_benchmark(place, dict(cfg, gpuHypothesis="prefill"), preview["stamp"], approved=True)
    assert not server.calls
    first = finished(place, start(place, cfg), "done")
    key = first["id"]
    assert first["config"]["gpuHypothesis"] == "queue" and "verification" not in first
    # Keep all saved grades and create a deterministic timing boundary for a midpoint probe.
    with traces.store(place, writing=True) as db:
        record = benchmarks.get(db, key)
        for row in record["optimization"]["levels"]:
            for side in ("before", "after"):
                row["summary"][side]["p95Ms"] = 80 if row["level"] == 1 else 120
        benchmarks.update(db, record)
    probe = dict(cfg, refineOf=key, optimization=dict(cfg["optimization"], levels=[1, 2, 4]))
    repeat = dict(cfg, confirmOf=key, optimization=dict(cfg["optimization"], goal="cost", maxP95Ms=None))
    for proposal in (repeat, probe):
        assert api.benchmark_preview(place, proposal)["gpuHypothesis"] == "queue"
        for edited in (dict(proposal, gpuHypothesis="prefill"), {k: v for k, v in proposal.items() if k != "gpuHypothesis"}):
            with pytest.raises(Problem, match="settings changed"):
                api.benchmark_preview(place, edited)
    assert len(server.calls) == 16
    assert finished(place, start(place, probe), "done")["config"]["gpuHypothesis"] == "queue"

    result = finished(place, start(place, repeat), "done")
    assert result["verification"]["status"] == "confirmed"
    assert "do not show a gain" in result["verification"]["reason"]
    assert result["verification"]["hypothesis"]["status"] == result["verification"]["hardware"]["status"] == "inconclusive"
    assert REF not in json.dumps(server.calls) and "gpuHypothesis" not in json.dumps(server.calls)
    api.remove_benchmark(place, key)
    unavailable = api.benchmark_result(place, result["id"])["verification"]
    assert unavailable["hardware"]["status"] == unavailable["hypothesis"]["status"] == "inconclusive"


def test_gpu_signals_require_the_ordered_keys_of_the_same_live_rule():
    cfg = experiment(dict(target=dict(server="test")), gpuSignals=["ttftP95Ms", "queueP95Ms"])
    assert benchmarks._settings(cfg)["gpuSignals"] == cfg["gpuSignals"]
    for invalid in (None, "queue", ["PRIVATE"], ["ttftP95Ms", "prefillP95Ms"], list(reversed(cfg["gpuSignals"]))):
        with pytest.raises(Problem, match="original signals"):
            benchmarks._settings(dict(cfg, gpuSignals=invalid))
