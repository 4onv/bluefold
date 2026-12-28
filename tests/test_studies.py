"""Exercise the research API against a temporary library, public fixtures and an offline assistant."""

import json
from collections import OrderedDict

import pytest

from bluefold import (
    agents,
    api,
    blogs,
    paper_reader,
    paper_sources,
    papers,
    platforms,
    research_agent,
)
from bluefold.engine import Problem

TOPIC = "Can an agent reduce the number of tool calls while preserving task correctness?"
PLAN = [dict(question="How are retries measured?", query="tool retries"),
        dict(question="What are the risks?", query="agent reliability")]
FIRST, REVISION, SECOND = "2601.00001v1", "2601.00001v2", "2602.00002"
POST = dict(title="Agent retries in practice", summary="Repeated calls sometimes recovered a correct answer.",
            published="2026-03-15", url="https://lab.example/agents", source="Lab", topics=["agents"])


def paper(identifier):
    abstract = "More retries increased latency." if identifier == SECOND else "Fewer calls reduced mean latency."
    return dict(id=identifier, title="Agent evaluation", authors=["An author"], abstract=abstract,
                source="arXiv", published="2026-01-01", url=f"https://arxiv.org/abs/{identifier}",
                pdf=f"https://arxiv.org/pdf/{identifier}")


def reply(sources):
    passages = [dict(id=s["id"], quote=s["text"]) for s in sources]
    return dict(findings=[dict(claim="Retry counts may affect both latency and correctness.", evidence=passages)],
                limitations=["The sources use different tasks."], followUp="retry policy evaluation",
                experiment=dict(kind="tools", metric="latency", note="Compare a single retry to the current policy.",
                                target="Reduce P95 time with no new failures.", sourceId=sources[0]["id"]))


def unexpected(*args, **kwargs):
    pytest.fail("Unexpected provider or network request")


@pytest.fixture(autouse=True)
def offline(place, monkeypatch):
    monkeypatch.setattr(platforms, "WINDOWS", False)
    monkeypatch.setattr(papers, "_recent", OrderedDict())
    monkeypatch.setattr(agents, "ask", unexpected)
    monkeypatch.setattr(paper_reader, "fetch_text", unexpected)
    monkeypatch.setattr(blogs, "_read", unexpected)
    monkeypatch.setattr(paper_sources, "_read", unexpected)


@pytest.fixture
def public(monkeypatch):
    queries = []

    def search(query):
        queries.append(query)
        return [paper(REVISION), paper(FIRST), paper(SECOND)]

    monkeypatch.setattr(paper_sources, "search", search)
    monkeypatch.setattr(paper_sources, "lookup", paper)
    return queries


@pytest.fixture
def library(public, monkeypatch):
    monkeypatch.setattr(blogs, "fetch", lambda: ([POST, dict(POST, url=POST["url"] + "-empty", summary="")], []))
    monkeypatch.setattr(paper_sources, "daily", lambda: [])
    for post in api.refresh_reading_list()["posts"]:
        api.save_post(post["id"])
    api.save_papers([api.lookup_paper(FIRST)["ref"]])
    book = api.paper_library()[0]
    api.update_paper(book["id"], book["revision"], "PRIVATE annotations", True)
    for post in api.saved_posts():
        api.update_post(post["id"], post["revision"], "PRIVATE post notes", False)
    monkeypatch.setattr(paper_sources, "lookup", unexpected)
    monkeypatch.setattr(paper_sources, "search", unexpected)


def test_plan_review_and_search_are_separate(public, monkeypatch):
    def ask(agent, prompt, schema, **options):
        assert (agent, options["model"], options["effort"]) == ("codex", "model", "low")
        assert schema == research_agent.PLAN_SCHEMA
        assert json.loads(prompt.split("\n\n")[-1]) == {"topic": TOPIC}
        return {"answer": {"steps": PLAN}}

    monkeypatch.setattr(agents, "ask", ask)
    assert api.research_plan(TOPIC, "codex", "model", "low") == PLAN
    monkeypatch.setattr(agents, "ask", unexpected)
    assert public == [] and api.research_reports() == []
    rows = api.research_sources("  approved words  ", "public")
    assert [s["id"] for s in rows] == [REVISION, SECOND]
    assert public == ["approved words"]
    assert api.research_sources(FIRST, "public")[0]["id"] == FIRST
    assert public == ["approved words"]
    assert api.paper_library() == [] and api.research_sources("", "library") == []


