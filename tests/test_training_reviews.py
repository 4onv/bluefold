"""The practice decision is local, immutable, and separate from the final test."""

import json

import pytest

from bluefold import api, traces
from bluefold.engine import Problem, answers
from bluefold.engine.project import Project

from .test_training_comparison import ONE, TWO, finish


def test_review_is_idempotent_private_and_historical(place, new, monkeypatch):
    new()
    p = Project(place)
    finish(p, ONE, matches=(0, 1, 2, 3))
    before = p.history.read_bytes()
    for name in ("test", "use_test", "kept_back"):
        monkeypatch.setattr(Project, name, lambda *a: pytest.fail("Reviews must never access held-out data"))
    preview = api.training_comparison(".", ONE)
    assert "reviewId" not in preview and preview["practice"]["fixed"] == 2
    with pytest.raises(Problem, match="changed"):
        api.record_training_review(".", ONE, "stale", "advance")
    with pytest.raises(Problem, match="Choose"):
        api.record_training_review(".", ONE, preview["stamp"], "release")
    with pytest.raises(Problem, match="2,000"):
        api.record_training_review(".", ONE, preview["stamp"], "revise", "a" * 2001)
    args = (".", ONE, preview["stamp"], "advance", "Local review note")
    saved = api.record_training_review(*args)
    assert api.record_training_review(*args) == saved
    key = saved["id"]
    with pytest.raises(Problem, match="already exists"):
        api.record_training_review(".", ONE, preview["stamp"], "revise")
    assert api.training_comparison(".", ONE) == dict(preview, reviewId=key)
    review = api.training_review(".", key)
    assert not review["stale"] and review["comparison"] == preview
    assert review["note"] == args[-1]
    with traces.store(".") as db:
        raw = db.execute("SELECT record FROM training_reviews").fetchone()[0]
        assert "cases" not in json.loads(raw)["comparison"] and "private mistake" not in raw
    entry = next(x for x in api.project_experiments(".") if x["kind"] == "training_review")
    assert entry["ref"] == {"reviewId": key} and entry["workspace"] == "training"
    assert entry["status"] == "decided" and args[-1] not in json.dumps(entry)
    api.organize_experiment(".", entry["id"], entry["stamp"], "pin")
    assert api.project_experiments(".")[0]["id"] == entry["id"]
    assert p.history.read_bytes() == before
    path = answers.file_of(p, ONE, "practice", False)
    path.write_bytes(path.read_bytes().replace(b"private mistake", b"another mistake"))
    old = api.training_review(".", key)
    assert old["stale"] and old["comparison"]["cases"] == []
    assert old["comparison"]["practice"] == preview["practice"]
    with pytest.raises(Problem, match="changed"):
        api.record_training_review(*args)
    assert "reviewId" not in api.training_comparison(".", ONE)
    with pytest.raises(Problem, match="no longer"):
        api.training_review(".", "invalid")


def test_net_gain_cannot_hide_regression_or_capped_output(place, new):
    new()
    p = Project(place)
    finish(p, ONE, matches=(0, 1, 3, 4))
    report = api.training_comparison(".", ONE)
    assert report["practice"]["fixed"] == 3 and report["practice"]["regressed"] == 1
    with pytest.raises(Problem, match="regressions"):
        api.record_training_review(".", ONE, report["stamp"], "advance")
    api.record_training_review(".", ONE, report["stamp"], "revise")
    new()
    with pytest.raises(Problem, match="Match at least"):
        api.record_training_review(".", TWO, api.training_comparison(".", TWO)["stamp"], "revise")
    finish(p, TWO, matches=(0, 1, 2, 3, 4), capped=(29,))
    report = api.training_comparison(".", TWO, ONE)
    assert report["practice"]["regressed"] == 0 and not report["comparable"]
    with pytest.raises(Problem, match="complete"):
        api.record_training_review(".", TWO, report["stamp"], "advance", baseline=ONE)
    saved = api.record_training_review(".", TWO, report["stamp"], "keep_baseline", baseline=ONE)
    assert api.training_review(".", saved["id"])["comparison"]["baseline"] == ONE


def test_read_only_walkthrough_uses_practice_scoring(place, monkeypatch):
    monkeypatch.setattr(Project, "events", lambda *a: pytest.fail("No project access"))
    report = api.training_comparison_example()
    assert report["example"] and not report["comparable"]
    assert report["practice"] == dict(total=40, paired=40, before=30, after=34, fixed=5, regressed=1,
                                       failing=5, retained=29, capped=0, unverified=0)
    broken, = [c for c in report["cases"] if c["outcome"] == "regressed"]
    assert broken == dict(id="RF-030", outcome="regressed")
    detail = api.training_comparison_example(broken["id"])
    assert detail["before"] == detail["right"] == "pending" and detail["after"] == "settled"
    with pytest.raises(Problem, match="receipt"):
        api.training_comparison_example("not a receipt")
