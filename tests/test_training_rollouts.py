"""Rollout audits stay local. Only an explicitly selected group exposes raw text."""

import json

import pytest

from bluefold import training_audit, training_rollouts
from bluefold.api import training_rollouts as audit
from bluefold.engine import Problem, data

PRIVATE = "PRIVATE_ROLLOUT"
ROW = dict(input="First", output="Yes", score=0.5, step=9, gts=PRIVATE)
NORMALIZED = dict(prompt=PRIVATE, completion="No", reward=-0.5, step=10)


@pytest.fixture
def path(tmp_path):
    return tmp_path / f"{PRIVATE}.jsonl"


def write(path, *rows):
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")


def rejected(**options):
    with pytest.raises(Problem) as exc:
        audit(**options)
    assert PRIVATE not in json.dumps(exc.value.as_dict())
    return exc.value


def test_verl_exact_groups_with_interleaved_steps_and_private_metadata(path):
    write(path, ROW, dict(ROW, step=8), dict(ROW, input="First "), dict(ROW, input=PRIVATE, output=PRIVATE),
          dict(ROW, output="yes", score=-1), dict(ROW, score=1), dict(ROW, input="First ", output="Yes "))
    before = {p: p.stat().st_mtime_ns for p in path.parent.rglob("*")}
    report = audit(path)
    assert report == dict(format="verl", stamp=report["stamp"], rows=7, groups=4, comparable=2,
                          flat=1, identical=0, conflicting=1, singletons=2, items=[
        dict(id=1, step=9, count=3, distinct=2, min=-1, max=1, conflicting=True),
        dict(id=2, step=8, count=1, distinct=1, min=0.5, max=0.5, conflicting=False),
        dict(id=3, step=9, count=2, distinct=2, min=0.5, max=0.5, conflicting=False),
        dict(id=4, step=9, count=1, distinct=1, min=0.5, max=0.5, conflicting=False),
    ])
    assert PRIVATE not in json.dumps(report) and "First" not in json.dumps(report)
    assert audit(path, group=1, stamp=report["stamp"]) == dict(prompt="First", answers=[
        dict(text="Yes", score=0.5), dict(text="yes", score=-1), dict(text="Yes", score=1),
    ])
    assert {p: p.stat().st_mtime_ns for p in path.parent.rglob("*")} == before


def test_normalized_preserves_blank_completions_and_multiline_text(path):
    first = dict(NORMALIZED, prompt="Solve\nx² = 4", completion="")
    write(path, first, first, dict(NORMALIZED, step=0, metadata=PRIVATE))
    report = audit(path)
    assert report["format"] == "normalized" and report["comparable"] == report["singletons"] == 1
    assert report["flat"] == report["identical"] == 1 and not report["conflicting"]
    assert audit(path, group=1, stamp=report["stamp"]) == dict(prompt=first["prompt"], answers=[dict(text="", score=-0.5)] * 2)


def test_deterministic_example_and_group_selection():
    report = audit(example=True)
    assert report == audit(example=True)
    assert report["format"] == "example" and report["rows"] == 8
    assert report["groups"] == report["comparable"] == 4 and report["singletons"] == 0
    assert report["flat"] == report["identical"] == 2 and report["conflicting"] == 1
    assert {item["step"] for item in report["items"]} == {42}
    a, b = audit(example=True, group=4, stamp=report["stamp"])["answers"]
    assert a["text"] == b["text"] and a["score"] != b["score"]


def test_selection_requires_matching_stamp_for_whole_file(path):
    write(path, ROW, dict(ROW, input=PRIVATE))
    stamp = audit(path)["stamp"]
    for group in [True, 0, -1, "1", 1.0, 3]:
        rejected(path=path, group=group, stamp=stamp)
    rejected(path=path, group=1)
    rejected(path=path, stamp=stamp)
    rejected(example=True, group=1, stamp=stamp)
    # Even an edit to another group's ignored metadata invalidates the preview.
    write(path, ROW, dict(ROW, input=PRIVATE, gts="changed"))
    assert rejected(path=path, group=1, stamp=stamp).code == "changed"
    assert audit(path)["stamp"] != stamp


