"""The local diagnosis window follows one engine incarnation and one device at a time."""

import json

import pytest

from bluefold import inference_engine, inference_live, metric_loop, training_metrics

START = 1_767_001_234_567
PRIVATE = "private-model-and-worker-name"


def training(series):
    return metric_loop.training(training_metrics.readings(series))


def session():
    return inference_live._Session({}, {})


def observe(state, i, *, at=None, model=PRIVATE, started=100, replica=0, cards=None, selected=None,
            session_id="local", offline=False, gpu_only=False):
    """Use real engine signatures and the same before/after handoff as inference_live_sample."""
    before = (state.previous or {}).get("source")
    tags = f'model_name="{model}",engine="{replica}"'
    text = "\n".join([
        f"process_start_time_seconds {started}",
        f"vllm:num_requests_waiting{{{tags}}} {i}",
        f"vllm:num_requests_running{{{tags}}} {i + 1}",
        f"vllm:prompt_tokens_total{{{tags}}} {100 * i}",
        f"vllm:generation_tokens_total{{{tags}}} {50 * i * (i + 1)}",
    ])
    engine = inference_engine.inspect_metrics("" if offline else text, previous=state.previous, seconds=2)
    state.previous = engine.pop("state") if not gpu_only else None
    sample = dict(at=START + i * 2000 if at is None else at, engine=None if gpu_only else engine,
                  host=None if cards is None else dict(devices=cards))
    return metric_loop.observe(state, sample, selected, before, session_id)


def test_counter_reset_is_a_new_window_even_with_unchanged_process_identity():
    state = session()
    for i in range(6):
        observe(state, i)
    assert state.packets
    after = observe(state, 0, at=START + 12_000)
    assert after["reset"] and not state.packets
    assert readings(after, "waiting") == [[START + 12_000, 0]]
    resumed = observe(state, 1, at=START + 14_000)
    assert not resumed["reset"] and readings(resumed, "outputTokensPerSecond") == [[START + 14_000, 50]]


def readings(analysis, key):
    return next(track["points"] for track in analysis["tracks"] if track["key"] == key)


def test_live_window_and_review_packet_retention_are_bounded_and_independent(monkeypatch):
    state = session()
    monkeypatch.setattr(inference_live, "_sessions", {"local": state})
    for i in range(6):
        first = observe(state, i)
    assert first["findings"][0]["code"] == "queue_pressure"
    reference = dict(session="local", stamp=first["packet"]["stamp"])
    observe(state, 6)
    assert metric_loop.current_packet(reference) == first["packet"]
    for i in range(7, 125):
        latest = observe(state, i)
    assert len(state.history) == 120 and len(state.packets) == 30
    assert metric_loop.current_packet(reference) is None
    assert readings(latest, "waiting") == [[START + i * 2000, i] for i in range(5, 125)]
    assert all(f["n"] <= 120 for f in latest["findings"])
    assert PRIVATE not in json.dumps(latest, allow_nan=False)
    assert {"inputTokens", "outputTokens"}.isdisjoint(track["key"] for track in latest["tracks"])
    current = dict(session="local", stamp=latest["packet"]["stamp"])
    assert metric_loop.current_packet(current) == latest["packet"]
    inference_live.stop_inference_live("local")
    assert metric_loop.current_packet(current) is None


@pytest.mark.parametrize("change", [
    {"started": 999}, {"model": "different"}, {"replica": 2}, {"offline": True},
    {"at": START + 10_000}, {"at": START}, {"at": START + 85_001},
])
def test_identity_change_clock_reversal_or_gap_discards_history_and_approvals(change, monkeypatch):
    state = session()
    monkeypatch.setattr(inference_live, "_sessions", {"local": state})
    for i in range(6):
        first = observe(state, i)
    prior = dict(session="local", stamp=first["packet"]["stamp"])
    assert metric_loop.current_packet(prior) is not None
    after = observe(state, 6, **change)
    assert after["reset"] and len(state.history) == 1
    assert not after["findings"] and not after["packet"]
    assert all(len(track["points"]) == 1 for track in after["tracks"])
    assert metric_loop.current_packet(prior) is None
    if change.get("offline"):
        assert not after["tracks"]
        recovered = observe(state, 7)
        assert recovered["reset"] and readings(recovered, "waiting") == [[START + 14_000, 7]]


