"""End-to-end JSON calls using temporary libraries, synthetic metadata and a stand-in CLI."""

import contextlib
import json
import sqlite3
import sys
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from bluefold import agents, api, paper_reader, paper_sources, papers
from bluefold.engine import Problem

TOPIC = "How should I evaluate an agent on repeated tasks?"
FIRST = "2601.00001v1"
SECOND = "2601.00002v1"
ABSTRACT = "We study how tool selection varies across repeated tasks."
BODY = [{"heading": "Analysis", "paragraphs": ["PRIVATE_BODY", "α = 0.1"]}]
GUIDE = {
    "id": FIRST,
    "why": "The authors study repeated trials.",
    "experiment": "Compare two prompts over five repeats and count consistent tool choices.",
    "limitation": "Check whether runs use independent seeds.",
    "evidence": ABSTRACT,
}


def record(identifier):
    return dict(
        id=identifier,
        title=f"Tool selection {identifier}",
        authors=["A. Researcher"],
        published="2026-01-02",
        abstract=ABSTRACT,
        source="arXiv",
        url=f"https://arxiv.org/abs/{identifier}",
        pdf=f"https://arxiv.org/pdf/{identifier}",
    )


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(papers, "_recent", OrderedDict())
    monkeypatch.setattr(paper_sources, "lookup", record)
    monkeypatch.setattr(paper_sources, "search", lambda query: [record(FIRST), record(SECOND)])
    monkeypatch.setattr(paper_reader, "fetch_text", lambda id: pytest.fail("Unexpected article download"))
    monkeypatch.setattr(agents, "every", agents.own)


def imported():
    row = api.lookup_paper(FIRST)
    assert api.save_papers([row["ref"]]) == [FIRST]
    return api.paper_library()[0]


def test_add_figures_only_to_matching_legacy_text(place, monkeypatch):
    imported()
    monkeypatch.setattr(paper_reader, "fetch_text", lambda id: BODY)
    api.download_paper(FIRST)
    revision = api.paper_library()[0]["revision"]
    api.update_paper(FIRST, revision, "Keep this note", True)
    before = api.paper_library()
    monkeypatch.setattr(paper_reader, "fetch_text", lambda id: [dict(BODY[0], paragraphs=["Revised."])])
    assert api.download_paper(FIRST) == BODY
    with pytest.raises(Problem, match="text on arXiv has changed"):
        api.download_paper(FIRST, figures=True)
    assert api.read_paper(FIRST) == BODY
    upgraded = [dict(BODY[0], figures=[dict(paragraph=1, path=f"{FIRST}/a.png", alt="A")])]
    monkeypatch.setattr(paper_reader, "fetch_text", lambda id: [dict(upgraded[0], formulas=[])])
    assert api.download_paper(FIRST, figures=True) == upgraded
    monkeypatch.setattr(paper_reader, "fetch_text", lambda id: pytest.fail("Checked text is already here"))
    assert api.download_paper(FIRST, figures=True) == api.read_paper(FIRST) == upgraded
    assert api.paper_library() == before


def test_figure_cache_is_bounded_shared_and_removed_with_paper(place, monkeypatch):
    imported()
    figures = [dict(paragraph=1, path=f"{FIRST}/{name}.png", alt=name) for name in ("a", "b", "a")]
    monkeypatch.setattr(paper_reader, "fetch_text", lambda id: [dict(BODY[0], figures=figures)])
    api.download_paper(FIRST)
    revision = api.paper_library()[0]["revision"]
    calls = []

    def fetch(id, path):
        calls.append(path)
        return f"img{len(calls)}".encode()

    monkeypatch.setattr(paper_reader, "fetch_figure", fetch)
    monkeypatch.setattr(papers, "_FIGURE_BUDGET", 4)
    with pytest.raises(Problem):
        papers.figure(FIRST, 0, 0)
    assert calls == []
    assert papers.figure(FIRST, 0, 0, download=True) == (b"img1", "image/png")
    assert papers.figure(FIRST, 0, 2, download=True) == papers.figure(FIRST, 0, 0)
    assert calls == [f"{FIRST}/a.png"]
    assert papers.figure(FIRST, 0, 0, download=True, retry=True)[0] == b"img2"
    assert papers.figure(FIRST, 0, 1, download=True)[0] == b"img3"
    with pytest.raises(Problem):
        papers.figure(FIRST, 0, 1)
    assert papers.figure(FIRST, 0, 2)[0] == b"img2"
    api.remove_paper(FIRST, revision)
    with papers._store() as db:
        assert not db.execute("SELECT 1 FROM paper_figures").fetchall()


