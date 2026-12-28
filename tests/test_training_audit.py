"""Preflight uses the engine's row semantics and only returns fixed messages and aggregates."""

import json

import pytest

from bluefold import api, training_audit
from bluefold.engine import Problem, data
from bluefold.training_audit import training_data_audit

from .conftest import write

SECRET = "PRIVATE_DATA"


def issues(report, split="train"):
    return {item["code"]: item for item in report["issues"] if item["split"] == split}


def test_aggregate_lengths_imbalance_and_no_writes(place, planner):
    path = place / f"{SECRET}.jsonl"
    write(path, [dict(prompt="é" * i, response="yes" if i <= 16 else "no", **{SECRET: SECRET}) for i in range(1, 21)])
    before = {p: p.stat().st_mtime_ns for p in place.rglob("*")}
    report = training_data_audit(path, "practice.jsonl", test="test.jsonl")
    assert report["ready"] and report["rows"] == api.check_files(path, "practice.jsonl", "test.jsonl")["rows"]
    assert report["stats"]["train"] == dict(valid=20, unique=20, duplicates=0, conflicts=0,
                                              promptP95=19, answerP95=3, topAnswerShare=0.8)
    assert "test" not in report["stats"] and not issues(report, "test")
    assert issues(report)["imbalance"]["count"] == 16
    assert issues(report)["unused"]["rows"] == [1, 2, 3, 4, 5]
    assert all(i["severity"] == "warning" for i in report["issues"])
    assert SECRET not in json.dumps(report) and str(place) not in json.dumps(report)
    assert not planner.prompts()
    assert before == {p: p.stat().st_mtime_ns for p in place.rglob("*")}


def test_stamp_binds_method_and_each_split_without_paths(place):
    files = {"train": place / "train.jsonl", "practice": place / "practice.jsonl", "test": place / "test.jsonl"}
    for part in ("train", "practice"):
        write(files[part], [dict(prompt=part, response="yes", chosen="yes", rejected="no")])
    report = training_data_audit(**files)
    stamp = report["stamp"]
    assert len(stamp) == 64 and training_data_audit(**files, method="dpo")["stamp"] != stamp
    assert training_data_audit(files["train"], files["practice"])["stamp"] != stamp
    for part, path in files.items():
        other = place / "other.jsonl"
        other.write_bytes(path.read_bytes())
        changed = {**files, part: other}
        assert training_data_audit(**changed) == report
        other.write_bytes(other.read_bytes().replace(b"yes", b"new"))
        assert training_data_audit(**changed)["stamp"] not in (stamp, None)


@pytest.mark.parametrize("method", ["sft", "dpo"])
def test_converted_files_are_accepted(place, method):
    source = place / "source.json"
    source.write_text(json.dumps([dict(prompt=f"Q {i}", chosen=f"A {i}", rejected="other") for i in range(20)]))
    split = api.split(str(place), str(source), method)
    report = training_data_audit(**split["files"], method=method)
    assert report["ready"] and report["rows"] == split["rows"]
    assert issues(report, "practice")["small"]["severity"] == "warning"
    assert issues(report, "test")["small"]["rows"] == []


def test_canonical_prompt_keys_and_held_out_privacy(place):
    (place / "train.csv").write_text('\ufeffprompt,response\n"A  multi\n line prompt",ok\n')
    write(place / "practice.jsonl", [dict(messages=[
        dict(role="system", content=SECRET), dict(role="user", content="a MULTI line prompt"),
        dict(role="assistant", content="ok"),
    ])])
    write(place / "test.jsonl", [dict(prompt="A multi line prompt", id=SECRET, response=SECRET),
                                 dict(prompt=SECRET, response=" ")])
    report = training_data_audit("train.csv", "practice.jsonl", test="test.jsonl")
    assert not report["ready"] and report["stamp"] is None
    assert report["stats"]["train"]["valid"] == 1 and report["stats"]["practice"]["valid"] == 1
    assert issues(report, "practice")["overlap"]["rows"] == [1]
    assert set(issues(report, "test")) == {"invalid", "overlap"}
    assert all(not issue["rows"] for issue in issues(report, "test").values())
    assert SECRET not in json.dumps(report)


