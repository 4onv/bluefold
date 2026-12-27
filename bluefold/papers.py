"""Local reading library. Only records retrieved from a supported source can enter an agent prompt."""

import contextlib
import http.client
import json
import os
import re
import secrets
import sqlite3
import tempfile
import threading
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor

from . import blogs, paper_agent, paper_reader, paper_sources, topics
from .engine import Problem
from .engine.files import digest, home, locked, now, read_json, write_json

# Unsaved search results are short-lived. A reference binds a selection to the exact abstract shown.
_recent = OrderedDict()
_guard = threading.Lock()


def _preview(paper):
    record = dict(paper, ref=digest(paper))
    key = (home(), record["ref"])
    with _guard:
        _recent[key] = record
        _recent.move_to_end(key)
        if len(_recent) > 256:
            _recent.popitem(last=False)
    return record


def search(query):
    return [_preview(row) for row in paper_sources.search(query)]


def lookup(identifier):
    return _preview(paper_sources.lookup(identifier))


@contextlib.contextmanager
def _store(*, writing=False):
    path = home() / "research.sqlite3"
    if path.is_symlink():
        raise Problem("Use a local file for the research library")
    if not writing and not path.exists():
        yield None
        return
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        with contextlib.closing(sqlite3.connect(path, timeout=5)) as db, db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA secure_delete=ON")
            if writing:
                path.chmod(0o600)
                db.execute("BEGIN IMMEDIATE")
                db.execute("""CREATE TABLE IF NOT EXISTS papers (
                    id TEXT PRIMARY KEY, ref TEXT UNIQUE, metadata TEXT NOT NULL, saved TEXT NOT NULL,
                    notes TEXT DEFAULT '', finished INTEGER DEFAULT 0, revision INTEGER NOT NULL, body TEXT)""")
                db.execute("CREATE TABLE IF NOT EXISTS places (id TEXT PRIMARY KEY, page INTEGER NOT NULL)")
            else:
                db.execute("BEGIN")
            yield db
    except (sqlite3.Error, json.JSONDecodeError) as e:
        raise Problem("Could not open the research library. Check the Bluefold data folder.", "not_ready") from e


def _selection(refs):
    if not isinstance(refs, list) or not 1 <= len(refs) <= 12 or not all(isinstance(ref, str) and re.fullmatch("[a-f0-9]{64}", ref) for ref in refs):
        raise Problem("Select one to twelve papers from the results or library")
    selected = []
    with _store() as db:
        for ref in refs:
            with _guard:
                row = _recent.get((home(), ref))
            if row is None and db is not None:
                result = db.execute("SELECT metadata FROM papers WHERE ref=?", (ref,)).fetchone()
                if result:
                    row = json.loads(result[0])
            if row is None:
                raise Problem("These results expired. Search again or reopen a saved paper.", "not_found")
            selected.append(row)
    if len({row["id"] for row in selected}) != len(selected):
        raise Problem("Choose each paper only once")
    return selected


def recommend(topic, refs, agent, model=None, effort=None):
    # Strip any previous reading guide, private notes and full text.
    selected = _selection(refs)
    papers = {row["id"]: {k: v for k, v in row.items() if k not in ("ref", "guide")} for row in selected}
    notes = paper_agent.recommend(topic, list(papers.values()), agent, model, effort)
    return [_preview(dict(papers[note["id"]], guide=dict(note, agent=agent, model=model, generatedAt=now()))) for note in notes]


def library():
    with _store() as db:
        if db is None:
            return []
        # A library from an earlier version has no places until something is saved again.
        known = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='places'").fetchone()
        places = dict(db.execute("SELECT id,page FROM places")) if known else {}
        rows = db.execute("SELECT id,metadata,saved,notes,finished,revision,body IS NOT NULL FROM papers ORDER BY rowid DESC").fetchall()
    saved = []
    for id, meta, at, notes, read, rev, body in rows:
        paper = json.loads(meta)
        saved.append(dict(paper, savedAt=at, notes=notes, read=bool(read), revision=rev, hasText=bool(body), hasPdf=pdf(id).is_file(),
                          page=places.get(id, 1), topics=topics.of(paper["title"], paper["abstract"])))
    return saved


def save(refs):
    """Import a whole selection atomically. Preserve the user's notes and a previously downloaded article."""
    rows = _selection(refs)
    with _store(writing=True) as db:
        for row in reversed(rows):
            old = db.execute("SELECT metadata FROM papers WHERE id=?", (row["id"],)).fetchone()
            if old:
                # Re-import is a no-op unless the user explicitly saves a new study guide.
                previous = json.loads(old[0])
                if not row.get("guide") or previous["ref"] == row["ref"]:
                    continue
                if previous["abstract"] != row["abstract"]:
                    raise Problem("The abstract changed. Create a new guide from the saved paper.", "changed")
                db.execute("UPDATE papers SET ref=?,metadata=?,revision=revision+1 WHERE id=?", (row["ref"], json.dumps(row), row["id"]))
            else:
                # Separate lifetimes of the same ID, even after removal and re-import in another window.
                revision = secrets.randbits(48) + 1
                db.execute("INSERT INTO papers(id,ref,metadata,saved,revision) VALUES(?,?,?,?,?)", (row["id"], row["ref"], json.dumps(row), now(), revision))
    return [row["id"] for row in rows]