def test_removal_while_a_figure_is_downloading_cannot_restore_it(place, monkeypatch):
    imported()
    monkeypatch.setattr(paper_reader, "fetch_text", lambda id: [dict(BODY[0], figures=[dict(paragraph=0, path=f"{id}/a.png", alt="A")])])
    api.download_paper(FIRST)

    def download(id, path):
        api.remove_paper(id, api.paper_library()[0]["revision"])
        return b"late"

    monkeypatch.setattr(paper_reader, "fetch_figure", download)
    with pytest.raises(Problem):
        papers.figure(FIRST, 0, 0, download=True)
    assert api.paper_library() == []
    with papers._store() as db:
        assert not db.execute("SELECT 1 FROM paper_figures").fetchall()


def test_search_save_reopen_and_remove(place, monkeypatch):
    found = api.search_papers("tool selection")
    refs = [p["ref"] for p in found]
    assert api.lookup_paper(FIRST) == found[0]
    assert api.paper_library() == [] and not (place / "home" / "research.sqlite3").exists()
    assert api.save_papers(refs) == [FIRST, SECOND]
    # Reopening the app loses search previews. Saved entries remain usable offline.
    monkeypatch.setattr(papers, "_recent", OrderedDict())
    first, second = api.paper_library()
    assert [first["id"], second["id"]] == [FIRST, SECOND]
    assert not first["read"] and first["notes"] == "" and not first["hasText"]
    revision = api.update_paper(FIRST, first["revision"], "Compare κ across runs", True)
    api.save_papers(refs)
    changed, unchanged = api.paper_library()
    assert changed == dict(first, revision=revision, read=True, notes="Compare κ across runs")
    assert unchanged == second
    with pytest.raises(Problem) as stale:
        api.remove_paper(FIRST, first["revision"])
    assert stale.value.code == "changed"
    api.remove_paper(FIRST, revision)
    assert api.paper_library() == [second]
    with pytest.raises(Problem) as missing:
        api.read_paper(FIRST)
    assert missing.value.code == "not_found"


@pytest.mark.skipif(sys.platform == "win32", reason="Agent subprocesses require WSL 2 on Windows")
def test_own_agent_never_receives_notes_body_or_previous_guide(planner, monkeypatch):
    planner.plan({"query": "agent evaluation"}, {"recommendations": [dict(GUIDE, why="PRIVATE_PRIOR_GUIDE")]}, {"recommendations": [GUIDE]})
    query = api.paper_query(TOPIC, "planner")
    assert query == "agent evaluation"
    refs = [row["ref"] for row in api.search_papers(query)]
    (pick,) = api.recommend_papers(TOPIC, refs, "planner")
    assert pick["guide"]["agent"] == "planner" and pick["ref"] not in refs
    assert api.paper_library() == []
    api.save_papers([pick["ref"]])
    (saved,) = api.paper_library()
    api.update_paper(FIRST, saved["revision"], "PRIVATE_NOTE", True)
    monkeypatch.setattr(paper_reader, "fetch_text", lambda id: BODY)
    assert api.download_paper(FIRST) == BODY
    monkeypatch.setattr(paper_reader, "fetch_text", lambda id: pytest.fail("Expected an offline reading copy"))
    monkeypatch.setattr(papers, "_recent", OrderedDict())
    (fresh,) = api.recommend_papers(TOPIC, [saved["ref"]], "planner")
    api.save_papers([fresh["ref"]])
    (updated,) = api.paper_library()
    assert updated["guide"]["why"] == GUIDE["why"]
    assert updated["read"] and updated["notes"] == "PRIVATE_NOTE" and updated["hasText"]
    assert updated["savedAt"] == saved["savedAt"] and updated["revision"] > saved["revision"]
    assert api.download_paper(FIRST) == api.read_paper(FIRST) == BODY
    plan, rank, retry = planner.prompts()
    assert TOPIC in plan and ABSTRACT not in plan and SECOND in rank
    assert ABSTRACT in retry and SECOND not in retry
    assert "PRIVATE_" not in plan + rank + retry and "PRIVATE_BODY" not in json.dumps(updated)


def test_invalid_expired_and_cross_library_references(place, monkeypatch):
    first = api.lookup_paper(FIRST)
    ref = first["ref"]
    for refs in (None, [], [ref] * 13, [ref, ref], [first], ["../"], ["bad"]):
        with pytest.raises(Problem):
            api.save_papers(refs)
    assert api.paper_library() == []
    with monkeypatch.context() as other:
        other.setenv("BLUEFOLD_HOME", str(place / "elsewhere"))
        with pytest.raises(Problem, match="expired"):
            api.save_papers([ref])
    # Fill the finite preview cache without saving any of the rows.
    for n in range(10, 266):
        api.lookup_paper(f"2601.{n:05d}v1")
    second = api.lookup_paper(SECOND)
    with pytest.raises(Problem, match="expired"):
        api.save_papers([second["ref"], ref])
    with pytest.raises(Problem, match="expired"):
        api.recommend_papers(TOPIC, [ref], "planner")
    assert api.paper_library() == []