@pytest.mark.parametrize("query,scope", [
    (" ", "public"), ("word", "any"), ("bad\nterm", "public"), ("a" * 181, "public"), (None, "library"),
])
def test_invalid_search_does_not_contact_an_index(query, scope):
    with pytest.raises(Problem):
        api.research_sources(query, scope)


def test_mixed_library_and_private_search_history(library, monkeypatch):
    assert api.research_sources("PRIVATE", "library") == []
    assert api.research_sources("agent latency", "library")[0]["id"] == FIRST
    post, study = api.research_sources("AGENT", "library")
    assert post["kind"] == "post" and post["id"].startswith("post:")
    assert post["text"] == POST["summary"] and post["url"] == POST["url"]
    assert study["kind"] == "paper" and study["text"] == paper(FIRST)["abstract"]
    assert "PRIVATE" not in json.dumps([post, study])
    selected = [study, post]
    history = [dict(query="LOCAL SEARCH", scope="library", count=2), dict(query="timeout", scope="public", count=None)]

    def ask(agent, prompt, schema, **options):
        assert schema == research_agent.REPORT_SCHEMA
        assert (agent, options["model"], options["effort"]) == ("claude", "test-model", "medium")
        fields = ("id", "kind", "title", "text", "published")
        data = json.loads(prompt.split("\n\n")[-1])
        assert data == {"topic": TOPIC, "sources": [{k: s[k] for k in fields} for s in selected]}
        return {"answer": reply(selected)}

    monkeypatch.setattr(agents, "ask", ask)
    report = api.research_brief(TOPIC, [s["ref"] for s in selected], "claude", "test-model", "medium", trail=history)
    assert report["sources"] == selected and report["trail"] == history
    assert report["experiment"]["sourceId"] == FIRST and report["model"] == "test-model"
    assert "PRIVATE" not in json.dumps(report)
    monkeypatch.setattr(agents, "ask", unexpected)
    assert api.research_reports() == [{k: report[k] for k in ("id", "createdAt", "agent", "topic")}]
    for item in api.saved_posts():
        api.remove_post(item["id"], item["revision"])
    api.remove_paper(FIRST, api.paper_library()[0]["revision"])
    assert api.research_sources("", "library") == []
    papers._recent.clear()
    assert api.research_report(report["id"]) == report
    assert api.save_papers([study["ref"]]) == [FIRST]
    api.remove_research_report(report["id"])
    assert api.research_reports() == [] and api.paper_library()[0]["id"] == FIRST
    with pytest.raises(Problem) as exc:
        api.research_report(report["id"])
    assert exc.value.code == "not_found"


def test_stale_post_cannot_be_replaced_by_another_summary(library, monkeypatch):
    selected = api.research_sources("", "library")
    post = next(p for p in api.saved_posts() if p["summary"])
    api.remove_post(post["id"], post["revision"])
    monkeypatch.setattr(blogs, "fetch", lambda: ([dict(POST, summary="A different statement about retries.")], []))
    api.refresh_reading_list()
    api.save_post(post["id"])
    with pytest.raises(Problem) as exc:
        api.research_brief(TOPIC, [s["ref"] for s in selected], "codex")
    assert exc.value.code == "changed" and api.research_reports() == []


def test_only_exact_selected_records_are_resolved(public, monkeypatch, place):
    selected = api.research_sources("agent", "public")
    first, second = [s["ref"] for s in selected]
    rev = api.research_sources(FIRST, "public")[0]["ref"]
    for refs in (None, [], [first], [first, first], [first, rev], [first, second] * 5, selected,
                 [first, "f" * 64], [first, second + "x"], [first, "post:" + "b" * 32]):
        with pytest.raises(Problem):
            api.research_brief(TOPIC, refs, "codex")
    with monkeypatch.context() as other:
        other.setenv("BLUEFOLD_HOME", str(place / "another-home"))
        with pytest.raises(Problem):
            api.research_brief(TOPIC, [first, second], "codex")
    assert api.research_reports() == []


