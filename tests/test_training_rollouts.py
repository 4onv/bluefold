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
