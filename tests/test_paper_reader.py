"""The paper reader uses only fixture HTML and an in-memory HTTP response."""

import io
import urllib.error
from email.message import Message
from types import SimpleNamespace

import pytest

from bluefold import paper_reader as reader
from bluefold.engine import Problem

PAPER = rb"""
<head><title>Not article text</title></head>
<nav><p>Report a problem</p></nav>
<article class="ltx_document">
  <p>001</p><h1 class="ltx_title_document">Already visible in the library</h1>
  <div class="ltx_authors"><p>Not a paragraph</p></div>
  <h6>Abstract</h6><p>We measured <em>accuracy</em> &amp; cost.</p>
  <h2><span>1 </span>Approach</h2>
  <h3>1.1 Model</h3>
  <script>doNotRun()</script><style>body {display:none}</style>
  <p>The <a href="https://other.invalid/">baseline</a> scores
    <math alttext="\alpha"><semantics><mi>a</mi><annotation>duplicate</annotation></semantics></math>.
    <span hidden>Secret</span><button>Share</button></p>
  <p>Details<br>follow.</p>
  <table><tr><td>A</td><td>B</td></tr></table>
  <figure><img src="https://other.invalid/no.png"><figcaption>Figure 1</figcaption></figure>
  <ul><li>First</li><li><p>Second</p></li></ul>
</article>
<footer><p>Not part of the article</p></footer>"""


def respond(monkeypatch, data=PAPER, mime="text/html"):
    calls = []

    def open_(request, timeout):
        calls.append((request, timeout))
        if isinstance(data, Exception):
            raise data
        stream = io.BytesIO(data)
        stream.headers = Message()
        stream.headers["Content-Type"] = mime
        return stream

    def opener(handler):
        assert issubclass(handler, reader.urllib.request.HTTPRedirectHandler)
        assert handler().redirect_request(None, None, 302, "Redirect", {}, "https://untrusted.invalid/") is None
        return SimpleNamespace(open=open_)

    monkeypatch.setattr(reader.urllib.request, "build_opener", opener)
    return calls


def test_articles_are_plain_text_and_never_load_resources(monkeypatch):
    calls = respond(monkeypatch)
    assert reader.fetch_text("https://arxiv.org/pdf/2402.03300v2.pdf") == [
        {"heading": "Abstract", "paragraphs": ["We measured accuracy & cost."]},
        {"heading": "1 Approach", "paragraphs": []},
        {"heading": "1.1 Model", "paragraphs": [r"The baseline scores \alpha.", "Details follow.", "A | B", "Figure 1", "First", "Second"]},
    ]
    ((request, timeout),) = calls
    assert request.full_url == "https://arxiv.org/html/2402.03300v2"
    assert request.get_method() == "GET"
    assert request.get_header("User-agent").startswith("Bluefold/")
    assert 0 < timeout <= 15


@pytest.mark.parametrize("bad", ["2402.03300?send=1", "https://untrusted.invalid/2402.03300", "2402.03300/../1", "cs/0000001", "2402.03300%00"])
def test_even_a_normalized_identifier_cannot_change_the_destination(monkeypatch, bad):
    calls = respond(monkeypatch)
    monkeypatch.setattr(reader, "normalize_id", lambda _: bad)
    with pytest.raises(Problem):
        reader.fetch_text(bad)
    assert not calls


@pytest.mark.parametrize(
    "page",
    [
        b"<p>Not found</p>",
        b"<article><p>Interrupted",
        b"<article><h6>Abstract</h6><p>No body</p></article>",
        b"<article><script>nothing</script></article>",
        b"<article><p>\xff</p></article>",
    ],
)
def test_missing_article_has_a_pdf_fallback(monkeypatch, page):
    respond(monkeypatch, page)
    with pytest.raises(Problem, match="PDF"):
        reader.fetch_text("2402.03300")


@pytest.mark.parametrize("limit", ["_MAX_DEPTH", "_MAX_SECTIONS", "_MAX_TEXT", "_MAX_BYTES", "_MAX_PARAGRAPHS"])
def test_bounded_download_and_extraction(monkeypatch, limit):
    respond(monkeypatch)
    monkeypatch.setattr(reader, limit, 1)
    with pytest.raises(Problem, match="too large"):
        reader.fetch_text("2402.03300")


def test_only_html_is_accepted(monkeypatch):
    respond(monkeypatch, mime="application/pdf")
    with pytest.raises(Problem, match="PDF"):
        reader.fetch_text("2402.03300")


@pytest.mark.parametrize("status", [302, 404, 410, 429, 503])
def test_no_redirects_or_hidden_retries(monkeypatch, status):
    calls = respond(monkeypatch, urllib.error.HTTPError("https://arxiv.org", status, "", {}, io.BytesIO()))
    with pytest.raises(Problem, match="PDF"):
        reader.fetch_text("2402.03300")
    assert len(calls) == 1


def test_total_read_timeout(monkeypatch):
    respond(monkeypatch)
    ticks = iter([0, 31])
    monkeypatch.setattr(reader, "time", SimpleNamespace(monotonic=lambda: next(ticks)))
    with pytest.raises(Problem, match="connection"):
        reader.fetch_text("2402.03300")


PDF = b"%PDF-1.7\n1 0 obj<<>>endobj\n%%EOF\n"


def test_the_pdf_is_kept_as_it_came(monkeypatch):
    calls = respond(monkeypatch, PDF, "application/pdf")
    assert reader.fetch_pdf("2402.03300v2") == PDF
    ((request, _),) = calls
    assert request.full_url == "https://arxiv.org/pdf/2402.03300v2" and not request.has_header("Cookie")


@pytest.mark.parametrize("data, mime, said", [(PDF[:-9], "application/pdf", "incomplete"), (b"<p>Wait", "application/pdf", "incomplete"), (PDF, "text/html", "no PDF")])
def test_only_a_whole_pdf_is_accepted(monkeypatch, data, mime, said):
    respond(monkeypatch, data, mime)
    with pytest.raises(Problem, match=said):
        reader.fetch_pdf("2402.03300")


def test_a_pdf_has_a_limit(monkeypatch):
    respond(monkeypatch, PDF, "application/pdf")
    monkeypatch.setattr(reader, "_MAX_PDF", 8)
    with pytest.raises(Problem, match="larger than"):
        reader.fetch_pdf("2402.03300")
