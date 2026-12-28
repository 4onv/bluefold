"""Search saved reading copies on this machine. Reader annotations are local-only matches."""

import heapq
import json
import re
from collections import Counter
from html.parser import HTMLParser

from . import blogs, paper_agent, paper_reader, papers, reading, research_questions
from .engine import Problem
from .engine.api import call
from .engine.files import digest

# Keep a passage small enough to inspect before sharing. The overlap accommodates
# phrases at a boundary in long paragraphs, without crossing a heading or page.
_LENGTH = 720
_STOP = set("a an and are as at by can did do does for from how in is it of on or that the this to was what when where which why with".split())


class _Blog(HTMLParser):
    """Extract local plain text only. Prefer article/main over surrounding site chrome."""

    def __init__(self):
        super().__init__()
        self.stack = []
        self.parts = []
        self.heading = ""
        self.blocks = []
        self.priority = 0
        self.size = 0

    def flush(self):
        text = " ".join("".join(self.parts).split())
        self.parts.clear()
        if not paper_agent._text(text, paper_reader._MAX_TEXT):
            return
        if self.stack and self.stack[-1][0] in paper_reader._HEADINGS:
            self.heading = text[:300]
        self.blocks.append((self.heading, text))
        self.size += len(text)

    def handle_starttag(self, tag, attrs):
        if tag in paper_reader._VOID:
            if tag == "br":
                self.parts.append(" ")
            return
        if len(self.stack) >= paper_reader._MAX_DEPTH:
            raise ValueError
        parent = self.stack[-1][1] if self.stack else 0
        attrs = dict(attrs)
        style = re.sub(r"\s+", "", attrs.get("style") or "").lower()
        if (parent < 0 or tag in paper_reader._IGNORE or "hidden" in attrs or attrs.get("aria-hidden") == "true"
                or "display:none" in style or "visibility:hidden" in style):
            priority = -1
        else:
            priority = max(parent, {"main": 1, "article": 2}.get(tag, 0))
            if priority > self.priority:
                self.priority = priority
                self.blocks.clear()
                self.parts.clear()
                self.size, self.heading = 0, ""
            if tag in paper_reader._HEADINGS or tag in paper_reader._BLOCKS or tag in {"section", "div", "main", "article"}:
                self.flush()
        self.stack.append((tag, priority))

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                if tag in paper_reader._HEADINGS or tag in paper_reader._BLOCKS or tag in {"section", "div", "main", "article"}:
                    self.flush()
                del self.stack[i:]
                break

    def handle_data(self, data):
        if self.size < paper_reader._MAX_TEXT and len(self.blocks) < paper_reader._MAX_PARAGRAPHS:
            if (self.stack[-1][1] if self.stack else 0) == self.priority:
                self.parts.append(data)


def _blog_blocks(id):
    # Never call read_post, which can fetch a missing page. A missing/corrupt
    # download leaves its saved summary searchable.
    folder = reading._folder(id)
    file = folder / "page.html"
    try:
        if folder.parent.is_symlink() or folder.is_symlink() or file.is_symlink() or not file.is_file():
            return []
        with file.open("rb") as fp:
            raw = fp.read(blogs.MAX_BYTES + 1)
        if len(raw) > blogs.MAX_BYTES:
            return []
        page = _Blog()
        page.feed(raw.decode())
        page.close()
        page.flush()
        return page.blocks
    except (OSError, ValueError, AssertionError):
        return []