@pytest.mark.parametrize("invalid", [
    [], None, {}, NORMALIZED, {**NORMALIZED, **ROW}, dict(ROW, score=True), dict(ROW, score="1"),
    dict(ROW, score=float("nan")), dict(ROW, score=float("inf")), dict(ROW, score=10**400),
    dict(ROW, step=True), dict(ROW, step=1.0), dict(ROW, step=-1), dict(ROW, input=" "),
    dict(ROW, input=[PRIVATE]), dict(ROW, output=None), dict(ROW, output="\ud800"),
])
def test_malformed_mixed_or_ambiguous_rows_never_leak_data(path, invalid):
    write(path, ROW, invalid)
    rejected(path=path)


@pytest.mark.parametrize("content", [b"\n ", b"\xff", b'{"PRIVATE_ROLLOUT":', b'{"step": ' + b"[" * 2000])
def test_reject_corrupt_files(path, content):
    path.write_bytes(content)
    rejected(path=path)


def test_require_a_single_regular_jsonl_file(path):
    rejected()
    rejected(path=path)
    write(path, ROW)
    rejected(path=path, example=True)
    rejected(example=1)
    for suffix in (".parquet", ".csv", ".json", ".ndjson"):
        other = path.with_suffix(suffix)
        write(other, ROW)
        rejected(path=other)
    folder = path.with_name("folder.jsonl")
    folder.mkdir()
    rejected(path=folder)
    link = path.with_name("link.jsonl")
    try:
        link.symlink_to(path)
    except OSError:
        pytest.skip("Links are unavailable")
    rejected(path=link)


def test_bounds_are_enforced_without_partial_results(path, monkeypatch):
    write(path, ROW, ROW)
    stamp = audit(path)["stamp"]
    monkeypatch.setattr(training_rollouts, "_PREVIEW_BYTES", 10)
    rejected(path=path, group=1, stamp=stamp)
    assert audit(path)["rows"] == 2
    monkeypatch.setattr(data, "LIMIT", 1)
    rejected(path=path)
    monkeypatch.setattr(data, "LIMIT", 2)
    monkeypatch.setattr(training_audit, "_MAX_BYTES", 100)
    rejected(path=path)
    monkeypatch.setattr(training_audit, "_MAX_BYTES", 1024)
    monkeypatch.setattr(training_audit, "_MAX_RECORD", 50)
    rejected(path=path)


def test_reward_mix_replays_fixed_answers_and_rechecks_group_identity():
    options = dict(example=True, compare_reward="style", signals=True)
    report = audit(**options)
    assert report["rows"] == 12 and report["comparable"] == 6
    assert "Paris" not in json.dumps(report)
    assert [s["weightB"] for s in report["signals"]] == [0, 25, 50, 75, 100]
    assert [s["active"] for s in report["signals"]] == [4, 6, 3, 6, 6]
    half, mostly_b = report["signals"][2:4]
    assert half["lost"] == [1, 3, 4] and half["gained"] == [2, 5] and not half["switched"]
    assert mostly_b["switched"] == [1, 3, 4] and not mostly_b["lost"]
    assert mostly_b["longer"] == 6 and mostly_b["shorter"] == mostly_b["equal"] == 0
    assert [p["active"] for p in half["history"]] == [1, 0, 2]
    assert [p["groups"] for p in half["history"]] == [2, 2, 2]
    detail = audit(**options, group=1, stamp=report["stamp"])
    assert detail["signals"][2] == dict(weightB=50, scores=[0.5, 0.5], centered=[0.0, 0.0], standardized=None)
    assert detail["signals"][3]["centered"] == [-0.25, 0.25]
    assert detail["signals"][3]["standardized"] == pytest.approx([-(0.5**0.5), 0.5**0.5])
    assert rejected(example=True, group=1, stamp=report["stamp"]).code == "changed"
    rejected(example=True, compare_reward="unknown", signals=True)
    rejected(example=True, signals=1)


