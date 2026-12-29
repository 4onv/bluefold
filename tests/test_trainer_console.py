"""Local progress logs from distributed trainers. No trainer, GPU or external service is needed."""

import json
import os

import pytest

from bluefold import api, logs
from bluefold.engine import Problem

MEGATRON = (
    "[2026-01-01 12:34:56.123456] iteration     12/    100 | consumed samples: 96/800 (12.00%) | "
    "elapsed time per iteration (ms): 250.0 | throughput per GPU (TFLOP/s/GPU): 142.3 | "
    "power per GPU (W/GPU): 300.0 | energy per GPU (J/iter/GPU): 75.0 | "
    "learning rate: 2.000000E-05 | global batch size: 8 | lm loss: 1.45 | loss scale: 8192.0 | "
    "grad norm: 0.8 | number of skipped iterations: 0 | number of nan iterations: 0 |\n"
)
PIPE = "steps: 12 loss: 1.5000 iter time (s): 0.250 samples/sec: 32.000\n"
PROGRESS = "[INFO] [logging.py:104:log_dist] [Rank 0] step=12, skipped=1, lr=[2e-05, 0.00002], mom=[(0.9, 0.95)]\n"
TIMER = (
    "[INFO] [timer.py:244:stop] epoch=0/micro_step=96/global_step=12, "
    "RunningAvgSamplesPerSec=31.2, CurrSamplesPerSec=32.0, MemAllocated=4.25GB, MaxMemAllocated=5.33GB\n"
)


def test_megatron_watch_validation_and_keep(tmp_path):
    path = tmp_path / "custom.txt"
    path.write_text(
        MEGATRON + "validation loss at iteration 12 on validation set | lm loss value: 1.55 | lm loss PPL: 4.71 |\n"
        "validation loss at iteration 12 on test set | lm loss value: 0.111111 |\n"
        "DO_NOT_FORWARD loss: 10 step: 25\n"
    )
    log = api.training_log(str(path))
    assert log["kind"] == "Megatron-LM" and log["focus"] == "custom"
    assert "DO_NOT_FORWARD" not in json.dumps(log) and "0.111111" not in json.dumps(log)
    report = log["workflow"]
    assert report["step"] == 12
    assert {m["key"]: m["last"] for m in report["metrics"]} == dict(loss=1.45, evalLoss=1.55, gradNorm=0.8, learningRate=2e-5)
    assert {m["key"]: m["last"] for m in report["hardware"]["metrics"]} == dict(stepSeconds=0.25)
    charts = {m["key"]: m for m in report["metricSeries"]}
    assert charts["tflops_per_gpu"]["unit"] == "TFLOP/s/GPU"
    assert charts["step_time_ms"]["unit"] == "ms"
    assert charts["global_batch_size"]["last"] == 8
    assert charts["consumed_samples"]["last"] == 96
    assert charts["watts_per_gpu"]["unit"] == "W/GPU"
    assert charts["joules_per_iteration_per_gpu"]["last"] == 75.0
    kept, = logs.as_rows(logs.read(path)[1]["custom"])
    assert kept["loss"] == 1.45 and kept["evalLoss"] == 1.55
    assert kept["tflops_per_gpu"] == 142.3 and kept["gradNorm"] == 0.8


def test_deepspeed_current_rate_uses_global_step_and_explicit_memory_units(tmp_path):
    path = tmp_path / "deepspeed-rank0.log"
    path.write_text(PROGRESS + TIMER + PIPE)
    result = api.training_log(str(tmp_path))
    assert result["kind"] == "DeepSpeed" and result["focus"] == tmp_path.name
    assert result["workflow"]["step"] == 12
    hardware = {m["key"]: m["last"] for m in result["workflow"]["hardware"]["metrics"]}
    assert hardware == dict(stepSeconds=0.25, samplesPerSecond=32, peakAllocatedGiB=5.33)
    tags = logs.read(path)[1][path.stem]
    assert tags["learning_rate"] == [(12, 2e-5, None)]
    assert tags["skipped_steps"] == [(12, 1, None)]
    assert tags["allocated_gib"] == [(12, 4.25, None)]
    assert tags["running_samples_per_second"] == [(12, 31.2, None)]
    assert tags["loss"] == [(12, 1.5, None)]


