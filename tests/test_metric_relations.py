"""Correlations and warnings must be reproducible from the displayed, aligned readings."""

import json
import math

import pytest

from bluefold.metric_relations import INFERENCE, analyze, coefficient


def points(values, stride=1, offset=0):
    return [[offset + i * stride, value] for i, value in enumerate(values)]


def test_queue_and_latency_are_aligned_by_poll_not_position():
    waiting = [0, 2, 3, 1, 4, 7, 5, 12, 6, 3, 2, 4]
    first = 1_783_123_456_000
    data = {
        "waiting": points(waiting, 2000, first),
        "ttftP95Ms": points([None, 100, 100, 95, 175, 200, 175, 225, 200, 100, 100, 175], 2000, first),
        "outputTokens": points(range(12)),
        "secret": points(range(12)),
    }
    rows = analyze("inference", data)
    assert rows == analyze("inference", dict(reversed(data.items())))
    finding = rows[0]
    assert finding["code"] == "queue_latency" and finding["severity"] == "info"
    assert finding["primaryUnit"] == "ms" and finding["secondaryUnit"] == ""
    assert finding["n"] == len(finding["points"]) == 11
    assert finding["points"][0] == [first + 2000, 100, 2]
    assert finding["at"] == first + 14_000
    assert finding["correlation"] == pytest.approx(.863, abs=.002)
    assert "secret" not in json.dumps(rows, allow_nan=False)
    assert "outputTokens" not in INFERENCE


def test_negative_pairs_are_supported_and_do_not_trigger_causal_conclusions():
    r = analyze("inference", {
        "outputTokensPerSecond": points(range(100, 92, -1)),
        "smOccupancy": points(range(30, 38)),
    })[0]
    assert r["code"] == "gpu_throughput" and r["correlation"] == pytest.approx(-1)
    assert r["secondaryUnit"] == "%" and "opposite" in r["title"]
    assert "other processes" in r["hypothesis"]


@pytest.mark.parametrize(("a", "b", "code"), [
    ("train/rewards/accuracies", "train/rewards/margins", "preference_gap"),
    ("train/reward", "train/kl", "reward_kl"),
    ("train/critic/rewards/mean", "train/response_length/clip_ratio", "reward_clipping"),
    ("train/reward/mean", "train/completions/mean_length", "reward_length"),
    ("train/frac_reward_zero_std", "train/reward_std", "reward_spread"),
    ("train/loss", "train/grad_norm", "gradient_loss"),
    ("train/perf/throughput", "train/perf/time_per_step", "training_throughput"),
])
def test_training_relationships_keep_canonical_keys(a, b, code):
    data = {a: points([.50, .52, .54, .56, .58, .60]), b: points([.6, .58, .56, .54, .52, .50])}
    finding, = analyze("training", data)
    assert finding["code"] == code and finding["primary"] == a and finding["secondary"] == b
    assert finding["correlation"] == pytest.approx(-1)
    assert finding["experiment"] and finding["guardrail"] and finding["hypothesis"]
    if "accuracies" in a:
        assert finding["primaryUnit"] == "ratio"


def test_align_sparse_validation_before_limiting_the_window():
    train = points([2.0 - i / 1000 for i in range(601)])
    data = {
        "train/loss": train, "validate/loss": points([2.1, 1.7, 1.8, 1.9], 200),
        "train_loss": points(range(601)), "test/loss": train,
    }
    r, = analyze("training", data)
    assert r["code"] == "validation_divergence"
    assert r["n"] == 4 and r["at"] == 600 and r["correlation"] is None
    assert r["points"] == [[0, 2.1, 2.0], [200, 1.7, 1.8], [400, 1.8, 1.6], [600, 1.9, 1.4]]
    assert "step 200" in r["experiment"]
    del train[200]
    assert not analyze("training", data)


@pytest.mark.parametrize("checks", [
    [2.1, 1.7, 1.6, 1.9],  # only one higher check
    [2.1, 1.7, 1.71, 1.72],  # within the planner's noise band
    [1.0, 1.7, 1.8, 1.9],  # no trained earlier checkpoint
])
def test_divergence_requires_repeated_and_material_worsening(checks):
    assert not analyze("training", {"validate/loss": points(checks), "train/loss": points([2, 1.8, 1.5, 1.2])})


