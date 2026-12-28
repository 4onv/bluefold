"""Local checkpoints for a reviewed search plan and its selected public sources."""

import json
import re

from . import paper_agent, paper_sources, papers, reading, studies
from .engine import Problem
from .engine.api import call
from .engine.files import digest, now


@call
def research_source(ref):
    """Bring a paper preview or a saved post into a study, without a search or an agent."""
    if isinstance(ref, str) and re.fullmatch("post:[a-f0-9]{32}", ref):
        for post in reading.saved_posts():
            if post["id"] == ref[5:]:
                if len(post["summary"].strip()) < 12:
                    raise Problem("This post has too little public text to compare")
                return studies._post(post)
        raise Problem("Save the post to your library first", "not_found")
    return studies._paper(papers._selection([ref])[0])


def _plan(topic, steps, scope):
    if not paper_agent._text(topic, 500) or scope not in ("public", "library"):
        raise Problem("Enter a study question and choose a search scope")
    if not isinstance(steps, list) or not 1 <= len(steps) <= 4:
        raise Problem("Keep one to four searches in the plan")
    for step in steps:
        if (not isinstance(step, dict) or step.keys() != {"question", "query"}
                or not all(isinstance(step[k], str) and len(step[k]) <= limit and step[k].isprintable()
                           for k, limit in (("question", 300), ("query", 180)))):
            raise Problem("Check the questions and search terms in this plan")


@call
def save_research_draft(topic, steps, scope, refs):
    """Save an immutable starting point. Repeated saves of identical content share a row."""
    _plan(topic, steps, scope)
    sources = studies._resolve(refs, minimum=0)
    # Reopening a draft must not recreate a deleted post. Keep only its bound reference.
    selected = [s if s["kind"] == "paper" else {"ref": s["ref"]} for s in sources]
    data = dict(topic=topic.strip(), steps=steps, scope=scope, selected=selected)
    key = digest(data)
    with papers._store(writing=True) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS research_drafts (
            id TEXT PRIMARY KEY, created TEXT NOT NULL, topic TEXT NOT NULL, draft TEXT NOT NULL)""")
        db.execute("INSERT OR IGNORE INTO research_drafts VALUES(?,?,?,?)", (key, now(), data["topic"], json.dumps(data)))
    return key


@call
def research_drafts():
    with papers._store() as db:
        if not papers._has(db, "research_drafts"):
            return []
        return [dict(id=id, createdAt=created, topic=topic) for id, created, topic in
                db.execute("SELECT id,created,topic FROM research_drafts ORDER BY rowid DESC")]


def _get(db, id):
    if not isinstance(id, str) or not re.fullmatch("[a-f0-9]{64}", id):
        raise Problem("Choose a research draft")
    if papers._has(db, "research_drafts"):
        row = db.execute("SELECT draft FROM research_drafts WHERE id=?", (id,)).fetchone()
        if row:
            return row[0]
    raise Problem("This draft no longer exists", "not_found")


@call
def research_draft(id):
    """Rehydrate public records only. No query, case link, history or approval is replayed."""
    with papers._store() as db:
        stored = _get(db, id)
    try:
        draft = json.loads(stored)
        if digest(draft) != id or not isinstance(draft["selected"], list) or len(draft["selected"]) > 8:
            raise ValueError
        _plan(draft["topic"], draft["steps"], draft["scope"])
        selected = draft.pop("selected")
        posts = {s["ref"]: s for s in map(studies._post, reading.saved_posts())} if any("kind" not in s for s in selected) else {}
        sources, records = [], []
        for source in selected:
            if "kind" not in source:
                if source["ref"] in posts:
                    sources.append(posts[source["ref"]])
                continue
            record = dict(source, abstract=source["text"])
            if paper_sources.normalize_id(record["id"]) != record["id"] or studies._paper(record, remember=False) != source:
                raise ValueError
            records.append(record)
            sources.append(source)
    except (KeyError, ValueError, TypeError, AttributeError, Problem):
        raise Problem("The draft could not be checked. Start a new study.", "changed") from None
    for record in records:
        studies._paper(record)
    return dict(draft, sources=sources, missing=len(selected) - len(sources))


@call
def remove_research_draft(id):
    with papers._store(writing=True) as db:
        _get(db, id)
        db.execute("DELETE FROM research_drafts WHERE id=?", (id,))