def test_different_groups_ranks_and_incompatible_units_are_not_guessed(tmp_path):
    path = tmp_path / "train.log"
    path.write_text(PROGRESS.replace("0.00002", "0.00003") + TIMER.replace("GB", "MB") +
                    PIPE + PIPE.replace("1.5000", "1.4000") + PIPE.replace("1.5000", "1.4000"))
    tags = logs.read(path)[1][path.stem]
    assert set(tags) == {"step_time", "samples_per_second", "running_samples_per_second", "skipped_steps"}
    path.write_text(
        MEGATRON.replace("TFLOP/s/GPU", "tokens/s").replace("(ms)", "(s)").replace("0.8", "1e500") +
        "iteration 13/100 | lm loss: 1.2 | lm loss: 1.3 | grad norm: -2 |\n"
    )
    tags = logs.read(path)[1][path.stem]
    assert "tflops_per_gpu" not in tags and "step_time_ms" not in tags and "grad_norm" not in tags
    assert tags["loss"] == [(12, 1.45, None)]


def test_growing_and_replaced_console_file(tmp_path):
    path = tmp_path / "training.txt"
    path.write_text("X" * 40000 + PIPE + "\x1b[32m[rank0]: " + MEGATRON + "iteration 13/100 | lm loss: 1e")
    assert logs.read(path)[1][path.stem]["loss"] == [(12, 1.45, None)]
    with path.open("a") as stream:
        stream.write("-1 |\n")
    assert api.training_log(str(path))["workflow"]["step"] == 13
    path.write_text(PIPE)
    assert logs.read(path)[0] == "DeepSpeed"


def test_unrelated_text_and_invalid_steps_do_not_create_runs(tmp_path):
    path = tmp_path / "train.log"
    path.write_text("step=12, loss=1\niteration 3/10 | loss: 1.4 |\n" +
                    MEGATRON.replace("12/", "120/") + PIPE.replace("12", "9999999999999999999") +
                    "validation loss at iteration 1 on test set | lm loss value: 0.1 |\n")
    with pytest.raises(Problem, match="No numbers found"):
        logs.read(path)
    assert not api.training_log(str(tmp_path))["runs"]
    path.write_text("iteration 4/10 | lm loss: NaN |\n")
    log = api.training_log(str(path))
    assert not log["runs"] and log["workflow"]["findings"][0]["code"] == "not_a_number"


def test_console_capture_does_not_merge_with_structured_runs_or_other_trainers(tmp_path):
    (tmp_path / "metrics.jsonl").write_text('{"step":12,"loss":1.8}\n')
    (tmp_path / "train.log").write_text(PIPE)
    (tmp_path / "megatron.txt").write_text(MEGATRON)
    (tmp_path / "notes.txt").write_text(MEGATRON)
    (tmp_path / "stdout.log").write_bytes(b"\x00\xff")
    if os.name != "nt":
        (tmp_path / "training.log").symlink_to(tmp_path / "train.log")
    _, runs = logs.read(tmp_path)
    assert {name: tags["loss"][0][1] for name, tags in runs.items()} == {
        tmp_path.name: 1.8, "train.log": 1.5, "megatron.txt": 1.45,
    }
    mixed = tmp_path / "combined.log"
    mixed.write_text(PIPE + MEGATRON)
    assert set(logs.read(mixed)[1]) == {"combined (DeepSpeed)", "combined (Megatron-LM)"}
    mixed.write_text('{"step":3,"loss":0.95}\n')
    assert logs.read(mixed) == ("Lines of JSON", {"combined": {"loss": [(3, 0.95, None)]}})
