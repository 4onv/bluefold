"""Prepare mixed exports without a live model, GPU or provider."""

import json
import os
from pathlib import Path

import pytest

from bluefold import api, projects, training_preparation
from bluefold.engine import Problem, data

from .conftest import write


@pytest.fixture
def inputs(place):
    root = projects.remember(place / "project")["folder"]
    a = place / "private-export.csv"
    b = place / "round.votes.jsonl"
    reserved = place / "validation.jsonl"
    a.write_text("caseText,replyFinal,contact\n" +
                 "".join(f"Ticket {i},answer {i},SECRET\n" for i in range(12)) +
                 "ticket   0,answer 0,a\nTicket 1,other,b\nBlank, ,c\nTicket 99,held,d\n")
    votes = [dict(request_body=f"Question {i}", option_A="yes", option_B="no", reviewer_pick="A" if i % 2 else "B")
             for i in range(12)]
    write(b, [*votes, dict(votes[0], reviewer_pick="A"), dict(votes[1], reviewer_pick="tie"),
              dict(votes[2], option_A=None), dict(votes[3], option_A="no"), dict(votes[4], request_body="Question 99")])
    write(reserved, [dict(id=101, prompt="ticket 99", response=1), dict(prompt="Question 99", response="PRIVATE")])
    return root, dict(paths=[str(a), str(b)], reserved=[str(reserved)])


def inspect(inputs):
    project, files = inputs
    inventory = api.training_inventory(**files)
    mappings = [info["mapping"] for info in inventory["sources"]]
    return project, dict(**files, mappings=mappings, stamp=inventory["stamp"])


def test_multi_source_preview_and_materialization(inputs):
    root, review = inspect(inputs)
    files = [Path(p) for p in review["paths"] + review["reserved"]]
    source = [f.read_bytes() for f in files]
    preview = api.preview_training_preparation(**review)
    assert preview["pools"] == {"sft": 11, "dpo": 11}
    assert preview["held"] == 11 and preview["reasons"] == {
        "Repeated example": 1, "Conflicting answers": 4, "Incomplete preference": 1,
        "Missing answer": 1, "Held-out overlap": 2, "Identical answers": 1, "Unresolved vote": 1,
    }
    assert {(r["source"], r["row"]) for r in preview["examples"] if r["reason"] == "Conflicting answers"} == {
        ("S1", 2), ("S1", 14), ("S2", 1), ("S2", 13)}
    assert "Ticket" not in json.dumps(preview) and not (Path(root) / "uploads").exists()
    approved = dict(review, project=root, stamp=preview["stamp"], approved=True)
    for method in ("sft", "dpo"):
        output = api.prepare_training_data(**approved, method=method)
        path = Path(output["file"])
        assert path.is_relative_to(Path(root) / "uploads")
        review_file = path.with_name("preparation.json")
        manifest = json.loads(review_file.read_text())
        assert manifest["issues"] == preview["examples"] and manifest["method"] == method
        assert "SECRET" not in review_file.read_text() + path.read_text()
        if os.name != "nt":
            assert not (path.stat().st_mode | review_file.stat().st_mode) & 0o077
        split = api.split(root, output["file"], method="auto")
        assert split["method"] == method
        audit = api.training_data_audit(**split["files"], method="auto")
        assert audit["method"] == method and audit["ready"]
        if method == "dpo":
            for row in data.read(path, needs=["chosen", "rejected"]):
                i = int(row.question.split()[-1])
                assert row.chosen == ("yes" if i % 2 else "no")
        else:
            assert len(data.read(path)) == 11
        assert api.prepare_training_data(**approved, method=method)["file"] != str(path)
    assert [f.read_bytes() for f in files] == source


def test_agent_request_is_reviewed_and_schema_only(inputs, planner):
    root, files = inputs
    inventory = api.training_inventory(**files)
    args = dict(**files, project=root, agent="planner", stamp=inventory["stamp"])
    for approval in (False, None, 1, "on"):
        with pytest.raises(Problem, match="Review"):
            api.suggest_training_mapping(**args, approved=approval)
    with pytest.raises(Problem, match="changed"):
        api.suggest_training_mapping(**dict(args, stamp="outdated"), approved=True)
    assert not planner.prompts()
    answer = dict(mappings=[s["mapping"] for s in inventory["sources"]])
    planner.plan(answer)
    assert api.suggest_training_mapping(**args, approved=True) == answer
    prompt = planner.prompts()[0]
    assert inventory["message"] in prompt and "caseText" in prompt and "reviewer_pick" in prompt
    for private in (root, "Ticket 1", "Question 99", "SECRET", "PRIVATE", "private-export", "contact", "validation.jsonl"):
        assert private not in prompt
    answer["mappings"][0]["response"] = "contact"
    planner.plan(answer)
    with pytest.raises(Problem, match="available column"):
        api.suggest_training_mapping(**args, approved=True)


