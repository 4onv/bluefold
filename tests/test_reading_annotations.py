"""Private, local reader annotations are independent of the library and research evidence."""

from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

import pytest

from bluefold import agents, api, blogs, paper_reader, paper_sources, papers, reading
from bluefold.engine import Problem
from bluefold.engine.files import home

from .test_research_questions import passage
from .test_studies import FIRST, POST, SECOND, paper, unexpected

TURN = dict(question="Which tasks changed?", answer="The baseline improved.", by="Reviewer")


@pytest.fixture(autouse=True)
def offline(place, monkeypatch):
    monkeypatch.setattr(papers, "_recent", OrderedDict())
    monkeypatch.setattr(agents, "ask", unexpected)
    monkeypatch.setattr(paper_reader, "fetch_text", unexpected)
    monkeypatch.setattr(paper_reader, "fetch_pdf", unexpected)
    monkeypatch.setattr(paper_sources, "_read", unexpected)
    monkeypatch.setattr(blogs, "_get", unexpected)


def test_private_preview_annotation_survives_save_and_removal():
    assert api.reading_annotations("paper", FIRST, "abstract") == []
    assert not (home() / "research.sqlite3").exists()
    preview = papers._preview(paper(FIRST))
    excerpt = passage(preview, quote="Fewer  calls", offset=0, context="UNSELECTED")
    key = api.save_reading_annotation(excerpt, "PRIVATE", [TURN])
    assert not api.paper_library() and not api.research_questions()
    assert not api.reading_annotations("paper", SECOND, "abstract")
    assert not api.reading_annotations("paper", FIRST, "pdf")
    api.save_papers([preview["ref"]])
    papers._recent.clear()
    saved = api.paper_library()[0]
    assert saved["notes"] == ""
    assert api.research_sources("", "library")[0]["text"] == saved["abstract"]
    api.remove_paper(FIRST, saved["revision"])
    row, = api.reading_annotations("paper", FIRST, "abstract")
    assert row == dict(key, excerpt=dict(excerpt, context=""), note="PRIVATE", exchanges=[TURN])
    key = api.save_reading_annotation(row["excerpt"], "Edited", revision=row["revision"])
    assert api.reading_annotations("paper", FIRST, "abstract") == [dict(row, **key, note="Edited")]
    key = api.save_reading_annotation(row["excerpt"], exchanges=[], revision=key["revision"])
    assert not api.reading_annotations("paper", FIRST, "abstract")[0]["exchanges"]
    api.remove_reading_annotation(**key)
    assert not api.reading_annotations("paper", FIRST, "abstract")


def test_unsaved_blog_then_library(monkeypatch):
    monkeypatch.setattr(blogs, "fetch", lambda: ([POST], []))
    monkeypatch.setattr(paper_sources, "daily", lambda: [])
    item = api.refresh_reading_list()["posts"][0]
    post = item["id"]
    excerpt = passage(item, mode="post", quote="Repeated.", offset=0)
    with pytest.raises(Problem, match="changed"):
        api.save_reading_annotation(excerpt)
    papers.keep(reading._folder(post) / "page.html", b"<p>Repeated. Repeated.</p>")
    first = api.save_reading_annotation(excerpt)
    second = api.save_reading_annotation(dict(excerpt, offset=10))
    assert not api.saved_posts()
    api.save_post(post)
    reading._list().unlink()
    assert [r["id"] for r in api.reading_annotations("post", post, "post")] == [second["id"], first["id"]]
    assert not api.reading_annotations("post", post, "summary")
    api.save_reading_annotation(passage(item))
    assert len(api.reading_annotations("post", post, "summary")) == 1
    api.remove_reading_annotation(**first)
    assert len(api.reading_annotations("post", post, "post")) == 1


def test_paper_views_and_pdf_page_anchors(monkeypatch):
    api.save_papers([papers._preview(paper(FIRST))["ref"]])
    saved = api.paper_library()[0]
    text = passage(saved, mode="text", quote="A finding.", section="Results")
    pdf = passage(saved, mode="pdf", quote="A finding.", page=2)
    for excerpt in (text, pdf):
        with pytest.raises(Problem, match="changed"):
            api.save_reading_annotation(excerpt)
    monkeypatch.setattr(paper_reader, "fetch_text", lambda _: [dict(heading="Results", paragraphs=[text["quote"]])])
    api.download_paper(FIRST)
    papers.keep(papers.pdf(FIRST), b"PDF text")
    revision = api.paper_library()[0]["revision"]
    for excerpt in (text, pdf, dict(pdf, page=5)):
        api.save_reading_annotation(excerpt)
    assert api.reading_annotations("paper", FIRST, "text")[0]["excerpt"] == text
    assert [r["excerpt"]["page"] for r in api.reading_annotations("paper", FIRST, "pdf")] == [5, 2]
    assert not api.reading_annotations("paper", FIRST, "abstract")
    assert api.paper_library()[0]["revision"] == revision


def test_concurrent_edits_and_recreation():
    excerpt = passage(papers._preview(paper(FIRST)))
    key = api.save_reading_annotation(excerpt)
    with pytest.raises(Problem, match="changed"):
        api.save_reading_annotation(excerpt)

    def edit(note):
        try:
            return api.save_reading_annotation(excerpt, note, revision=key["revision"])
        except Problem as error:
            assert "changed" in str(error)
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        current, = filter(None, pool.map(edit, ("First", "Second")))
    with pytest.raises(Problem, match="changed"):
        api.remove_reading_annotation(**key)
    api.remove_reading_annotation(**current)
    api.save_reading_annotation(excerpt)
    with pytest.raises(Problem, match="changed"):
        api.remove_reading_annotation(**key)


def test_only_valid_sources_and_chosen_exchanges():
    good = passage(papers._preview(paper(FIRST)))
    for changes in [dict(title="Other"), dict(quote="Different"), dict(offset=-1), dict(sourceId="../file"),
                    dict(page=2), dict(mode="pdf"), dict(agent="Local")]:
        with pytest.raises(Problem):
            api.save_reading_annotation(dict(good, **changes))
    for args in [dict(note=" "), dict(note="x" * 4001), dict(revision=True), dict(exchanges=TURN),
                 dict(exchanges=[TURN] * 21), dict(exchanges=[dict(TURN, recipient="private")]),
                 dict(exchanges=[dict(TURN, answer="x" * 4001)])]:
        with pytest.raises(Problem):
            api.save_reading_annotation(good, **args)
    for args in [("other", FIRST, "abstract"), ("paper", FIRST, "post"), ("post", FIRST, "summary")]:
        with pytest.raises(Problem):
            api.reading_annotations(*args)
    assert not api.reading_annotations("paper", FIRST, "abstract")
