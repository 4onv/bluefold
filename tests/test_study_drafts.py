"""A draft restores a search plan and a shortlist without reusing approvals or private case data."""

import json
from collections import OrderedDict

import pytest

from bluefold import agents, api, blogs, paper_sources, papers
from bluefold.engine import Problem

from .test_studies import FIRST, PLAN, POST, REVISION, TOPIC, paper, unexpected


@pytest.fixture(autouse=True)
def offline(place, monkeypatch):
    monkeypatch.setattr(papers, "_recent", OrderedDict())
    monkeypatch.setattr(agents, "ask", unexpected)
    monkeypatch.setattr(paper_sources, "_read", unexpected)
    monkeypatch.setattr(blogs, "_read", unexpected)


def test_start_from_a_saved_source_without_notes_or_guide(monkeypatch):
    monkeypatch.setattr(blogs, "fetch", lambda: ([POST], []))
    monkeypatch.setattr(paper_sources, "daily", lambda: [])
    post = api.refresh_reading_list()["posts"][0]
    key = "post:" + post["id"]
    with pytest.raises(Problem, match="Save the post"):
        api.research_source(key)
    api.save_post(post["id"])
    api.update_post(post["id"], api.saved_posts()[0]["revision"], "PRIVATE thoughts", True)
    blog = api.research_source(key)
    ref = papers._preview(dict(paper(FIRST), guide={"why": "PRIVATE recommendations"}))["ref"]
    api.save_papers([ref])
    api.update_paper(FIRST, api.paper_library()[0]["revision"], "PRIVATE annotations", True)
    papers._recent.clear()
    article = api.research_source(ref)
    assert article["ref"] != ref
    assert "PRIVATE" not in json.dumps([article, blog])
    assert [blog, article] == api.research_sources("", "library")
    draft = api.save_research_draft(TOPIC, PLAN, "library", [article["ref"], blog["ref"]])
    assert api.research_draft(draft)["sources"] == [article, blog]
    api.remove_post(post["id"], api.saved_posts()[0]["revision"])
    restored = api.research_draft(draft)
    assert restored["missing"] == 1 and restored["sources"] == [article]
    assert not api.saved_posts()
    with pytest.raises(Problem, match="changed"):
        api.save_research_draft(TOPIC, PLAN, "library", [blog["ref"]])


def test_draft_after_restart_and_deletion(place):
    assert api.research_drafts() == [] and not (place / "home" / "research.sqlite3").exists()
    empty = api.save_research_draft(TOPIC, PLAN, "library", [])
    assert api.research_draft(empty)["sources"] == []
    first = api.research_source(papers._preview(paper(FIRST))["ref"])
    key = api.save_research_draft(TOPIC, PLAN, "public", [first["ref"]])
    assert key == api.save_research_draft(TOPIC, PLAN, "public", [first["ref"]])
    assert [row["id"] for row in api.research_drafts()] == [key, empty]
    papers._recent.clear()
    assert api.research_draft(key) == dict(topic=TOPIC, steps=PLAN, scope="public", sources=[first], missing=0)
    assert not api.paper_library() and not api.research_reports()
    assert api.save_papers([first["ref"]]) == [FIRST]
    api.remove_research_draft(key)
    assert [row["id"] for row in api.research_drafts()] == [empty]
    assert api.paper_library()[0]["id"] == FIRST
    with pytest.raises(Problem, match="no longer"):
        api.research_draft(key)
    with papers._store(writing=True) as db:
        db.execute("UPDATE research_drafts SET draft='{}'")
    with pytest.raises(Problem, match="could not be checked"):
        api.research_draft(empty)
    api.remove_research_draft(empty)


def test_invalid_inputs_and_duplicate_works():
    refs = [papers._preview(paper(id))["ref"] for id in [FIRST, REVISION]]
    for args in [
        ("", PLAN, "library", []), (TOPIC, PLAN, "open", []), (TOPIC, [], "public", []),
        (TOPIC, PLAN * 3, "public", []), (TOPIC, [dict(PLAN[0], note="private")], "public", []),
        (TOPIC, [dict(PLAN[0], query="a" * 181)], "public", []), (TOPIC, PLAN, "library", refs),
        (TOPIC, PLAN, "library", refs * 5), (TOPIC, PLAN, "library", [None]), (TOPIC, PLAN, "public", [paper(FIRST)]),
    ]:
        with pytest.raises(Problem):
            api.save_research_draft(*args)
    assert not api.research_drafts()
