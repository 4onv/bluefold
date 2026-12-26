import json
from math import comb

import pytest

from bluefold import api, verdict
from bluefold.engine import Problem
from bluefold.engine.evidence import paired
from bluefold.engine.project import Project

from .conftest import write
from .test_improve import done


def finished(new, *more):
    name = new(*more)["run"]
    api.start(".", name)
    while (state := api.run(".", name)["state"]) != "finished":
        assert state in ("waiting", "running")
    return name


def test_the_rule_is_the_exact_sign_test():
    """Counted with whole numbers, without the engine's own shortcuts."""
    for n in (30, 60, 200):
        for fixed in range(0, n + 1, 7):
            for broken in range(0, n - fixed + 1, 7):
                m, found = fixed + broken, paired(n, fixed, broken)
                assert found["p"] == pytest.approx(sum(comb(m, k) for k in range(fixed, m + 1)) / 2**m, rel=1e-9)
                assert found["reverse"] == pytest.approx(sum(comb(m, k) for k in range(broken, m + 1)) / 2**m, rel=1e-9)
    assert paired(30, 5, 0)["p"] <= 0.05 < paired(30, 4, 0)["p"]


def test_better_once(new, place):
    finished(new)
    task = done(api.verdict(".", "run-0001"))
    found = task["result"]
    assert task["state"] == "done", task
    assert (found["verdict"], found["better"], found["worse"], found["questions"], found["rightBefore"], found["rightAfter"]) == ("better", 30, 0, 30, 0, 30)
    assert found["chance"] < 1e-8 and "fewer than 1 of 1,000 cases" in found["sentence"] and api.verdicts(".") == {"run-0001": found}
    assert [e["verdict"] for e in map(json.loads, (place / "history.jsonl").read_text().splitlines()) if e["event"] == "verdict"] == ["better"]
    with pytest.raises(Problem, match="already checked"):
        api.verdict(".", "run-0001")
    finished(new)
    with pytest.raises(Problem, match="already used by run-0001"):
        api.verdict(".", "run-0002")


def test_it_says_when_the_two_sides_were_not_asked_alike(new, monkeypatch):
    finished(new)
    note = "An answer counts as right when it is the same text as the right answer."
    assert done(api.verdict(".", "run-0001"))["result"]["note"] == note
    row = api.run(".", "run-0001")
    row["answers"]["test"]["atOnce"] = dict(sameWay=False, trained={"32": 30}, before={"16": 30}, text="30 of 30 questions were not answered in the same way on both sides.")
    monkeypatch.setattr(api, "run", lambda project, run: row)
    assert verdict.conclude(Project("."), "run-0001")["note"] == f"{note} 30 of 30 questions were not answered in the same way on both sides."


def test_too_few_questions_never_give_a_verdict(new, place):
    write(place / "test.jsonl", [{"prompt": f"test question {i}", "response": "yes"} for i in range(29)])
    finished(new)
    found = done(api.verdict(".", "run-0001"))["result"]
    assert found["verdict"] == "uncertain" and found["sentence"].startswith("Only 29 test questions, and at least 30 are needed")


def test_no_change_and_worse(new, place):
    write(place / "test.jsonl", [{"prompt": f"test question {i}", "response": "maybe"} for i in range(30)])
    finished(new)
    found = done(api.verdict(".", "run-0001"))["result"]
    assert found["verdict"] == "uncertain" and "changed no answer" in found["sentence"]
    write(place / "test.jsonl", [{"prompt": f"other test question {i}", "response": "no"} for i in range(30)])
    finished(new)
    found = done(api.verdict(".", "run-0002"))["result"]
    assert (found["verdict"], found["worse"]) == ("worse", 30)


def test_what_is_missing(new, ft, place):
    new()
    with pytest.raises(Problem, match="has not finished training"):
        api.verdict(".", "run-0001")
    files = [x for part in ("train", "practice") for x in ("--" + part, place / f"{part}.jsonl")]
    model = next((place / "models--some--model/snapshots").iterdir())
    ft("new", *files, "--model-dir", model, "--max-steps", 5)
    ft("run", "run-0002")
    with pytest.raises(Problem, match="no test questions yet"):
        api.verdict(".", "run-0002")
