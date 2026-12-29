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
_MAX_FORMULAS = 2048
_MAX_FORMULA_LENGTH = 2048
_MAX_CITATIONS = 4096
_MAX_REFERENCES = 2048
_ARXIV_LINK = re.compile(r"https?://(?:www\.)?arxiv\.org/(?:abs|pdf|html)/([0-9]{4}\.[0-9]{4,5}(?:v[1-9][0-9]{0,3})?)(?:\.pdf)?", re.I)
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


def _normalize(parts, math_parts, citation_parts):
    """Collapse whitespace, retaining offsets supplied by math and citation elements."""
    if not math_parts and not citation_parts:
        return " ".join("".join(parts).split()), [], []
    chunks, formulas, citations = [], [], []
    offset, space = 0, False
    previous = None
    for index, part in enumerate(parts):
        text = " ".join(part.split())
        if not text:
            space = space or bool(part)
            continue
        if chunks and (space or part[0].isspace()):
            chunks.append(" ")
            offset += 1
        if index in math_parts and len(text) <= _MAX_FORMULA_LENGTH:
            formulas.append(dict(start=offset, text=text))
        # One anchor can contain several spans. Keep its exact visible label
        # without copying any URL or HTML into the saved reading text.
        target = citation_parts.get(index)
        if target is not None and target is not previous:
            citations.append(dict(start=offset, target=target))
        previous = target
        chunks.append(text)
        # JavaScript indexes strings by UTF-16 code unit, including two for astral characters.
        offset += len(text.encode("utf-16-le")) // 2
        if target is not None:
            citations[-1]["end"] = offset
        space = part[-1].isspace()
    return "".join(chunks), formulas, citations


class _Article(HTMLParser):
    """Collect text blocks only inside the article. Each tag inherits its parent's text mode."""

    def __init__(self, paper=None):
        super().__init__()
        self.paper = paper
        self.stack = []
        self.parts = []
        self.math_parts = set()
        self.formulas = 0
        self.citation_parts = {}
        self.anchors = 0
        self.citations = []
        self.references = {}
        self.sections = []
        self.characters = 0
        self.paragraphs = 0
        self.complete = False

    @property
    def mode(self):
        return self.stack[-1][1] if self.stack else "outside"

    def _flush(self):
        text, formulas, citations = _normalize(self.parts, self.math_parts, self.citation_parts)
        self.parts.clear()
        self.math_parts.clear()
        self.citation_parts.clear()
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
            section = self.sections[-1]
            paragraph = len(section["paragraphs"])
            reference = self.stack[-1][3] if self.stack else None
            if reference is not None:
                if reference.setdefault("section", len(self.sections) - 1) != len(self.sections) - 1:
                    reference["ambiguous"] = True
                reference.setdefault("reference", paragraph)
                reference["last"] = paragraph
            for marker in citations[:_MAX_CITATIONS - len(self.citations)]:
                self.citations.append((section, paragraph, marker))
            if formulas:
                section.setdefault("formulas", []).extend(dict(paragraph=paragraph, **formula) for formula in formulas)
                self.formulas += len(formulas)
            section["paragraphs"].append(text)

    def resolve_citations(self):
        """Only associate a label with a unique, visible entry in this article."""
        for section, paragraph, marker in self.citations:
            target = self.references.get(marker["target"]["key"])
            if not target or "reference" not in target or target.get("ambiguous"):
                continue
            section.setdefault("citations", []).append(dict(
                paragraph=paragraph, start=marker["start"], end=marker["end"], **target,
            ))

    def handle_starttag(self, tag, attrs):
        if tag in _VOID:
            if tag == "br":
                self.handle_data(" ")
            return
        if len(self.stack) >= _MAX_DEPTH:
            raise Problem(_TOO_BIG)
        mode = self.mode
        citation, reference = self.stack[-1][2:] if self.stack else (None, None)
        attrs = dict(attrs)
        classes = (attrs.get("class") or "").split()
        if mode == "ignore" or tag in _IGNORE or "hidden" in attrs or attrs.get("aria-hidden") == "true" or "ltx_authors" in classes:
            mode = "ignore"
        elif mode == "outside":
            if tag == "article" and not self.complete:
                mode = "article"
        elif tag == "math" and attrs.get("alttext"):
            # A formula often appears three times (TeX, MathML and an annotation).
            if mode != "heading" and self.formulas + len(self.math_parts) < _MAX_FORMULAS:
                self.math_parts.add(len(self.parts))
            self.parts.append(attrs["alttext"])
            if mode == "article":
                self._flush()
            mode = "ignore"
        elif tag in _HEADINGS or tag in _BLOCKS:
            self._flush()
            if tag == "h1" and "ltx_title_document" in classes:
                # Converter warnings and stray numbers can precede the title.
                self.sections.clear()
                self.references.clear()
                self.citations.clear()
                self.anchors = 0
                mode = "ignore"
            else:
                mode = "heading" if tag in _HEADINGS else "text"
        elif tag in {"td", "th"} and self.parts:
            self.handle_data(" | ")
        if mode in ("article", "text"):
            key = attrs.get("id") or ""
            if key and len(key) <= 200 and ("ltx_bibitem" in classes or attrs.get("role") == "doc-biblioentry" or
                                            tag == "li" and key.startswith("bib.")):
                if key in self.references:
                    self.references[key]["ambiguous"] = True
                elif len(self.references) < _MAX_REFERENCES:
                    reference = self.references[key] = {}
            if tag == "a":
                href = attrs.get("href") or ""
                path, _, fragment = href.partition("#")
                match = _ARXIV_LINK.fullmatch(path)
                if reference is not None and match:
                    if reference.setdefault("arxiv", match[1]) != match[1]:
                        # A combined entry can list several unrelated papers.
                        reference["arxiv"] = None
                elif fragment and len(fragment) <= 200 and self.anchors < _MAX_CITATIONS:
                    # A request for the latest paper can return versioned self-links.
                    if not path or (match and self.paper in (match[1], match[1].partition("v")[0])):
                        citation = {"key": fragment}
                        self.anchors += 1
        self.stack.append((tag, mode, citation, reference))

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
            if self.stack[-1][2] is not None:
                self.citation_parts[len(self.parts)] = self.stack[-1][2]
            self.parts.append(data)


def _parse(body: bytes | bytearray, paper=None) -> list[dict]:
    parser = _Article(paper)
    try:
        parser.feed(body.decode("utf-8"))
        parser.close()
    except (ValueError, AssertionError) as exc:
        raise Problem(_UNAVAILABLE, "not_found") from exc
    prose = any(s["paragraphs"] and s["heading"].casefold() != "abstract" for s in parser.sections)
    if not parser.complete or not prose:
        raise Problem(_UNAVAILABLE, "not_found")
    parser.resolve_citations()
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
    return _parse(_download(id, "html", "text/html", _MAX_BYTES, 25, _UNAVAILABLE, _TOO_BIG), normalize_id(id))


def fetch_pdf(id: str) -> bytes:
    body = _download(id, "pdf", "application/pdf", _MAX_PDF, 240, _NO_PDF, _PDF_TOO_BIG)
    if b"%PDF-" not in body[:1024] or b"%%EOF" not in body[-2048:]:
        raise Problem("The PDF from arXiv arrived incomplete. Try again.", "paper_unavailable")
    return bytes(body)
