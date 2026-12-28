"""A reader's assessment belongs only to the reviewed finding in the local, immutable report."""

import json
from collections import OrderedDict

import pytest

from bluefold import agents, api, paper_sources, papers, platforms
from bluefold.engine import Problem

from .test_studies import FIRST, SECOND, TOPIC, paper, reply


@pytest.fixture
def report(place, monkeypatch):
    monkeypatch.setattr(platforms, "WINDOWS", False)
    monkeypatch.setattr(papers, "_recent", OrderedDict())
    monkeypatch.setattr(paper_sources, "search", lambda q: [paper(FIRST), paper(SECOND)])
    sources = api.research_sources("agent", "public")
    answer = reply(sources)
    answer["findings"] = [dict(claim=s["text"], evidence=[dict(id=s["id"], quote=s["text"])]) for s in sources]

    def ask(agent, prompt, schema, **kwargs):
        payload = json.loads(prompt.split("\n\n")[-1])
        fields = ("id", "kind", "title", "text", "published")
        assert payload == {"topic": TOPIC, "sources": [{k: s[k] for k in fields} for s in sources]}
        return {"answer": answer}

    monkeypatch.setattr(agents, "ask", ask)
    return api.research_brief(TOPIC, [s["ref"] for s in sources], "codex")


def test_reader_judgments_are_independent_of_agent_and_report_snapshot(report):
    id = report["id"]
    assert api.research_report(id) == report
    assert api.review_research_finding(id, 1, "unclear") == ["", "unclear"]
    assert api.review_research_finding(id, 0, "supports", previous="") == ["supports", "unclear"]
    assert api.review_research_finding(id, 1, "contradicts", previous="unclear") == ["supports", "contradicts"]
    with pytest.raises(Problem) as stale:
        api.review_research_finding(id, 1, "", previous="unclear")
    assert stale.value.code == "changed"
    assert api.research_report(id) == dict(report, reviews=["supports", "contradicts"])
    with papers._store() as db:
        assert json.loads(db.execute("SELECT report FROM research_reports WHERE id=?", (id,)).fetchone()[0]) == report
    assert "reviews" not in api.research_reports()[0]
    another = api.research_brief(TOPIC, [s["ref"] for s in report["sources"]], "codex")
    assert api.research_report(another["id"]) == another
    assert api.review_research_finding(id, 0, "") == ["", "contradicts"]
    assert api.review_research_finding(id, 1, "") == ["", ""]
    assert api.research_report(id) == report


def test_rejects_invalid_or_deleted_reviews(report):
    id = report["id"]
    for bad in (None, False, True, -1, 2, 0.5, "0", [], {}):
        with pytest.raises(Problem):
            api.review_research_finding(id, bad, "supports")
    for bad in (None, True, [], {}, "verified", "private notes"):
        with pytest.raises(Problem):
            api.review_research_finding(id, 0, bad)
    for bad in ("../other", None, "a" * 31, False, []):
        with pytest.raises(Problem):
            api.review_research_finding(bad, 0, "supports")
    assert api.research_report(id) == report
    api.review_research_finding(id, 0, "unclear")
    api.remove_research_report(id)
    with pytest.raises(Problem) as missing:
        api.review_research_finding(id, 0, "supports")
    assert missing.value.code == "not_found"
    with papers._store() as db:
        assert not db.execute("SELECT * FROM research_finding_reviews").fetchall()


def test_assessment_never_follows_a_changed_or_corrupt_finding(report):
    id = report["id"]
    api.review_research_finding(id, 0, "supports")
    report["findings"].reverse()
    report["reviews"] = ["supports", "contradicts"]
    with papers._store(writing=True) as db:
        db.execute("UPDATE research_reports SET report=?", (json.dumps(report),))
    assert "reviews" not in api.research_report(id)
    report["findings"][0]["evidence"][0]["quote"] = "A quote that was not in either study."
    with papers._store(writing=True) as db:
        db.execute("UPDATE research_reports SET report=?", (json.dumps(report),))
    with pytest.raises(Problem) as damaged:
        api.review_research_finding(id, 0, "supports")
    assert damaged.value.code == "changed"
    api.remove_research_report(id)
