"""Fetch one paper from arXiv: its PDF, or the plain text of its HTML version. Never load embedded resources or return markup."""

import re
import time
import urllib.error
import urllib.request
from html.parser import HTMLParser
from http.client import HTTPException

from . import __version__
from .engine import Problem
from .paper_sources import normalize_id

_MAX_BYTES = 8 * 1024 * 1024
_MAX_PDF = 100 * 1024 * 1024
_MAX_TEXT = 500_000
_MAX_DEPTH = 128
_MAX_SECTIONS = 512
_MAX_PARAGRAPHS = 10_000
_TOO_BIG = "This paper is too large for the text reader. Open the original PDF."
_UNAVAILABLE = "No readable arXiv HTML was found for this paper. Open the original PDF."
_NO_PDF = "arXiv has no PDF at this address. Check the paper on arXiv."
_PDF_TOO_BIG = "This PDF is larger than 100 MB. Open it on arXiv."
_VOID = set("area base br col embed hr img input link meta param source track wbr".split())
_IGNORE = set(
    "head script style template noscript nav aside form footer dialog button iframe object audio video canvas svg annotation annotation-xml".split()
)
_HEADINGS = set("h1 h2 h3 h4 h5 h6".split())
_BLOCKS = set("p li dt dd pre figcaption caption tr blockquote".split())


class _Article(HTMLParser):
    """Collect text blocks only inside the article. Each tag inherits its parent's text mode."""

    def __init__(self):
        super().__init__()
        self.stack = []
        self.parts = []
        self.sections = []
        self.characters = 0
        self.paragraphs = 0
        self.complete = False

    @property
    def mode(self):
        return self.stack[-1][1] if self.stack else "outside"

    def _flush(self):
        text = " ".join("".join(self.parts).split())
        self.parts.clear()
        if not text:
            return
        self.characters += len(text)
        if self.characters > _MAX_TEXT:
            raise Problem(_TOO_BIG)
        if self.mode == "heading":
            if len(self.sections) >= _MAX_SECTIONS:
                raise Problem(_TOO_BIG)
            self.sections.append({"heading": text, "paragraphs": []})
        else:
            self.paragraphs += 1
            if self.paragraphs > _MAX_PARAGRAPHS:
                raise Problem(_TOO_BIG)
            if not self.sections:
                self.sections.append({"heading": "Article", "paragraphs": []})
            self.sections[-1]["paragraphs"].append(text)

    def handle_starttag(self, tag, attrs):
        if tag in _VOID:
            if tag == "br":
                self.handle_data(" ")
            return
        if len(self.stack) >= _MAX_DEPTH:
            raise Problem(_TOO_BIG)
        mode = self.mode
        attrs = dict(attrs)
        classes = (attrs.get("class") or "").split()
        if mode == "ignore" or tag in _IGNORE or "hidden" in attrs or attrs.get("aria-hidden") == "true" or "ltx_authors" in classes:
            mode = "ignore"
        elif mode == "outside":
            if tag == "article" and not self.complete:
                mode = "article"
        elif tag == "math" and attrs.get("alttext"):
            # A formula often appears three times (TeX, MathML and an annotation).
            self.parts.append(attrs["alttext"])
            if mode == "article":
                self._flush()
            mode = "ignore"
        elif tag in _HEADINGS or tag in _BLOCKS:
            self._flush()
            if tag == "h1" and "ltx_title_document" in classes:
                # Converter warnings and stray numbers can precede the title.
                self.sections.clear()
                mode = "ignore"
            else:
                mode = "heading" if tag in _HEADINGS else "text"
        elif tag in {"td", "th"} and self.parts:
            self.handle_data(" | ")
        self.stack.append((tag, mode))

    def handle_endtag(self, tag):
        for pos in range(len(self.stack) - 1, -1, -1):
            if self.stack[pos][0] == tag:
                if self.mode in {"heading", "text"} and (tag in _HEADINGS or tag in _BLOCKS or tag == "article"):
                    self._flush()
                if tag == "article" and self.stack[pos][1] == "article":
                    self.complete = True
                del self.stack[pos:]
                break

    def handle_data(self, data):
        if self.mode in {"heading", "text"} and (self.parts or data.strip()):
            self.parts.append(data)


def _parse(body: bytes | bytearray) -> list[dict]:
    parser = _Article()
    try:
        parser.feed(body.decode("utf-8"))
        parser.close()
    except (ValueError, AssertionError) as exc:
        raise Problem(_UNAVAILABLE, "not_found") from exc
    prose = any(s["paragraphs"] and s["heading"].casefold() != "abstract" for s in parser.sections)
    if not parser.complete or not prose:
        raise Problem(_UNAVAILABLE, "not_found")
    return parser.sections


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def _download(id, kind, mime, limit, seconds, missing, too_big):
    """One explicitly requested file of one paper, with no cookies or agent calls."""
    identifier = normalize_id(id)
    if not re.fullmatch(r"[0-9]{4}\.[0-9]{4,5}(v[1-9][0-9]{0,3})?", identifier):
        raise Problem("The reader needs a numeric arXiv ID.")
    request = urllib.request.Request(
        f"https://arxiv.org/{kind}/{identifier}",
        headers={"User-Agent": f"Bluefold/{__version__} (https://github.com/bluefold-ai/bluefold)", "Accept": mime},
    )
    deadline = time.monotonic() + seconds
    body = bytearray()
    try:
        with urllib.request.build_opener(_NoRedirect).open(request, timeout=12) as response:
            if response.headers.get_content_type() != mime:
                raise Problem(missing, "not_found")
            while chunk := response.read1(min(64 * 1024, limit + 1 - len(body))):
                if time.monotonic() > deadline:
                    raise TimeoutError
                if len(body) + len(chunk) > limit:
                    raise Problem(too_big)
                body.extend(chunk)
    except urllib.error.HTTPError as exc:
        exc.close()
        if exc.code in (404, 410) or 300 <= exc.code < 400:
            raise Problem(missing, "not_found") from None
        raise Problem(f"arXiv returned HTTP {exc.code}. Try again later or open the PDF.", "paper_unavailable") from None
    except (OSError, HTTPException) as exc:
        raise Problem("Could not download the paper from arXiv. Check your connection or try again later.", "paper_unavailable") from exc
    return body


def fetch_text(id: str) -> list[dict]:
    return _parse(_download(id, "html", "text/html", _MAX_BYTES, 25, _UNAVAILABLE, _TOO_BIG))


def fetch_pdf(id: str) -> bytes:
    body = _download(id, "pdf", "application/pdf", _MAX_PDF, 240, _NO_PDF, _PDF_TOO_BIG)
    if b"%PDF-" not in body[:1024] or b"%%EOF" not in body[-2048:]:
        raise Problem("The PDF from arXiv arrived incomplete. Try again.", "paper_unavailable")
    return bytes(body)