def test_signal_is_group_relative_excludes_singletons_and_averages_ties(path):
    write(path, dict(ROW, step=0), dict(ROW, output="a", score=-1), dict(ROW, output="bcd", score=-1),
          dict(ROW, output="12", score=2), dict(ROW, output="34", score=2))
    report = audit(path, signals=True)
    signal, = report["signals"]
    assert signal["history"] == [dict(step=9, groups=1, active=1)]
    assert signal["ties"] == signal["equal"] == 1 and signal["longer"] == signal["shorter"] == 0
    singleton = audit(path, group=1, stamp=report["stamp"], signals=True)
    assert singleton["signals"][0]["standardized"] is None
    assert "signals" not in audit(path, group=2, stamp=report["stamp"])
    result = audit(path, group=2, stamp=report["stamp"], signals=True)
    assert result["signals"][0]["centered"] == [-1.5, -1.5, 1.5, 1.5]


def test_jsonl_compare_uses_complete_rows_binds_selected_field_and_private_metadata(path):
    write(path, dict(NORMALIZED, reward=0.3, style=0, second=0), dict(NORMALIZED, reward=0, style=.1, second=.1),
          dict(NORMALIZED, reward=99, style=None), dict(NORMALIZED, reward=-88))
    report = audit(path, compare_reward="style", signals=True)
    assert PRIVATE not in json.dumps(report)
    assert report["coverage"] == dict(total=4, skipped=2, scoredA=4, scoredB=2)
    assert report["rows"] == 2 and report["groups"] == 1
    assert report["signals"][3]["lost"] == [1]  # 25% of 0.3 equals 75% of 0.1
    assert report["signals"][4]["switched"] == [1]
    assert audit(path, compare_reward="style")["stamp"] == report["stamp"]
    for changed in ("second", None):
        assert rejected(path=path, compare_reward=changed, group=1, stamp=report["stamp"]).code == "changed"
    for invalid in ("reward", "step", "advantages", "index", True, ["style"], "bad field", "missing"):
        rejected(path=path, compare_reward=invalid, signals=True)
    for bad_value in (True, "1", float("inf"), float("nan"), 10**400):
        write(path, dict(NORMALIZED, style=bad_value))
        rejected(path=path, compare_reward="style", signals=True)


def test_replay_distinguishes_winner_swaps_from_partial_ties(path):
    write(path, dict(ROW, output="one", score=1, style=0),
          dict(ROW, output="two", score=1, style=1), dict(ROW, output="three", score=0, style=1))
    source, *_, target = audit(path, compare_reward="style", signals=True)["signals"]
    assert source["ties"] == target["ties"] == 1
    assert target["switched"] == []  # "two" belongs to both sets of winners
    assert target["longer"] == 1


def test_replay_caps_chart_preserves_totals_and_step_order(path):
    write(path, *(dict(ROW, step=i, score=s) for i in reversed(range(145)) for s in [0, 1]))
    signal, = audit(path, signals=True)["signals"]
    assert signal["active"] == signal["stepCount"] == 145
    steps = [p["step"] for p in signal["history"]]
    assert steps == sorted(set(steps)) and len(steps) == 120 and (steps[0], steps[-1]) == (0, 144)


def test_parquet_replay_has_the_same_pairwise_support_as_jsonl(tmp_path):
    pa = pytest.importorskip("pyarrow")
    pq = pytest.importorskip("pyarrow.parquet")
    file = tmp_path / "rollouts.parquet"
    pq.write_table(pa.table(dict(step=[5]*3, prompt=[PRIVATE]*3, completion=["A", "B", PRIVATE],
                                 accuracy=[1., 0., 99.], style=[0., 1., None])), file)
    report = audit(file, reward="accuracy", compare_reward="style", signals=True)
    assert report["coverage"]["skipped"] == 1 and PRIVATE not in json.dumps(report)
    assert report["signals"][2]["lost"] == [1] and report["signals"][-1]["switched"] == [1]