@pytest.mark.parametrize("change", [
    {"response": "missing"}, {"prompt": "replyFinal"}, {"code": "pass"}, {"response": ["text"]},
    {"source": "S3"}, {"mode": "review"}, {"mode": "ppo"}, {"chosen": "replyFinal"},
])
def test_mapping_must_use_distinct_existing_columns(inputs, change):
    _, args = inspect(inputs)
    args["mappings"][0].update(change)
    with pytest.raises(Problem):
        api.preview_training_preparation(**args)


@pytest.mark.parametrize("change", ["source", "exclusions", "mapping", "approval", "project"])
def test_write_requires_the_exact_preview(inputs, change):
    project, args = inspect(inputs)
    preview = api.preview_training_preparation(**args)
    save = dict(args, stamp=preview["stamp"], method="sft", approved=True, project=project)
    if change == "source":
        file = Path(args["paths"][0])
        file.write_text(file.read_text().replace("answer 2", "revised 2"))
    elif change == "exclusions":
        save["reserved"] = []
    elif change == "mapping":
        args["mappings"][0].update(prompt="replyFinal", response="caseText")
    elif change == "approval":
        save["approved"] = 1
    else:
        save["project"] = str(Path(project).parent)
    with pytest.raises(Problem):
        api.prepare_training_data(**save)
    assert not (Path(project) / "uploads").exists()
    if change == "source":
        with pytest.raises(Problem, match="changed"):
            api.preview_training_preparation(**args)


def test_editable_mapping_deduplicates_across_files(place):
    files = [place / "one.jsonl", place / "two.jsonl"]
    write(files[0], [dict(event=f"What {i}?", verdict=f"result {i}") for i in range(11)])
    write(files[1], [dict(question="What 1?", winner="approved", loser="no"),
                     dict(question="WHAT  1?", winner="no", loser="approved")])
    inventory = api.training_inventory(files)
    mappings = [s["mapping"] for s in inventory["sources"]]
    mappings[0].update(prompt="event", response="verdict")
    preview = api.preview_training_preparation(files, mappings, inventory["stamp"])
    assert preview["pools"] == {"sft": 11, "dpo": 0} and preview["held"] == 2
    write(files[1], [dict(prompt="WHAT  1?", answer="contradiction"), dict(prompt="What 2?", answer="result 2")])
    updated = api.training_inventory(files)
    mappings[1] = updated["sources"][1]["mapping"]
    preview = api.preview_training_preparation(files, mappings, updated["stamp"])
    assert preview["pools"] == {"sft": 10} and preview["reasons"] == {"Conflicting answers": 2, "Repeated example": 1}


@pytest.mark.parametrize("label", ["validation", "Test", "unsure", None])
def test_split_labels_and_heldout_files_do_not_enter_training(place, label):
    file = place / "items.jsonl"
    write(file, [dict(prompt="name", response="value", split=label)])
    with pytest.raises(Problem, match="split label"):
        api.training_inventory([file])
    with pytest.raises(Problem, match="Exclude questions"):
        api.training_inventory([place / "test.jsonl"])


def test_unreadable_or_unbounded_sources_fail_closed(inputs, monkeypatch):
    root, files = inputs
    path = Path(root).parent / "data.jsonl"
    path.write_text("private malformed text\n")
    for invalid in ([], [path], [str(path)] * 9, ["//host/data.jsonl"], files["paths"] * 2, [None], files["paths"][0]):
        with pytest.raises(Problem) as caught:
            api.training_inventory(invalid)
        assert "private malformed" not in str(caught.value)
    monkeypatch.setattr(training_preparation.data, "LIMIT", 12)
    with pytest.raises(Problem):
        api.training_inventory(**files)


def test_failed_manifest_does_not_leave_a_partial_copy(inputs, monkeypatch):
    root, args = inspect(inputs)
    report = api.preview_training_preparation(**args)

    def fail(*unused):
        raise OSError("No space")

    monkeypatch.setattr(training_preparation, "write_json", fail)
    with pytest.raises(Problem):
        api.prepare_training_data(**dict(args, stamp=report["stamp"]), project=root, method="sft", approved=True)
    assert not list((Path(root) / "uploads").iterdir())
