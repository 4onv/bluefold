"""A question keeps the reader's evidence separate from public agent inputs and project results."""

import json
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

import pytest

from bluefold import (
    agents,
    api,
    blogs,
    paper_reader,
    paper_sources,
    papers,
    platforms,
    reading,
)
from bluefold.engine import Problem
from bluefold.engine.files import home

from .test_iterations import pair, plan, save
from .test_studies import FIRST, POST, REVISION, SECOND, TOPIC, paper, reply, unexpected


@pytest.fixture(autouse=True)
def offline(place, monkeypatch):
    monkeypatch.setattr(platforms, "WINDOWS", False)
    monkeypatch.setattr(papers, "_recent", OrderedDict())
    monkeypatch.setattr(agents, "ask", unexpected)
    monkeypatch.setattr(paper_reader, "fetch_text", unexpected)
    monkeypatch.setattr(paper_reader, "fetch_pdf", unexpected)
    monkeypatch.setattr(paper_sources, "_read", unexpected)
    monkeypatch.setattr(blogs, "_get", unexpected)


def passage(item, **changes):
    article = "abstract" in item
    values = dict(kind="paper" if article else "post", sourceId=item["id"], title=item["title"], url=item["url"],
                  mode="abstract" if article else "summary", quote=item["abstract" if article else "summary"],
                  context="", section="", page=None)
    return dict(values, **changes)


def test_existing_library_and_unsaved_previews(monkeypatch):
    assert api.research_questions() == []
    assert not (home() / "research.sqlite3").exists()
    # Simulate a populated pre-questions library.
    api.save_papers([papers._preview(paper(SECOND))["ref"]])
    old = api.paper_library()
    assert api.research_questions() == []
    monkeypatch.setattr(paper_sources, "lookup", paper)
    excerpt = passage(api.lookup_paper(FIRST), quote="Fewer  calls", offset=0)
    first = api.save_research_question("  " + TOPIC, excerpt=excerpt)
    assert first["topic"] == TOPIC and first["excerptCount"] == 1
    entry = first["excerpts"][0]
    assert entry == dict(excerpt, id=entry["id"], createdAt=entry["createdAt"])
    assert api.add_research_excerpt(first["id"], excerpt) == first
    papers._recent.clear()
    assert api.research_question(first["id"]) == first
    assert api.paper_library() == old
    other = api.save_research_question("A different topic")
    assert [r["id"] for r in api.research_questions()] == [other["id"], first["id"]]
    updated = api.save_research_question("New topic", first["id"])
    assert updated["id"] == first["id"] and updated["excerpts"] == first["excerpts"]
    assert api.research_questions()[0] == {k: v for k, v in updated.items() if k != "excerpts"}
    with pytest.raises(Problem):
        api.remove_research_excerpt(other["id"], entry["id"])
    assert api.remove_research_excerpt(first["id"], entry["id"])["excerpts"] == []
    api.remove_research_question(first["id"])
    with pytest.raises(Problem, match="no longer"):
        api.research_question(first["id"])
    assert api.research_question(other["id"]) == other


def test_feed_and_blog_snapshots_outlive_library_and_cache(monkeypatch):
    monkeypatch.setattr(blogs, "fetch", lambda: ([POST], []))
    monkeypatch.setattr(paper_sources, "daily", lambda: [(dict(paper(FIRST), url=""), 2)])
    feed = api.refresh_reading_list()
    post = feed["posts"][0]
    papers._recent.clear()
    key = api.save_research_question(TOPIC, excerpt=passage(feed["papers"][0], url=paper(FIRST)["url"]))["id"]
    assert api.add_research_excerpt(key, passage(post))["excerptCount"] == 2
    article = passage(post, mode="post", quote="A result.", section="Metrics", context="A result. More details.")
    with pytest.raises(Problem, match="changed"):
        api.add_research_excerpt(key, article)
    with pytest.raises(Problem, match="offline"):
        api.read_post(post["id"], cached=True)
    with pytest.raises(Problem):
        api.read_post(post["id"], cached="no")
    papers.keep(reading._folder(post["id"]) / "page.html", b"<p>A result. More details.</p>")
    assert api.read_post(post["id"], cached=True)["html"] == "<p>A result. More details.</p>"
    assert api.add_research_excerpt(key, article)["excerptCount"] == 3
    assert not api.saved_posts()
    api.save_post(post["id"])
    reading._list().unlink()
    saved = api.saved_posts()[0]
    newest = api.add_research_excerpt(key, passage(saved, quote="Repeated calls"))
    api.remove_post(post["id"], saved["revision"])
    assert api.research_question(key) == newest
    assert [e["mode"] for e in newest["excerpts"]] == ["summary", "post", "summary", "abstract"]


def test_private_text_and_pdf_excerpts_stay_local(monkeypatch):
    api.save_papers([papers._preview(paper(FIRST))["ref"]])
    saved = api.paper_library()[0]
    api.update_paper(FIRST, saved["revision"], "PRIVATE notes", False)
    text = passage(saved, mode="text", quote="A PRIVATE observation.", context="PRIVATE context", section="Conclusion")
    pdf = passage(saved, mode="pdf", quote="PDF text", page=4)
    key = api.save_research_question("PRIVATE idea")["id"]
    for excerpt in (text, pdf):
        with pytest.raises(Problem, match="changed"):
            api.add_research_excerpt(key, excerpt)
    monkeypatch.setattr(paper_reader, "fetch_text", lambda _: [dict(heading="Conclusion", paragraphs=[text["quote"]])])
    api.download_paper(FIRST)
    papers.keep(papers.pdf(FIRST), b"PDF text")
    api.add_research_excerpt(key, text)
    question = api.add_research_excerpt(key, pdf)
    assert "PRIVATE notes" not in json.dumps(question)
    assert api.research_sources("", "library")[0]["text"] == saved["abstract"]
    report = make_report(monkeypatch)
    assert "PRIVATE" not in json.dumps(report)
    api.remove_paper(FIRST, api.paper_library()[0]["revision"])
    assert api.research_question(key) == question