def test_changed_abstract_rolls_back_entire_import(monkeypatch):
    old = imported()
    changed = dict(record(FIRST), abstract=ABSTRACT + " New version.")
    monkeypatch.setattr(paper_sources, "lookup", lambda id: changed)
    monkeypatch.setattr(papers.paper_agent, "recommend", lambda *args: [GUIDE])
    (pick,) = api.recommend_papers(TOPIC, [api.lookup_paper(FIRST)["ref"]], "planner")
    second = api.search_papers("tool selection")[1]
    with pytest.raises(Problem) as conflict:
        api.save_papers([pick["ref"], second["ref"]])
    assert conflict.value.code == "changed" and api.paper_library() == [old]


def test_two_editors_cannot_silently_overwrite_each_other():
    row = imported()
    start = Barrier(2)

    def edit(notes):
        start.wait(timeout=5)
        try:
            api.update_paper(FIRST, row["revision"], notes, False)
        except Problem as error:
            assert error.code == "changed"
            return None
        return notes

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(edit, ("First window", "Second window")))
    assert results.count(None) == 1
    assert api.paper_library()[0]["notes"] in results


def test_remove_and_reimport_invalidates_old_window_and_in_flight_download(monkeypatch):
    old = imported()

    def download(id):
        # While the server waits for article text, another window replaces the saved record.
        api.remove_paper(id, old["revision"])
        api.save_papers([old["ref"]])
        return BODY

    monkeypatch.setattr(paper_reader, "fetch_text", download)
    with pytest.raises(Problem) as stale_body:
        api.download_paper(FIRST)
    assert stale_body.value.code == "changed"
    with pytest.raises(Problem) as stale_remove:
        api.remove_paper(FIRST, old["revision"])
    assert stale_remove.value.code == "changed"
    (current,) = api.paper_library()
    assert current["revision"] != old["revision"] and not current["hasText"]
    with pytest.raises(Problem) as offline:
        api.read_paper(FIRST)
    assert offline.value.code == "not_ready"


PDF = b"%PDF-1.7\n1 0 obj<<>>endobj\n%%EOF\n"


def test_read_the_pdf_offline(place, monkeypatch):
    with pytest.raises(Problem) as unknown:
        api.download_pdf(FIRST)
    assert unknown.value.code == "not_found"
    old = imported()
    assert not old["hasPdf"] and old["page"] == 1
    asked = []

    def fetch(id):
        asked.append(id)
        assert api.update_paper(FIRST, old["revision"], "Written during the download", False) == old["revision"] + 1
        return PDF

    monkeypatch.setattr(paper_reader, "fetch_pdf", fetch)
    assert api.download_pdf(FIRST) is None and api.download_pdf(FIRST) is None
    assert asked == [FIRST]
    file = place / "home" / "papers" / f"{FIRST}.pdf"
    assert file.read_bytes() == PDF and [f.name for f in file.parent.iterdir()] == [file.name]

    # A place is no edit, so the notes that are open stay valid.
    api.keep_place(FIRST, 7)
    (row,) = api.paper_library()
    assert row["hasPdf"] and row["page"] == 7 and row["notes"] == "Written during the download" and row["revision"] == old["revision"] + 1
    for page in (0, -1, 1.5, True, "3", None, 100_001):
        with pytest.raises(Problem):
            api.keep_place(FIRST, page)
    with pytest.raises(Problem) as unknown:
        api.keep_place(SECOND, 2)
    assert unknown.value.code == "not_found"

    api.remove_paper(FIRST, row["revision"])
    assert not file.exists()
    again = imported()
    assert not again["hasPdf"] and again["page"] == 1


def test_a_pdf_that_cannot_be_kept_leaves_nothing_behind(place, monkeypatch):
    imported()
    monkeypatch.setattr(paper_reader, "fetch_pdf", lambda id: PDF)

    def full(*_):
        raise OSError("No space left on device")

    monkeypatch.setattr("bluefold.papers.os.replace", full)
    with pytest.raises(Problem, match="No space left"):
        api.download_pdf(FIRST)
    assert not list((place / "home" / "papers").iterdir())
    assert not api.paper_library()[0]["hasPdf"]


def test_a_paper_removed_during_its_download_leaves_no_file(place, monkeypatch):
    old = imported()

    def fetch(id):
        api.remove_paper(FIRST, old["revision"])
        return PDF

    monkeypatch.setattr(paper_reader, "fetch_pdf", fetch)
    with pytest.raises(Problem) as gone:
        api.download_pdf(FIRST)
    assert gone.value.code == "not_found" and not list((place / "home").glob("papers/*"))


def test_a_library_of_an_earlier_version(place, monkeypatch):
    row = imported()
    with contextlib.closing(sqlite3.connect(place / "home" / "research.sqlite3")) as db, db:
        db.execute("DROP TABLE places")
    assert api.paper_library() == [row]
    api.keep_place(FIRST, 3)
    assert api.paper_library()[0]["page"] == 3
