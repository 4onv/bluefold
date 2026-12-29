"""Only allowlisted local metrics appear in the explorer, outside the agent payload."""

import json
import math

from bluefold import api
from bluefold.training_metrics import metric_series

from .conftest import write


def by_source(series):
    return {m["source"]: m for m in series}


def test_only_known_sources_and_separate_train_validation_series():
    tags = ["train/loss", "loss", "train_loss", "eval_loss", "evalLoss", "validation/val_loss",
            "train/mean_token_accuracy", "eval_mean_token_accuracy", "eval/rewards/chosen", "rewards/chosen"]
    excluded = ["test/loss", "test_loss", "test/mean_token_accuracy", "test_rewards/chosen", "eval_test_loss",
                "train/eval_loss", "train/val_loss", "train/evalloss", "train/test_loss", "private/kl",
                "validation/train_loss", "rewards/my_secret_name/mean", "eval/validation/loss"]
    series = metric_series({tag: [(i, 0.1)] for i, tag in enumerate(tags + excluded)})
    found = by_source(series)
    assert list(found) == tags
    assert len({m["key"] for m in series}) == len(series)
    for i, tag in enumerate(tags):
        assert found[tag]["phase"] == ("validate" if tag.startswith(("eval", "validation")) else "train")
        assert found[tag]["points"] == [[i, 0.1]]
    assert found["eval_mean_token_accuracy"]["unit"] == "ratio"
    assert found["train_loss"]["label"] != found["train/loss"]["label"]
    assert found["eval/rewards/chosen"]["group"] == "Preferences"


def test_distinct_rollout_policy_metrics_never_change_agent_review_or_diagnosis(tmp_path):
    log = tmp_path / "metrics.jsonl"
    rows = [dict(step=i, loss=0.9) for i in range(3)]
    write(log, rows)
    baseline = api.training_log(str(log))["workflow"]
    extra = {"clip_ratio/region_mean": 0.52, "actor/pg_clipfrac": 0.48, "reward_std": 0.1,
             "eval_completions/clipped_ratio": 0.85, "eval_reward_std": 0.15, "logps/rejected": -2.05,
             "test_reward": 999, "rewards/hidden_function/mean": 777}
    write(log, [dict(row, **extra) for row in rows])
    report = api.training_log(str(log), tags=["loss"])["workflow"]
    data = by_source(report["metricSeries"])
    assert len(data) == 7
    assert data["clip_ratio/region_mean"]["group"] == data["actor/pg_clipfrac"]["group"] == "Policy"
    assert data["eval_completions/clipped_ratio"]["group"] == "Rollouts"
    assert data["eval_completions/clipped_ratio"]["phase"] == "validate"
    assert data["logps/rejected"]["min"] == -2.05
    assert "hidden_function" not in json.dumps(report) and "999" not in json.dumps(report["metricSeries"])
    assert baseline["review"] == report["review"]
    assert baseline["findings"] == report["findings"]


def test_verl_per_gpu_and_transformers_throughput_are_independent(tmp_path):
    log = tmp_path / "metrics.jsonl"
    write(log, [{"step": 42, "data": {
        "perf": {"throughput": 1234, "total_num_tokens": 4096, "max_memory_allocated_gb": 17.2, "time_per_step": 1.04},
        "train_tokens_per_second": 2468, "timing_s/step": 1.05, "step_time": 1.33, "num_tokens": 204800,
        "memory": 34.0, "actor/grad_norm": 2.7, "completions/mean_length": 81,
    }}])
    report = api.training_log(str(log))["workflow"]
    data = by_source(report["metricSeries"])
    assert report["step"] == 42
    assert data["perf/throughput"]["unit"] == "tok/s/GPU"
    assert data["train_tokens_per_second"]["unit"] == "tok/s"
    assert data["perf/total_num_tokens"]["label"] == "Batch tokens"
    assert data["num_tokens"]["label"] == "Tokens processed"
    assert data["perf/max_memory_allocated_gb"]["unit"] == "GiB"
    assert data["perf/max_memory_allocated_gb"]["last"] == 17.2 and data["memory"]["last"] == 34
    assert [data[t]["last"] for t in ("timing_s/step", "step_time", "perf/time_per_step")] == [1.05, 1.33, 1.04]