def _check(db, id, revision=None):
    if not isinstance(id, str) or len(id) > 40:
        raise Problem("Select a saved paper")
    found = db.execute("SELECT revision FROM papers WHERE id=?", (id,)).fetchone() if db is not None else None
    if not found:
        raise Problem("This paper is not in the library", "not_found")
    if revision is not None and (type(revision) is not int or revision != found[0]):
        raise Problem("This paper changed in another window. Reload the library first.", "changed")
    return found[0]


def update(id, revision, notes, read):
    if type(revision) is not int or type(read) is not bool or not isinstance(notes, str) or len(notes) > 20000 or any(0xD800 <= ord(c) <= 0xDFFF for c in notes):
        raise Problem("Supply a reading status and notes of up to 20,000 characters")
    with _store(writing=True) as db:
        _check(db, id, revision)
        db.execute("UPDATE papers SET notes=?,finished=?,revision=revision+1 WHERE id=?", (notes, read, id))
    return revision + 1


def remove(id, revision):
    if type(revision) is not int:
        raise Problem("Select a saved paper")
    with _store(writing=True) as db:
        _check(db, id, revision)
        pdf(id).unlink(missing_ok=True)
        db.execute("DELETE FROM places WHERE id=?", (id,))
        db.execute("DELETE FROM papers WHERE id=?", (id,))


def read_text(id, *, download=False):
    with _store() as db:
        revision = _check(db, id)
        body = db.execute("SELECT body FROM papers WHERE id=?", (id,)).fetchone()[0]
        if body is not None:
            return json.loads(body)
    if not download:
        raise Problem("Download the reading copy first", "not_ready")
    # Never hold the library lock across a network request.
    sections = paper_reader.fetch_text(id)
    with _store(writing=True) as db:
        _check(db, id, revision)
        db.execute("UPDATE papers SET body=?, revision=revision+1 WHERE id=?", (json.dumps(sections, ensure_ascii=False), id))
    return sections


def pdf(id):
    """Where the PDF of a saved paper lies. The name comes from the checked identifier only."""
    return home() / "papers" / f"{paper_sources.normalize_id(id)}.pdf"


def download_pdf(id):
    with _store() as db:
        _check(db, id)
    path = pdf(id)
    if path.is_file():
        return
    data = paper_reader.fetch_pdf(id)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Notes may change during the download. Only a paper removed in the meantime stays without its file.
    with _store(writing=True) as db:
        _check(db, id)
        part = tempfile.NamedTemporaryFile(dir=path.parent, suffix=".part", delete=False)  # readable for this user only
        try:
            with part:
                part.write(data)
            os.replace(part.name, path)
        except BaseException:
            os.unlink(part.name)
            raise


def keep_place(id, page):
    """Remember the page where reading stopped. This is no edit, so open notes stay valid."""
    if type(page) is not int or not 1 <= page <= 100_000:
        raise Problem("Give the page of the paper as a whole number")
    with _store(writing=True) as db:
        _check(db, id)
        db.execute("INSERT INTO places(id,page) VALUES(?,?) ON CONFLICT(id) DO UPDATE SET page=excluded.page", (id, page))


def _list():
    return home() / "reading-list.json"


def _kept():
    """The last list. It is only a copy of public pages, so a damaged one is read as none."""
    try:
        kept = read_json(_list(), {})
    except ValueError:
        kept = {}
    return kept if isinstance(kept, dict) else {}


def reading_list():
    """What the last refresh found. No network."""
    kept = _kept()
    # The reference of a paper covers its own record only, so votes and topics never change it.
    papers = [dict(_preview(row["paper"]), votes=row["votes"], topics=row["topics"]) for row in kept.get("papers", [])]
    return dict(topics=topics.NAMES, blogs=len(blogs.SOURCES), updatedAt=kept.get("updatedAt"), failed=kept.get("failed", []), papers=papers, posts=kept.get("posts", []))


def _daily():
    try:
        found = paper_sources.daily()
    except (OSError, http.client.HTTPException, ValueError):
        return None
    rows = [dict(paper=paper, votes=votes, topics=topics.of(paper["title"], paper["abstract"])) for paper, votes in found]
    return [row for row in rows if row["topics"]]


def refresh_reading_list():
    """Read the public feeds of every blog and the daily papers once. A source that fails keeps what it had."""
    with locked(home() / ".reading-list.lock", wait=0) as mine:
        if mine is None:
            raise Problem("The list is already being refreshed", "busy")
        with ThreadPoolExecutor(1) as pool:
            daily = pool.submit(_daily)
            posts, failed = blogs.fetch()
            papers = daily.result()
        old = _kept()
        posts += [post for post in old.get("posts", []) if post["source"] in failed]
        if papers is None:
            papers, failed = old.get("papers", []), [*failed, "Hugging Face Papers"]
        if not posts and not papers:
            raise Problem("No source could be reached. Check your connection and try again.", "paper_source")
        posts.sort(key=lambda post: post["published"], reverse=True)
        papers.sort(key=lambda row: row["paper"]["published"], reverse=True)
        write_json(_list(), dict(updatedAt=now(), failed=failed, papers=papers, posts=posts))
    return reading_list()