def test_unknown_phase_and_non_finite_or_malformed_points_never_fill_a_gap():
    values = points([10, 15, 20, 25, 30, 35])
    for bad in (True, None, "42", math.nan, math.inf, -math.inf, 10**500):
        data = {
            "ttftP95Ms": values + [[2, bad], [1.5, 34], [-1, 22], None, [0]],
            "waiting": values, "test/waiting": values,
        }
        assert not analyze("inference", data)
    assert not analyze("training", {"test/loss": values, "train/grad_norm": values})
    assert not analyze("training", {"train/kl": values, "validate/reward": values})
    assert not analyze("inference", {"waiting": values, "ttftP95Ms": points(range(6), offset=1)})


@pytest.mark.parametrize("values", [[100] * 8, [98, 101, 97, 102, 99, 101, 100, 100]])
def test_flat_or_unrelated_series_are_quiet(values):
    assert not analyze("inference", {"ttftP95Ms": points(values), "waiting": points(range(8))})


def test_isolated_outlier_gives_a_warning_instead_of_a_perfect_correlation():
    data = {"ttftP95Ms": points([30] * 7 + [215, 30]), "waiting": points([0] * 7 + [8, 0])}
    findings = analyze("inference", data)
    assert [r["code"] for r in findings] == ["spike_ttftP95Ms", "spike_waiting"]
    for row in findings:
        assert row["severity"] == "warning" and row["secondary"] is None and row["correlation"] is None
        assert row["n"] == 9 and row["at"] == 7
        assert row["points"][-2][2] is None
        assert "median" in row["detail"]


def test_single_throughput_drop_and_gradient_spike():
    speed, = analyze("inference", {"outputTokensPerSecond": points([540, 550, 549, 545, 550, 12])})
    assert speed["code"] == "drop_outputTokensPerSecond" and speed["at"] == 5
    gradient, = analyze("training", {"train/grad_norm": points([.10, .11, .12, .10, .09, 4.0, .10])})
    assert gradient["code"] == "spike_train_grad_norm" and gradient["at"] == 5


def test_window_and_output_are_bounded_with_full_resolution_points():
    data = {key: points([i % 80 for i in range(600)])
            for key in ("waiting", "running", "ttftP95Ms", "cache", "kvCachePct", "prefillP95Ms",
                        "tpotP95Ms", "outputTokensPerSecond", "batchSize", "utilization")}
    findings = analyze("inference", data)
    assert len(findings) == 6 and len({r["code"] for r in findings}) == 6
    for finding in findings:
        assert finding["n"] == 120
        assert [p[0] for p in finding["points"]] == list(range(480, 600))
        assert any(p[0] == finding["at"] for p in finding["points"])
    json.dumps(findings, allow_nan=False)


def test_coefficient_handles_numeric_scale_noise_and_minimum_support():
    assert coefficient([[i, i, i] for i in range(5)]) is None
    assert coefficient([[i, 0, i] for i in range(6)]) is None
    assert coefficient([[0, 1, 2] for _ in range(6)]) is None
    assert coefficient([[i, float("nan"), i] for i in range(6)]) is None
    assert coefficient([[i, i * 1e300, -i * 1e-300] for i in range(6)]) == pytest.approx(-1)
    assert coefficient([[i, i, j] for i, j in enumerate([1, 2, 3, 3, 2, 1])]) == pytest.approx(0)


def test_gpu_only_activity_keeps_distinct_percent_metrics_and_units():
    data = {"smOccupancy": points([28, 25, 27, 30, 32, 35]), "utilization": points([78, 75, 77, 80, 82, 85])}
    finding, = analyze("inference", data)
    assert finding["code"] == "gpu_activity"
    assert finding["primaryUnit"] == finding["secondaryUnit"] == "%"
    assert finding["points"][-1] == [5, 35, 85]
    data["smOccupancy"][-1][1] = 120
    assert not analyze("inference", data)


def test_a_single_wait_or_submillisecond_fluctuation_is_not_a_spike():
    assert not analyze("inference", {"waiting": points([0] * 5 + [1]), "tpotP95Ms": points([.05] * 5 + [.1])})