def test_subsequent_searches_cannot_rewrite_a_reviewed_snapshot(public, monkeypatch):
    original = api.research_sources("agent", "public")
    changed = dict(paper(REVISION), abstract="New content for the same identifier.")
    monkeypatch.setattr(paper_sources, "search", lambda q: [changed])
    assert api.research_sources("agent", "public")[0]["ref"] != original[0]["ref"]
    monkeypatch.setattr(agents, "ask", lambda *a, **kw: {"answer": reply(original)})
    refs = [s["ref"] for s in original]
    one, two = [api.research_brief(TOPIC, refs, "codex") for _ in range(2)]
    assert one["sources"] == original
    assert [r["id"] for r in api.research_reports()] == [two["id"], one["id"]]
    api.remove_research_report(one["id"])
    assert api.research_report(two["id"]) == two


def test_failures_do_not_leave_reports(public, monkeypatch):
    sources = api.research_sources("agent", "public")
    refs = [s["ref"] for s in sources]
    forged = reply(sources)
    forged["findings"][0]["evidence"][1]["quote"] = sources[0]["text"]
    monkeypatch.setattr(agents, "ask", lambda *a, **kw: {"answer": forged})
    with pytest.raises(Problem, match="quote"):
        api.research_brief(TOPIC, refs, "codex")

    def unavailable(*args, **kwargs):
        raise Problem("The assistant was unavailable.", "not_ready")

    monkeypatch.setattr(agents, "ask", unavailable)
    with pytest.raises(Problem, match="unavailable"):
        api.research_brief(TOPIC, refs, "codex")
    assert api.research_reports() == []


def test_invalid_trail_is_rejected_before_contacting_agent(public):
    refs = [s["ref"] for s in api.research_sources("agent", "public")]
    valid = dict(scope="public", query="agent", count=2)
    for history in ([valid] * 25, "words", [dict(valid, scope="web")], [dict(valid, query=1)],
                    [dict(valid, count=49)], [dict(valid, count=True)], [dict(valid, raw=True)]):
        with pytest.raises(Problem):
            api.research_brief(TOPIC, refs, "codex", trail=history)


def test_large_library_keeps_the_visible_previews_available(monkeypatch):
    monkeypatch.setattr(papers, "library", lambda: [paper(f"2603.{n:05d}") for n in range(1, 301)])
    hits = api.research_sources("", "library")
    assert len(hits) == len(papers._recent) == 48
    assert api.save_papers([hits[0]["ref"]]) == [hits[0]["id"]]


@pytest.mark.parametrize("damage", ["source", "quote", "invalid_json"])
def test_damaged_report_cannot_restore_previews_but_can_be_deleted(public, monkeypatch, damage):
    sources = api.research_sources("agent", "public")
    monkeypatch.setattr(agents, "ask", lambda *a, **kw: {"answer": reply(sources)})
    report = api.research_brief(TOPIC, [source["ref"] for source in sources], "codex")
    papers._recent.clear()
    if damage == "source":
        report["sources"][-1]["url"] = "https://example.com/"
    if damage == "quote":
        report["findings"][0]["evidence"][0]["quote"] = "A false attribution."
    with papers._store(writing=True) as db:
        data = "{" if damage == "invalid_json" else json.dumps(report)
        db.execute("UPDATE research_reports SET report=?", (data,))
    with pytest.raises(Problem) as exc:
        api.research_report(report["id"])
    assert exc.value.code == "changed" and not papers._recent
    api.remove_research_report(report["id"])
    assert api.research_reports() == []


def test_followup_compares_locally_without_carrying_over_findings(public, monkeypatch):
    rows = api.research_sources("retry", "public")
    refs = [row["ref"] for row in rows]
    with pytest.raises(Problem, match="no longer exists"):
        api.research_brief(TOPIC, refs, "codex", previous_id="a" * 32)
    monkeypatch.setattr(agents, "ask", lambda *a, **kw: {"answer": reply(rows)})
    old = api.research_brief(TOPIC, refs, "codex")
    api.review_research_finding(old["id"], 0, "contradicts")

    def ask(agent, prompt, schema, **options):
        assert old["id"] not in prompt and old["findings"][0]["claim"] not in prompt
        assert "contradicts" not in prompt and TOPIC not in prompt
        return {"answer": reply(rows)}
    monkeypatch.setattr(agents, "ask", ask)
    new = api.research_brief("What happened to reliability?", refs, "codex", previous_id=old["id"])
    assert new["previousReportId"] == old["id"] and "reviews" not in new
    api.remove_research_report(old["id"])
    assert api.research_report(new["id"]) == new
