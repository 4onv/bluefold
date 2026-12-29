"""Training-only rollout diagnostics from local TRL and verl logs."""

import json
import math

import pytest

from bluefold import logs
from bluefold.training_signals import analyze

SIGNALS = [
    ("frac_reward_zero_std", "zeroRewardSpread", "reward_no_spread", 0.8),
    ("completions/clipped_ratio", "completionTruncation", "completion_truncation", 0.2),
    ("response_length/clip_ratio", "responseAtLimit", "response_at_limit", 0.2),
]


@pytest.mark.parametrize("tag,key,code,threshold", SIGNALS)
@pytest.mark.parametrize("prefix", ["", "train/"])
def test_rollout_finding_uses_recent_unique_reports(tag, key, code, threshold, prefix):
    readings = [(10, 0.01), (50, 0.97), (20, 0.9), (20, threshold), (35, 0.89)]
    report = analyze({prefix + tag: readings})
    metric, = report["metrics"]
    assert metric["key"] == key and metric["count"] == 4
    assert metric["best"] is None and metric["bestStep"] is None
    finding, = report["findings"]
    assert finding["code"] == code and finding["change"] is None
    assert finding["level"] == "warning" and finding["stage"] == "train"
    assert f"{threshold:.0%} review threshold" in finding["detail"]
    assert "89.0% at step 35" in finding["detail"] and "97.0% at step 50" in finding["detail"]
    assert "step 10" not in finding["detail"] and "GRPO" not in json.dumps(report)
    assert analyze({tag: readings + [(50, threshold - 0.01)]})["findings"] == []


@pytest.mark.parametrize("bad", [math.nan, math.inf, -0.1, 80, "n/a", True, None])
def test_invalid_ratio_breaks_the_streak_without_assuming_a_trainer_failure(bad):
    data = [(1, 1), (2, 1), (3, bad), (4, 1), (5, 1)]
    report = analyze({"frac_reward_zero_std": data})
    assert report["findings"] == []
    json.dumps(report, allow_nan=False)
    data.append((6, 0.8))
    assert analyze({"frac_reward_zero_std": data})["findings"][0]["code"] == "reward_no_spread"


def test_duplicate_steps_and_multiple_aliases_cannot_manufacture_a_warning():
    series = {"frac_reward_zero_std": [(1, 1), (2, 1)], "train/frac_reward_zero_std": [(3, 1), (4, 1), (4, 1)]}
    assert analyze(series)["findings"] == []
    series["frac_reward_zero_std"].append((3, 1))
    series["train/frac_reward_zero_std"].append((5, 95))
    assert analyze(series)["findings"] == []
    assert analyze({"completions/clipped_ratio": [(1, 1), (2, 1), (2, 1), (3.5, 1), (True, 1)]})["findings"] == []


def test_ignore_evaluation_policy_clipping_and_unrelated_dispersion():
    tags = ["reward_std", "train/reward_std", "rewards/exact/std", "actor/pg_clipfrac", "clip_ratio/region_mean",
            "train/clip_ratio", "prompt_length/clip_ratio", "response_length_non_aborted/clip_ratio"]
    tags.extend(prefix + tag for tag, *_ in SIGNALS for prefix in ("eval/", "eval_", "test/", "test_", "validation/", "train/eval/"))
    assert analyze({tag: [(1, 1), (2, 1), (3, 1)] for tag in tags}) == dict(metrics=[], findings=[], step=None)


def test_trainer_history_keeps_sample_fraction_separate_from_completion_truncation(tmp_path):
    path = tmp_path / "trainer_state.json"
    rows = [dict(step=i, frac_reward_zero_std=0.85, reward_std=0.1, **{"completions/clipped_ratio": 0.35})
            for i in (11, 22, 33)]
    rows.append(dict(step=44, eval_frac_reward_zero_std=0.1, **{"eval_completions/clipped_ratio": 0.1}))
    path.write_text(json.dumps(dict(log_history=rows)))
    _, runs = logs.read(path, raw=True)
    report = analyze(runs[tmp_path.name])
    assert report["step"] == 33
    first, second = report["findings"]
    assert first["code"] == "reward_no_spread" and "per prompt" in first["action"] and "batch" in first["action"]
    assert second["code"] == "completion_truncation" and "stop conditions" in second["action"]


def test_verl_length_cap_does_not_imply_truncation_or_policy_clipping(tmp_path):
    path = tmp_path / "metrics.jsonl"
    rows = [dict(step=i, data={"response_length/clip_ratio": 0.3, "actor/pg_clipfrac": 0.8}) for i in (2, 5, 7)]
    path.write_text("".join(json.dumps(row) + "\n" for row in rows))
    _, runs = logs.read(path, raw=True)
    report = analyze(runs[tmp_path.name])
    finding, = report["findings"]
    assert finding["code"] == "response_at_limit" and "finish naturally" in finding["action"]
    assert "truncat" not in json.dumps(report).lower()


def test_trainer_failure_has_priority_over_rollout_warnings():
    data = {tag: [(i, 1) for i in range(3)] for tag, *_ in SIGNALS}
    issue, = analyze(data, "GRPO", ended_by="out_of_memory", settings={"batch": 4})["findings"]
    assert issue["code"] == "out_of_memory" and issue["change"] == {"batch": 2}