def _pieces(text):
    start = 0
    while start < len(text):
        end = min(start + _LENGTH, len(text))
        if end < len(text):
            split = text.rfind(" ", start + _LENGTH // 2, end)
            if split != -1:
                end = split
        raw = text[start:end]
        if quote := raw.strip():
            yield start + len(raw) - len(raw.lstrip()), quote
        if end == len(text):
            break
        start = end - 100
        split = text.find(" ", start, end - 50)
        if split != -1:
            start = split + 1


def _passages(source, blocks, mode):
    paper = mode in ("abstract", "text")
    id = source["id"]
    offset = 0
    for section, text in blocks:
        for start, quote in _pieces(text):
            excerpt = dict(kind="paper" if paper else "post", sourceId=id, title=source["title"],
                           url="https://arxiv.org/abs/" + id if paper else source["url"],
                           mode=mode, quote=quote, context="", section=section[:300], page=None)
            # The reader concatenates headings and paragraphs in DOM order.
            # Blog cleanup may change this order; rely on a unique text match there.
            if mode != "post":
                excerpt["offset"] = offset + len(text[:start].encode("utf-16-le")) // 2
            yield excerpt
        offset += len(text.encode("utf-16-le")) // 2


def _library(db, counts, wanted=None):
    for table in ("papers", "posts"):
        if not papers._has(db, table):
            continue
        paper = table == "papers"
        body = "body" if paper else "NULL"
        for id, meta, data in db.execute(f"SELECT id,metadata,{body} FROM {table} ORDER BY rowid DESC"):
            if wanted is not None and _prefix(id) not in wanted:
                continue
            source = json.loads(meta)
            counts["sources"] += 1
            if source.get("id") != id:
                raise Problem("A saved source changed. Reopen your library.", "changed")
            if paper:
                counts["skippedPdfs"] += int(papers.pdf(id).is_file())
                yield from _passages(source, [("Abstract", source["abstract"])], "abstract")
                if data:
                    sections = json.loads(data)
                    blocks = ((s["heading"], text) for s in sections for text in (s["heading"], *s["paragraphs"]))
                    counts["fullText"] += 1
                    yield from _passages(source, blocks, "text")
            else:
                yield from _passages(source, [("Summary", source["summary"])], "summary")
                blocks = _blog_blocks(id)
                counts["fullText"] += int(bool(blocks))
                yield from _passages(source, blocks, "post")


def _prefix(id):
    return digest(["reading", id])[:16]


def _ref(excerpt):
    # The prefix narrows revalidation to selected sources. The rest binds the
    # exact quote and locator, and no caller-supplied text goes into a prompt.
    return _prefix(excerpt["sourceId"]) + digest(excerpt)[:48]


def _hit(excerpt, question_id=None, topic=None):
    return dict(ref=None if question_id else _ref(excerpt), excerpt=excerpt, questionId=question_id,
                question=topic, excerptId=digest(excerpt)[:32] if question_id else None)


def resolve_passages(refs):
    """Re-read selected public passages, in order. No client records or user annotations."""
    if (not isinstance(refs, list) or not 1 <= len(refs) <= 8
            or not all(isinstance(ref, str) and re.fullmatch("[0-9a-f]{64}", ref) for ref in refs)
            or len(set(refs)) != len(refs)):
        raise Problem("Select one to eight distinct passages")
    found = {}
    with papers._store() as db:
        for excerpt in _library(db, Counter(), {ref[:16] for ref in refs}):
            ref = _ref(excerpt)
            if ref in refs:
                research_questions._validate(excerpt)
                found[ref] = _hit(excerpt)
                if len(found) == len(refs):
                    return [found[ref] for ref in refs]
    raise Problem("A selected passage changed or was removed. Search the library again.", "changed")


def _annotations(db):
    if not papers._has(db, "research_questions"):
        return
    rows = db.execute("""SELECT q.id,q.topic,e.id,e.excerpt FROM research_excerpts e
                         JOIN research_questions q ON q.id=e.question ORDER BY e.rowid DESC""")
    for question, topic, key, raw in rows:
        excerpt = json.loads(raw)
        research_questions._validate(excerpt)
        if digest(excerpt)[:32] != key:
            raise Problem("A saved passage could not be checked.", "changed")
        yield excerpt, question, topic


def _rank(excerpt, query, words, topic):
    body = excerpt["quote"].casefold()
    title = excerpt["title"].casefold()
    # A title-only match should open the abstract, not every paragraph in a book.
    more = topic.casefold() if topic else ""
    if excerpt["mode"] in ("abstract", "summary") and not excerpt.get("offset"):
        more += " " + title
    matches = sum(word in body for word in words)
    if not matches and not any(word in more for word in words):
        return None
    combined = sum(word in body or word in more for word in words)
    return (query in body or query in more, combined, matches, query in title, bool(topic))


@call
def search_research(query, limit=30):
    """Rank local passages only. Put the best result per source before additional mentions."""
    if not paper_agent._text(query, 500) or type(limit) is not int or not 1 <= limit <= 100:
        raise Problem("Enter up to 500 characters and request 1 to 100 results")
    phrase = " ".join(query.casefold().split())
    tokens = list(dict.fromkeys(re.findall(r"[^\W_]+", phrase)))
    if not tokens:
        raise Problem("Enter words to search for in your library")
    words = [w for w in tokens if w not in _STOP] or tokens
    counts = dict(sources=0, fullText=0, skippedPdfs=0)
    first, others = {}, []
    total = 0

    def consider(excerpt, question=None, topic=None):
        nonlocal total
        score = _rank(excerpt, phrase, words, topic)
        if score is None:
            return
        total += 1
        item = score, -total, (excerpt, question, topic)
        key = excerpt["sourceId"]
        if key not in first:
            first[key] = item
            return
        if item > first[key]:
            item, first[key] = first[key], item
        heapq.heappush(others, item)
        if len(others) > limit:
            heapq.heappop(others)

    with papers._store() as db:
        for excerpt in _library(db, counts):
            consider(excerpt)
        for row in _annotations(db):
            consider(*row)
    items = heapq.nlargest(limit, first.values())
    items.extend(heapq.nlargest(limit - len(items), others))
    return dict(hits=[_hit(*row) for _, _, row in items], total=total, **counts)
