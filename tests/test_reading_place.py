"""Reading positions in an offline library, including upgrades and delayed scroll events."""

import contextlib
import sqlite3
from collections import OrderedDict

import pytest

from bluefold import api, blogs, paper_sources, papers
from bluefold.engine import Problem

from .test_paper_library import FIRST, record
from .test_posts import post


@pytest.fixture
def library(place, monkeypatch):
    monkeypatch.setattr(papers, "_recent", OrderedDict())
    monkeypatch.setattr(paper_sources, "lookup", record)
    monkeypatch.setattr(paper_sources, "daily", lambda: [])
    monkeypatch.setattr(blogs, "fetch", lambda: ([post(1)], []))
    api.save_papers([api.lookup_paper(FIRST)["ref"]])
    api.save_post(api.refresh_reading_list()["posts"][0]["id"])
    return api.paper_library()[0], api.saved_posts()[0]


def test_text_and_pdf_places_survive_switching_views_and_editing_notes(library):
    paper, post = library
    assert paper["readingPlace"] is post["readingPlace"] is None
    api.keep_place(FIRST, 17)
    api.keep_reading_place("paper", FIRST, 5678, "text")
    api.keep_reading_place("post", post["id"], 10000, "text")
    for mode in ("pdf", "overview"):
        api.keep_reading_place("paper", FIRST, 0, mode)
        assert api.paper_library() == [dict(paper, page=17, readingPlace=dict(position=5678, mode=mode))]
    assert api.saved_posts() == [dict(post, readingPlace=dict(position=10000, mode="text"))]

    # An open notes editor must remain valid when a scroll event is persisted.
    api.update_paper(FIRST, paper["revision"], "Keep this", False)
    api.update_post(post["id"], post["revision"], "Read this", True)
    api.keep_reading_place("paper", FIRST, 5678, "text")
    api.keep_place(FIRST, 8)
    api.keep_reading_place("post", post["id"], 0, "text")
    assert api.paper_library() == [dict(paper, page=8, revision=paper["revision"] + 1,
                                        notes="Keep this", readingPlace=dict(position=5678, mode="text"))]
    assert api.saved_posts() == [dict(post, read=True, revision=post["revision"] + 1,
                                      notes="Read this", readingPlace=dict(position=0, mode="text"))]
    assert all("readingPlace" not in row for row in api.research_sources("", "library"))


def test_deletion_clears_each_position_and_rejects_late_writes(library):
    paper, post = library
    for kind, row in (("paper", paper), ("post", post)):
        api.keep_reading_place(kind, row["id"], 6500, "text")
    api.remove_paper(FIRST, paper["revision"])
    assert api.saved_posts()[0]["readingPlace"]["position"] == 6500
    api.remove_post(post["id"], post["revision"])
    for kind, row in (("paper", paper), ("post", post)):
        with pytest.raises(Problem) as gone:
            api.keep_reading_place(kind, row["id"], 9000, "text")
        assert gone.value.code == "not_found"
    api.save_papers([paper["ref"]])
    api.save_post(post["id"])
    assert api.paper_library()[0]["readingPlace"] is api.saved_posts()[0]["readingPlace"] is None


def test_older_library_without_reading_places(library, place):
    paper, post = library
    api.keep_place(FIRST, 23)
    with contextlib.closing(sqlite3.connect(place / "home" / "research.sqlite3")) as db, db:
        db.execute("DROP TABLE reading_places")
    assert api.paper_library() == [dict(paper, page=23)]
    assert api.saved_posts() == [post]
    api.keep_reading_place("paper", FIRST, 0, "pdf")
    assert api.paper_library() == [dict(paper, page=23, readingPlace=dict(position=0, mode="pdf"))]


def test_rejects_invalid_places_and_wrong_item_kinds(library):
    paper, post = library
    for position in (None, True, False, "1", 0.5, -1, 10001):
        with pytest.raises(Problem):
            api.keep_reading_place("paper", FIRST, position, "text")
    for kind, id, mode in (("post", post["id"], "pdf"), ("post", post["id"], "overview"),
                           ("paper", FIRST, "wrong"), ("article", FIRST, "text"), ([], FIRST, "text"),
                           ("paper", FIRST, []), ("paper", post["id"], "text"), ("post", FIRST, "text"),
                           ("post", {}, "text"), ("paper", "\ud800", "text")):
        with pytest.raises(Problem):
            api.keep_reading_place(kind, id, 42, mode)
    assert api.paper_library() == [paper] and api.saved_posts() == [post]
