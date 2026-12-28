"""Diagnostics are computed on reported steps only, with no model or protected test scores."""

import json
import math

import pytest

from bluefold.training_signals import analyze


def sample():
    return {
        "train/loss": [(0, 2.25), (30, 1.31), (60, 0.91), (90, 0.7), (120, 0.48)],
        "eval_loss": [(0, 2.30), (30, 1.45), (60, 1.07), (90, 1.12), (120, 1.26)],
    }


def test_repeated_validation_rise_suggests_one_shorter_trial():
    result = analyze(sample(), "SFT", {"maxSteps": 120})
    assert result["step"] == 120
    loss, check = result["metrics"]
    assert (loss["key"], loss["count"], loss["first"], loss["last"]) == ("loss", 5, 2.25, 0.48)
    assert (check["key"], check["bestStep"], check["best"]) == ("evalLoss", 60, 1.07)
    warning, = result["findings"]
    assert warning["stage"] == "validate" and warning["level"] == "warning"
    assert warning["code"] == "validation_rise" and warning["change"] == {"maxSteps": 60}
    assert "1.07 at step 60" in warning["detail"] and "1.26 at step 120" in warning["detail"]
    assert "0.91 to 0.48" in warning["detail"]


@pytest.mark.parametrize("checks", [
    [(0, 1), (90, 1.2), (120, 1.3)],  # step 0 is a baseline
    [(60, 1), (120, 1.5)],  # one late check
    [(118, 1), (119, 1.04), (120, 1.1)],  # best is still within the final 5% of steps
    [(60, 1), (90, 1.01), (120, 1.5)],  # within the planner's noise band
    [(60, 1), (90, 1.4), (120, 1.01)],  # recovered
    [(30, 1), (60, 1.3), (90, 1.4)],  # final check missing
])
def test_uncertain_trajectory_never_offers_a_patch(checks):
    result = analyze({**sample(), "eval_loss": checks}, settings={"maxSteps": 120})
    assert all(item["change"] is None for item in result["findings"])


@pytest.mark.parametrize("limit, end", [(None, None), (180, None), (120, "you"), (120, "tool_failed")])
def test_incomplete_budget_or_interruption_prevents_suggestion(limit, end):
    result = analyze(sample(), settings={"maxSteps": limit}, ended_by=end)
    assert all(item["change"] is None for item in result["findings"])


def test_no_peeking_or_labels_and_no_mixing_aggregates():
    series = {
        "loss": [[5, 2.5], [2, 1.2], [2, 1.1], [3, 1.9]],
        "train_loss": [[6, 1.3]],
        "test/eval_loss": [[70, 0.0]],
        "private/reward": [[7, 888]],
        "evalLoss": [[1, 2.1, 123.4], [4, 1.5, 125.6]],
    }
    result = analyze(series)
    loss, check = result["metrics"]
    assert (loss["count"], loss["firstStep"], loss["first"], loss["lastStep"], loss["last"]) == (3, 2, 1.1, 5, 2.5)
    assert check["key"] == "evalLoss" and check["bestStep"] == 4
    assert result["step"] == 5 and result["findings"][0]["code"] == "validation_behind"
    assert "private" not in json.dumps(result)
    assert analyze({"test/loss": [[2, 0.01]]}) == dict(step=None, metrics=[], findings=[])


def test_no_eval_and_one_check():
    assert analyze({"train_loss": [(1, 1.5)]})["findings"][0]["code"] == "validation_missing"
    assert analyze({"eval/loss": [(0, 1.6)]})["findings"][0]["code"] == "validation_single"


def test_native_fields_do_not_treat_elapsed_time_or_memory_as_progress():
    series = {k: [(1, 0.5)] for k in ("learningRate", "gradNorm", "tokens", "seconds", "memory")}
    result = analyze(series)
    assert {m["key"] for m in result["metrics"]} == set(series)
    assert all(m["best"] is None and m["bestStep"] is None for m in result["metrics"])
    assert result["findings"] == []


def test_non_finite_loss_takes_priority_and_preserves_valid_observations():
    data = sample()
    data["train/loss"].extend([(150, float("nan")), (False, 4), (151.5, 5), (152, True), (153, None)])
    report = analyze(data, settings={"maxSteps": 120, "learningRate": 0.004})
    assert report["step"] == 150 and report["metrics"][0]["lastStep"] == 120
    critical, = report["findings"]
    assert critical["code"] == "not_a_number" and "150" in critical["detail"]
    assert critical["level"] == "critical" and critical["change"] is None
    json.dumps(report, allow_nan=False)


@pytest.mark.parametrize("end, settings, change", [
    ("out_of_memory", {"batch": 8}, {"batch": 4}),
    ("out_of_memory", {"batch": 1}, None),
    ("out_of_memory", {"batch": True}, None),
    ("not_a_number", {"learningRate": 0.002}, {"learningRate": 0.0005}),
    ("not_a_number", {"learningRate": math.inf}, None),
    ("not_a_number", {}, None),  # no fallback to scheduled learning rate
    ("time_limit", {"maxSteps": 200}, {"maxSteps": 100}),
    ("time_limit", {"maxSteps": 400}, {"maxSteps": 120}),
    ("time_limit", {"maxSteps": 120}, None),
])
def test_explicit_failure_cannot_generate_competing_experiments(end, settings, change):
    findings = analyze({**sample(), "train/learning_rate": [(120, 0.001)]}, settings=settings, ended_by=end)["findings"]
    assert len(findings) == 1
    assert findings[0]["code"] == end and findings[0]["change"] == change


@pytest.mark.parametrize("tag, value, code", [
    ("rewards/margins", -0.2, "preference_margin"),
    ("train/rewards/accuracies", 0.36, "preference_accuracy"),
])
def test_preference_signals(tag, value, code):
    result = analyze({tag: [[15, value]]}, "dpo")
    assert any(f["code"] == code and "step 15" in f["detail"] for f in result["findings"])


def test_reward_and_kl_need_matching_steps_and_compatible_tags():
    data = {"reward/mean": [[5, 2.0], [20, 1.9]], "train/kl": [[5, 0.06], [20, 0.09]], "entropy": [[5, 0.4]]}
    result = analyze(data, "GRPO")
    assert [m["key"] for m in result["metrics"]] == ["reward", "kl", "entropy"]
    assert any(f["code"] == "reward_drift" and "0.06 to 0.09" in f["detail"] for f in result["findings"])
    data["train/kl"][-1][0] = 19
    data["actor/kl_loss"] = [[5, 0.12], [20, 0.14]]
    assert all(f["code"] != "reward_drift" for f in analyze(data, "PPO")["findings"])
    assert all(f["change"] is None for f in result["findings"])



def test_entropy_and_reward_compare_aligned_observations():
    result = analyze({"train/reward": [(2, 1), (4, 1)], "train/entropy": [(2, 0.9), (4, 0.1)]}, "RLOO")
    first = result["findings"][0]
    assert first["code"] == "entropy_drop" and first["change"] is None
    assert first["level"] == "warning"


def test_multiple_non_finite_steps_keep_latest_step_and_first_problem():
    result = analyze({"loss": [(1, math.inf), (2, math.nan)]})
    assert "step 1." in result["findings"][0]["detail"]
    assert result["step"] == 2 and result["metrics"] == []
    json.dumps(result, allow_nan=False)



def test_accuracy_percentages_do_not_mix_with_fraction_thresholds():
    report = analyze({"rewards/accuracies": [(1, 63.5), (2, 0.3)]}, "DPO")
    assert all(f["code"] != "preference_accuracy" for f in report["findings"])