def test_summary_preserves_full_range_duplicate_order_and_tail_spikes():
    rows = [(i, i / 123) for i in reversed(range(123))] + [(0, "0.05"), (121, 21), (10, -2.3)]
    m, = metric_series({"train/rewards/margins": rows})
    assert m["count"] == 123 and len(m["points"]) <= 120
    assert m["points"][0] == [m["firstStep"], m["first"]] == [0, 0.05]
    assert m["points"][-1] == [m["lastStep"], m["last"]] == [122, 122 / 123]
    assert [121, m["max"]] in m["points"] and [10, m["min"]] in m["points"]
    assert m["max"] == 21 and m["min"] == -2.3
    assert m["points"] == sorted(m["points"])


def test_invalid_observations_missing_not_zero_and_no_unit_guessing():
    rows = [(0, 0), (1, 0.9), (1, math.inf), (2, 98), (3, -0.1), (4, math.nan), (5, True),
            (False, 0.4), (3.5, 0.6), (2**53, 0.2), (6, 10**400), (7, None), (8, "1"), "invalid", []]
    series = metric_series({"mean_token_accuracy": rows, "reward_std": [(1, -2)], "memory": [(1, -1)]})
    m, = series
    assert m["points"] == [[0, 0], [8, 1]]
    json.dumps(series, allow_nan=False)


def test_replay_never_includes_future_metrics():
    report = api.training_log(example=True)
    assert set(report["series"]) == {"loss", "eval_loss"}
    for snapshot in report["snapshots"]:
        assert all(m["lastStep"] <= snapshot["step"] for m in snapshot["metricSeries"])
    series = by_source(report["workflow"]["metricSeries"])
    assert len(series) >= 10
    assert series["mean_token_accuracy"]["last"] > series["eval_mean_token_accuracy"]["last"]


def test_keep_log_preserves_full_resolution_and_only_recognized_tags(place, new):
    new()
    log = place / "measurements.jsonl"
    rows = [
        {"step": i, "mean_token_accuracy": i / 250, "rewards/chosen": -i / 35,
         "test/loss": 9841, "eval_test_reward": 775, "rewards/private/mean": 14, "arbitrary": 0.3}
        for i in range(251)
    ]
    rows[0].update({"train/loss": 2.4, "train/learning_rate": 0.0002, "grad_norm": 1.7})
    rows[-1].update({"train/loss": 1.3, "eval_loss": 1.7, "eval_mean_token_accuracy": 0.79})
    rows[130]["completions/clipped_ratio"] = 99
    write(log, rows)
    before = api.training_log(str(log))["workflow"]
    run = api.keep_log(".", str(log))["run"]
    saved = api.metrics(".", run)["rows"]
    assert len(saved) == len(rows)
    assert saved[0] == dict(step=0, loss=2.4, learningRate=0.0002, gradNorm=1.7, mean_token_accuracy=0, **{"rewards/chosen": 0})
    assert saved[-1]["evalLoss"] == 1.7 and "eval_loss" not in saved[-1]
    assert saved[130] == {"step": 130, "mean_token_accuracy": 0.52, "rewards/chosen": -130 / 35}
    assert all(not any(tag in row for tag in ("test/loss", "eval_test_reward", "rewards/private/mean", "arbitrary")) for row in saved)
    after = api.training_workflow(".", run)
    initial, actual = (by_source(report["metricSeries"]) for report in (before, after))
    for tag in ("mean_token_accuracy", "eval_mean_token_accuracy", "rewards/chosen"):
        assert actual[tag] == initial[tag]
    assert actual["mean_token_accuracy"]["count"] == 251 and len(actual["mean_token_accuracy"]["points"]) <= 120
    assert "mean_token_accuracy" not in after["review"]["message"]
