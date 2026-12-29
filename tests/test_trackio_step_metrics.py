"""Keep trainer measurements on the original steps without importing arbitrary metadata."""

import json
import sqlite3

from bluefold.engine.metrics import Trackio
from bluefold.training_metrics import metric_series


def test_trackio_retains_native_sft_and_preference_measurements(tmp_path):
    sample = {
        "train/global_step": 2, "train/loss": 0.21, "train/entropy": 0.15, "train/mean_token_accuracy": 0.85,
        "train/rewards/chosen": 0.5, "train/rewards/rejected": -0.5, "train/rewards/margins": "1.0",
        "train/step_time": 0.78, "train/logps/chosen": "NaN", "train/logits/chosen": True,
        "train/aux_loss": 10**400, "train/PRIVATE": 1, "test/rewards/chosen": 0.43,
    }
    validation = {"train/global_step": 2, "eval/loss": 0.41, "eval/mean_token_accuracy": 0.7}
    db = sqlite3.connect(tmp_path / "trl.db")
    try:
        db.execute("CREATE TABLE metrics (id INTEGER, timestamp TEXT, step INTEGER, metrics TEXT)")
        db.execute("CREATE TABLE system_metrics (id INTEGER, timestamp TEXT, metrics TEXT)")
        for i, data in enumerate((sample, validation, {"PRIVATE": 12}), 1):
            db.execute("INSERT INTO metrics VALUES (?, ?, ?, ?)", (i, "2026-01-01T00:00:00Z", i, json.dumps(data)))
        db.commit()
    finally:
        db.close()
    source = Trackio(tmp_path)
    training, evaluation = source.new()
    assert not source.new()
    assert training == {
        "step": 2, "seconds": 0, "loss": 0.21, "train/mean_token_accuracy": 0.85, "train/entropy": 0.15,
        "train/rewards/chosen": 0.5, "train/rewards/rejected": -0.5, "train/rewards/margins": 1, "train/step_time": 0.78,
    }
    assert evaluation == {"step": 2, "seconds": 0, "evalLoss": 0.41, "eval/mean_token_accuracy": 0.7}
    for row in (training, evaluation):
        charts = metric_series({tag: [(2, value)] for tag, value in row.items()})
        assert {c["source"] for c in charts} == set(row) - {"step"}