def test_duplicate_prompt_id_and_conflict_are_distinct(place):
    path = place / "train.jsonl"
    same = dict(prompt="same", response="a")
    write(path, [same, dict(same, id="second")])
    report = training_data_audit(path, "practice.jsonl")
    assert report["ready"] and set(issues(report)) == {"duplicate"}
    assert report["rows"]["test"] == 0
    write(path, [same, same, dict(prompt="Same", id=SECRET, response="b"), dict(prompt="other", id=SECRET, response="a")])
    report = training_data_audit(path, "practice.jsonl")
    assert not report["ready"] and SECRET not in json.dumps(report)
    assert issues(report)["id"]["rows"] == [2, 4]
    assert issues(report)["duplicate"]["rows"] == [2, 3]
    assert issues(report)["conflict"]["rows"] == [3]
    assert report["stats"]["train"]["duplicates"] == 2
    assert report["stats"]["train"]["conflicts"] == 1
    with pytest.raises(Problem):
        api.check_files(path, "practice.jsonl")


def test_dpo_distinguishes_bad_and_contradictory_pairs(place):
    practice = place / "practice.jsonl"
    train = place / "train.jsonl"
    pair = dict(prompt="choose", chosen="one", rejected="two")
    write(practice, [dict(pair, prompt="practice")])
    rows = [pair, dict(pair, id="other", chosen="three")]
    write(train, rows)
    assert training_data_audit(train, practice, "dpo", "test.jsonl")["ready"]
    write(train, [*rows, dict(pair, id=SECRET, chosen="two", rejected="one"), dict(pair, rejected=" one "),
                  dict(pair, response="other"), dict(pair, chosen=None), dict(pair, rejected="  ")])
    write(practice, [dict(prompt="p", response="a")])
    report = training_data_audit(train, practice, "dpo", "test.jsonl")
    assert not report["ready"] and SECRET not in json.dumps(report)
    assert issues(report)["conflict"]["rows"] == [3]
    assert issues(report)["identical"]["rows"] == [4]
    assert issues(report)["target"]["rows"] == [5]
    assert issues(report)["preference"]["rows"] == [6, 7]
    assert issues(report, "practice")["preference"]["rows"] == [1]
    assert not issues(report, "test")


def test_malformed_truncated_non_utf8_and_empty(place):
    path = place / "train.jsonl"
    write(path, [dict(prompt=" "), dict(prompt="x"), dict(messages=[None]), [], dict(prompt="q", response="ok")])
    with path.open("a") as stream:
        stream.write('{"' + SECRET)
    report = training_data_audit(path, "practice.jsonl")
    assert report["rows"]["train"] == 6 and report["stats"]["train"]["valid"] == 1
    assert issues(report)["invalid"]["rows"] == [1, 3]
    assert issues(report)["response"]["rows"] == [2]
    assert issues(report)["format"]["rows"] == [4, 6]
    assert not report["ready"] and SECRET not in json.dumps(report)
    path.write_bytes(b"\xff")
    assert "format" in issues(training_data_audit(path, "practice.jsonl"))
    path.write_text(" \n")
    assert "empty" in issues(training_data_audit(path, "practice.jsonl"))


def test_file_and_record_limits(place, monkeypatch):
    for path in (None, place, place / f"{SECRET}.jsonl", "not-local:thing.txt"):
        report = training_data_audit(path, "practice.jsonl")
        assert not report["ready"] and "file" in issues(report) and SECRET not in json.dumps(report)
    with pytest.raises(Problem):
        training_data_audit("train.jsonl", "practice.jsonl", method="other")
    monkeypatch.setattr(data, "LIMIT", 10)
    assert "limit" in issues(training_data_audit("train.jsonl", "practice.jsonl"))
    monkeypatch.setattr(training_audit, "_MAX_BYTES", 20)
    assert "size" in issues(training_data_audit("train.jsonl", "practice.jsonl"))
    monkeypatch.setattr(training_audit, "_MAX_BYTES", 4096)
    monkeypatch.setattr(training_audit, "_MAX_RECORD", 20)
    (place / "train.csv").write_text('prompt,response\n"first line\nsecond line",a\n')
    assert "size" in issues(training_data_audit("train.csv", "practice.jsonl"))