def test_same_source_gap_at_threshold_keeps_the_window():
    state = session()
    observe(state, 0)
    result = observe(state, 1, at=START + 75_000)
    assert not result["reset"] and readings(result, "waiting") == [[START, 0], [START + 75_000, 1]]


def test_gpu_join_uses_uuid_across_reordered_cards_and_missing_counters():
    state = session()
    for i in range(8):
        first = dict(index="1", name=PRIVATE, uuid="a", utilization=90 - i, smOccupancy=40 - i)
        second = dict(index="0", name=PRIVATE, uuid="b", utilization=70 + i, smOccupancy=None if i == 2 else 30 + i)
        cards = [first, second] if i % 2 else [second, first]
        result = observe(state, i, gpu_only=True, cards=cards, selected="a" if i < 7 else "b")
    assert result["device"] == "b"
    assert readings(result, "utilization") == [[START + i * 2000, 70 + i] for i in range(8)]
    relation, = result["findings"]
    assert relation["code"] == "gpu_activity"
    assert relation["points"] == [[START + i * 2000, 30 + i, 70 + i] for i in range(8) if i != 2]
    assert PRIVATE not in str(result)
    missing = observe(state, 8, gpu_only=True, cards=[first], selected="b")
    assert not missing["tracks"] and not missing["findings"] and missing["device"] is None
    restored = observe(state, 9, gpu_only=True, cards=[first], selected="a")
    assert len(readings(restored, "utilization")) == 10
    assert readings(restored, "utilization")[:8] == [[START + i * 2000, 90 - i] for i in range(8)]


def test_matched_engine_and_device_pairs_do_not_borrow_missing_samples():
    state = session()
    for i in range(8):
        cards = [] if i == 3 else [dict(uuid="b", smOccupancy=40 + i)]
        result = observe(state, i, cards=cards, selected="b")
    relation = next(f for f in result["findings"] if f["code"] == "gpu_throughput")
    assert relation["points"] == [[START + i * 2000, 50 * i, 40 + i] for i in range(1, 8) if i != 3]


def test_aliases_stay_available_to_compare_but_cannot_silently_drive_automatic_checks():
    losses = [[i, i + 1] for i in range(8)]
    assert training({"train/loss": losses, "gradNorm": losses})["findings"][0]["code"] == "gradient_loss"
    result = training({"TRAIN/loss": losses, "loss": losses, "gradNorm": losses, "test/loss": losses,
                                   "eval_test_loss": losses, PRIVATE: losses})
    assert result["ambiguous"] == 1 and not result["findings"]
    assert {t["key"] for t in result["tracks"]} == {"TRAIN/loss", "loss", "gradNorm"}
    assert PRIVATE not in str(result)


def test_identical_stripped_series_keys_do_not_create_conflicting_manual_choices():
    losses = [[i, i + 1] for i in range(8)]
    result = training({"loss": losses, " loss ": losses[::-1], "grad_norm": losses})
    assert result["ambiguous"] == 1 and not result["findings"]
    assert [track["key"] for track in result["tracks"]] == ["grad_norm"]


def test_sparse_training_alignment_precedes_local_track_limits():
    loss = [[i, 2 - i / 1000, PRIVATE] for i in range(1001)]
    eval_loss = [[0, 2.0], [300, 1.45], [600, 1.12], [900, 1.26], [1000, 1.3]]
    result = training({"loss": loss, "evalLoss": eval_loss, "test_loss": [[0, 0]]})
    assert len(readings(result, "loss")) == 120 and readings(result, "loss")[0][0] == 881
    row = result["findings"][0]
    assert row["code"] == "validation_divergence" and row["n"] == 5
    assert [p[0] for p in row["points"]] == [0, 300, 600, 900, 1000]
    assert row["points"][2] == [600, 1.12, 1.4]
    metric_loop.attach_packet(result, "training", [PRIVATE, "run-1"])
    assert PRIVATE not in json.dumps(result, allow_nan=False) and "test_loss" not in str(result)
