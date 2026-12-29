"""Private reader highlights, independent of research evidence and agent inputs."""

import json
import re
import secrets

from . import paper_agent, paper_sources, papers, research_questions
from .engine import Problem
from .engine.api import call
from .engine.files import digest


def _key(excerpt):
    # A second occurrence of the same sentence is a distinct highlight.
    return digest([excerpt.get(k) for k in ("kind", "sourceId", "mode", "page", "offset", "quote")])[:32]


def _contents(note, exchanges):
    if note != "" and not paper_agent._text(note, 4000):
        raise Problem("Write a note of up to 4,000 characters")
    limits = {"question": 1500, "answer": 4000, "by": 512}
    if not isinstance(exchanges, list) or len(exchanges) > 20 or any(
        not isinstance(turn, dict) or turn.keys() != limits.keys()
        or not all(paper_agent._text(turn[key], size) for key, size in limits.items())
        for turn in exchanges
    ):
        raise Problem("Choose up to 20 exchanges about this passage")


def _changed():
    return Problem("This highlight changed in another window. Reopen Highlights and try again.", "changed")


@call
def reading_annotations(kind, id, mode):
    if kind == "paper":
        if mode not in ("abstract", "text", "pdf") or paper_sources.normalize_id(id) != id:
            raise Problem("Choose a paper and reading view")
    elif kind != "post" or mode not in ("summary", "post") or not isinstance(id, str) or not re.fullmatch("[a-f0-9]{32}", id):
        raise Problem("Choose a paper or blog post and reading view")
    with papers._store() as db:
        if not papers._has(db, "reading_annotations"):
            return []
        rows = db.execute("""SELECT id,revision,excerpt,note,exchanges FROM reading_annotations
                             WHERE kind=? AND source=? AND mode=? ORDER BY rowid DESC""", (kind, id, mode))
        result = []
        for key, revision, raw, note, saved in rows:
            excerpt, exchanges = json.loads(raw), json.loads(saved)
            research_questions._validate(excerpt)
            _contents(note, exchanges)
            if (_key(excerpt) != key
                    or (excerpt["kind"], excerpt["sourceId"], excerpt["mode"]) != (kind, id, mode)):
                raise Problem("A saved highlight could not be checked.", "changed")
            result.append(dict(id=key, revision=revision, excerpt=excerpt, note=note, exchanges=exchanges))
        return result


@call
def save_reading_annotation(excerpt, note="", exchanges=None, revision=None):
    research_questions._validate(excerpt)
    _contents(note, [] if exchanges is None else exchanges)
    if revision is not None and type(revision) is not int:
        raise Problem("Choose a saved highlight")
    key = _key(excerpt)
    with papers._store(writing=True) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS reading_annotations (
            id TEXT PRIMARY KEY, kind TEXT NOT NULL, source TEXT NOT NULL, mode TEXT NOT NULL,
            revision INTEGER NOT NULL, excerpt TEXT NOT NULL, note TEXT NOT NULL, exchanges TEXT NOT NULL)""")
        db.execute("CREATE INDEX IF NOT EXISTS reading_source ON reading_annotations(kind,source,mode)")
        old = db.execute("SELECT revision,exchanges FROM reading_annotations WHERE id=?", (key,)).fetchone()
        if revision is None and not old:
            research_questions.check_passage(db, excerpt)
            # Never copy surrounding prose or unselected chat turns into a highlight.
            revision = secrets.randbits(48) + 1
            db.execute("INSERT INTO reading_annotations VALUES(?,?,?,?,?,?,?,?)",
                       (key, excerpt["kind"], excerpt["sourceId"], excerpt["mode"], revision,
                        json.dumps(dict(excerpt, context="")), note, json.dumps(exchanges or [])))
        elif old and old[0] == revision:
            # Retain the original anchor even if the source later disappears.
            revision += 1
            db.execute("UPDATE reading_annotations SET revision=?,note=?,exchanges=? WHERE id=?",
                       (revision, note, old[1] if exchanges is None else json.dumps(exchanges), key))
        else:
            raise _changed()
    return dict(id=key, revision=revision)


@call
def remove_reading_annotation(id, revision):
    if not isinstance(id, str) or not re.fullmatch("[a-f0-9]{32}", id) or type(revision) is not int or not 0 < revision < 2**53:
        raise Problem("Choose a saved highlight")
    with papers._store(writing=True) as db:
        if not papers._has(db, "reading_annotations") or not db.execute(
                "DELETE FROM reading_annotations WHERE id=? AND revision=?", (id, revision)).rowcount:
            raise _changed()