def make_report(monkeypatch):
    monkeypatch.setattr(paper_sources, "search", lambda _: [paper(FIRST), paper(SECOND)])
    sources = api.research_sources("evaluation", "public")

    def ask(agent, prompt, schema, **kwargs):
        assert "PRIVATE" not in prompt
        return {"answer": reply(sources)}

    with monkeypatch.context() as patch:
        patch.setattr(agents, "ask", ask)
        return api.research_brief(TOPIC, [s["ref"] for s in sources], "codex")


def test_link_checked_snapshots_and_delete_independently(monkeypatch):
    report = make_report(monkeypatch)
    rid = report["id"]
    key, other = [api.save_research_question(topic)["id"] for topic in ("First", "Second")]
    linked = api.link_research_report(key, rid)
    assert linked["reportIds"] == [rid] and "sources" not in linked
    assert api.link_research_report(key, rid) == linked
    assert api.link_research_report(other, rid)["reportIds"] == [rid]
    assert api.link_research_report(key, rid, linked=False)["reportIds"] == []
    api.link_research_report(key, rid)
    api.remove_research_question(key)
    assert api.research_report(rid) == report
    assert api.research_question(other)["reportIds"] == [rid]
    api.remove_research_report(rid)
    assert api.research_question(other)["reportIds"] == []
    for args in [(rid,), ("bad",), (False,), (rid, "false")]:
        with pytest.raises(Problem):
            api.link_research_report(other, *args)
    corrupted = make_report(monkeypatch)
    with papers._store(writing=True) as db:
        db.execute("UPDATE research_reports SET report='{}'")
    with pytest.raises(Problem, match="no longer matches"):
        api.link_research_report(other, corrupted["id"])


def test_invalid_passages_roll_back_question_creation():
    good = passage(papers._preview(paper(FIRST)))
    for changes in [
        dict(quote=""), dict(quote="x" * 4001), dict(context="n" * 1001), dict(section="x" * 301),
        dict(quote="Unrelated sentence"), dict(title="Another article"), dict(url="data:text/plain,no"),
        dict(mode="post"), dict(sourceId=REVISION, url=paper(REVISION)["url"]), dict(sourceId="../secret"),
        dict(mode="pdf", page=True), dict(mode="pdf", page=-1), dict(page=2), dict(project="secret"),
        dict(offset=False), dict(offset=-1), dict(kind="other"), dict(context="\udfff"),
    ]:
        with pytest.raises(Problem):
            api.save_research_question(TOPIC, excerpt=dict(good, **changes))
    for topic in [None, False, " ", "a" * 501, "invalid\0"]:
        with pytest.raises(Problem):
            api.save_research_question(topic)
    assert api.research_questions() == []
    key = api.save_research_question(TOPIC)["id"]
    with pytest.raises(Problem):
        api.save_research_question("Replace", key, good)
    assert api.research_question(key)["topic"] == TOPIC


def test_corrupt_snapshot_and_inaccessible_preview(monkeypatch, tmp_path):
    excerpt = passage(papers._preview(paper(FIRST)))
    key = api.save_research_question(TOPIC, excerpt=excerpt)["id"]
    with papers._store(writing=True) as db:
        db.execute("UPDATE research_excerpts SET excerpt=?", (json.dumps(dict(excerpt, quote="Changed")),))
    with pytest.raises(Problem, match="could not be checked"):
        api.research_question(key)
    api.remove_research_question(key)
    monkeypatch.setenv("BLUEFOLD_HOME", str(tmp_path / "other"))
    with pytest.raises(Problem, match="changed"):
        api.save_research_question(TOPIC, excerpt=excerpt)


def test_question_does_not_collect_case_data_across_projects(place, monkeypatch):
    key = api.save_research_question(TOPIC)["id"]
    rid = make_report(monkeypatch)["id"]
    snapshot = api.link_research_report(key, rid)
    source, candidate = pair(place)
    active = plan(place, source, report_id=rid)
    assert api.research_experiments(place, rid)["plans"][0]["id"] == source["id"]
    decision = save(place, active, candidate, note="PRIVATE outcome")
    assert api.research_experiments(place, rid)["decisions"][0]["note"] == "PRIVATE outcome"
    assert api.research_experiments(place / "another", rid) == dict(plans=[], decisions=[])
    assert api.research_question(key) == snapshot and "PRIVATE" not in json.dumps(api.research_questions())
    api.remove_research_question(key)
    assert api.iterations(place) == [decision]


def test_concurrent_clips_do_not_overwrite_one_another():
    key = api.save_research_question(TOPIC)["id"]
    row = papers._preview(paper(FIRST))
    first, second = [passage(row, quote=quote) for quote in ("Fewer calls", "mean latency")]
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(lambda entry: api.add_research_excerpt(key, entry), [first, second, first]))
    result = api.research_question(key)
    assert result["excerptCount"] == 2 and {r["quote"] for r in result["excerpts"]} == {"Fewer calls", "mean latency"}
