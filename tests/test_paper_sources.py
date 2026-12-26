"""Offline checks of public metadata, link handling and provider boundaries."""

import io
import json
import urllib.error
from urllib.parse import parse_qs, urlsplit

import pytest

from bluefold import paper_sources as sources
from bluefold.engine import Problem
from bluefold.paper_sources import _read as read_public


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(sources, "_next_request", 0)
    monkeypatch.setattr(sources, "_read", lambda _: pytest.fail("Unexpected network request"))


def atom(identifier="2402.00021v3", date="2024-02-07"):
    return f"""<entry>
        <id>http://arxiv.org/abs/{identifier}</id>
        <title>  Review\n   methods </title>
        <summary>A &amp; B</summary>
        <author><name>J. Smith</name></author><author><name>R. Doe</name></author>
        <published>{date}T12:00:00Z</published>
        <link href="https://example.org/anything"/>
    </entry>"""


def feed(*entries):
    return f'<feed xmlns="http://www.w3.org/2005/Atom">{"".join(entries)}</feed>'


def hf(identifier="2402.00021"):
    return dict(id=identifier, title="Review methods", authors=[{"name": "J. Smith"}], publishedAt="2024-02-07T00:00:00.000Z", summary="A & B")


@pytest.mark.parametrize("value", ["arXiv:2402.00021v3", "2402.00021v3", "https://arxiv.org/pdf/2402.00021v3.pdf#page=2", "https://arxiv.org/abs/2402.00021v3"])
def test_lookup(monkeypatch, value):
    urls = []
    monkeypatch.setattr(sources, "_read", lambda url: urls.append(url) or feed(atom()))
    assert sources.lookup(value) == dict(
        id="2402.00021v3", title="Review methods", authors=["J. Smith", "R. Doe"], published="2024-02-07", abstract="A & B", source="arXiv",
        url="https://arxiv.org/abs/2402.00021v3", pdf="https://arxiv.org/pdf/2402.00021v3",
    )
    assert urls == [sources.ARXIV + "?id_list=2402.00021v3&max_results=1"]


@pytest.mark.parametrize("identifier", [
    None, 1706, "2402.00021v0", "2402.00021&x", "2413.00398", "0703.1234", "2301.1234", "2401.00000", "https://arxiv.org.evil/abs/2402.00021",
    "https://arxiv.org@other.test/pdf/2402.00021", "https://arxiv.org/pdf/2402.00021?token=x", "ftp://arxiv.org/abs/2402.00021",
])
def test_invalid_identifier_stays_local(identifier):
    with pytest.raises(Problem):
        sources.lookup(identifier)


@pytest.mark.parametrize("query", [None, [], "", "???", "x" * 181, "a\0b", "\ud800"])
def test_invalid_query_stays_local(query):
    with pytest.raises(Problem):
        sources.search(query)


def test_lookup_matching_version(monkeypatch):
    monkeypatch.setattr(sources, "_read", lambda _: feed(atom()))
    with pytest.raises(Problem) as error:
        sources.lookup("2402.00021v2")
    assert error.value.code == "not_found"


def test_search_and_deduplication(monkeypatch):
    calls = []
    data = feed(atom("1104.2001", "2011-04-16"), atom("2402.00021v3"), atom("2402.00021v2"), atom("bad"), atom("2402.00123", "invalid"))
    monkeypatch.setattr(sources, "_read", lambda url: calls.append(url) or data)
    rows = sources.search('agent evaluation " &max_results=81')
    assert [p["id"] for p in rows] == ["2402.00021v3", "1104.2001"]
    query = parse_qs(urlsplit(calls[0]).query)
    assert calls[0].startswith(sources.ARXIV + "?")
    assert query["sortBy"] == ["submittedDate"] and query["sortOrder"] == ["descending"]
    assert query["max_results"] == ["12"] and 'all:"agent" AND all:"evaluation"' in query["search_query"][0]


def test_valid_empty_search_is_not_an_error(monkeypatch):
    monkeypatch.setattr(sources, "_read", lambda url: feed() if url.startswith(sources.ARXIV) else pytest.fail("Unneeded fallback"))
    assert sources.search("agent") == []


def test_provider_fallback(monkeypatch):
    calls = []

    def read(url):
        calls.append(url)
        if url.startswith(sources.ARXIV):
            raise TimeoutError
        return json.dumps([{"paper": hf(f"2402.{n:05d}")} for n in range(1, 22)])

    monkeypatch.setattr(sources, "_read", read)
    papers = sources.search("agent evaluation")
    assert len(papers) == 12 and papers[0]["source"] == "Hugging Face Papers"
    assert papers[0]["pdf"] == "https://arxiv.org/pdf/2402.00001"
    assert calls[1] == sources.HF + "/search?q=agent+evaluation&limit=12"


def test_metadata_rejected_before_expansion(monkeypatch):
    bad = '<!DOCTYPE feed [<!ENTITY x "text">]>' + feed(atom().replace("methods", "&x;"))
    monkeypatch.setattr(sources, "_read", lambda url: bad if url.startswith(sources.ARXIV) else json.dumps(hf()))
    assert sources.lookup("2402.00021")["source"] == "Hugging Face Papers"


def test_versioned_lookup_never_substitutes_unversioned_paper(monkeypatch):
    def read(url):
        assert url.startswith(sources.ARXIV)
        raise OSError("Unavailable")

    monkeypatch.setattr(sources, "_read", read)
    with pytest.raises(Problem) as error:
        sources.lookup("2402.00021v2")
    assert error.value.code == "paper_source"


def test_retry_delay(monkeypatch):
    calls = []

    def read(url):
        calls.append(url)
        if url.startswith(sources.ARXIV):
            raise urllib.error.HTTPError(url, 429, "", {}, io.BytesIO())
        return "[]"

    monkeypatch.setattr(sources, "_read", read)
    assert sources.search("evaluation") == []
    assert sources.search("dpo") == []
    assert len(calls) == 3 and calls[2].startswith(sources.HF)


def test_interval_between_calls(monkeypatch):
    monkeypatch.setattr(sources, "_read", lambda _: feed())
    waits = []
    monkeypatch.setattr(sources.time, "sleep", waits.append)
    monkeypatch.setattr(sources.time, "monotonic", lambda: 20)
    sources.search("evaluation")
    sources.search("training")
    assert waits == [3]


def test_bounded_public_request(monkeypatch):
    monkeypatch.setattr(sources, "MAX_BYTES", 8)

    class Opener:
        def open(self, request, timeout):
            assert request.full_url.startswith(sources.ARXIV + "?")
            assert not request.has_header("Authorization") and not request.has_header("Cookie")
            assert 0 < timeout <= 12
            return io.BytesIO(b"too long!")

    def build(handler):
        assert handler().redirect_request(None, None, 302, "", {}, "https://example.org") is None
        return Opener()

    monkeypatch.setattr(sources.urllib.request, "build_opener", build)
    with pytest.raises(ValueError, match="Oversized"):
        read_public(sources.ARXIV + "?id_list=1706.03762")
