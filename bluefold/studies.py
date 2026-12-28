"""User-directed literature searches and local snapshots of cited research briefs."""

import json
import re
import secrets

from . import paper_sources, papers, reading, research_agent
from .engine import Problem
from .engine.api import call
from .engine.files import digest, now


def _paper(row, *, remember=True):
    # A saved reading guide is not a source. Keep only the original public metadata.
    record = {k: row[k] for k in ("id", "title", "authors", "abstract", "published", "source")}
    record["url"] = "https://arxiv.org/abs/" + record["id"]
    record["pdf"] = "https://arxiv.org/pdf/" + record["id"]
    ref = papers._preview(record)["ref"] if remember else digest(record)
    return dict(id=record["id"], kind="paper", title=record["title"], published=record["published"],
                source=record["source"], authors=record["authors"], text=record["abstract"],
                url=record["url"], ref=ref)


def _post(row):
    public = dict(id="post:" + row["id"], kind="post", title=row["title"], published=row["published"],
                  source=row["source"], text=row["summary"], url=row["url"])
    return dict(public, ref=public["id"] + ":" + digest(public))


def _work(identifier):
    # arXiv search, the fallback index and the local library may name different revisions.
    return re.sub(r"v\d+$", "", identifier) if not identifier.startswith("post:") else identifier


@call
def research_sources(query, scope):
    """One explicit request. The question, local notes and project are never used as search terms."""
    if not isinstance(query, str) or len(query) > 180 or not query.isprintable():
        raise Problem("Enter up to 180 characters of search terms")
    query = query.strip()
    if scope == "library":
        terms = query.casefold().split()
        rows = []
        for row in papers.library() + reading.saved_posts():
            text = row.get("abstract") or row.get("summary", "")
            fields = " ".join([row["title"], text, row["source"], row["id"]]).casefold()
            if len(text.strip()) >= 12 and all(term in fields for term in terms):
                rows.append(row)
        rows.sort(key=lambda s: s["published"], reverse=True)
    elif scope == "public" and query:
        if re.match(r"^(?:[a-z]+://|arxiv:|\d{4}\.\d+)", query, re.I):
            rows = [paper_sources.lookup(query)]
        else:
            rows = paper_sources.search(query)
    else:
        raise Problem("Choose the library or enter public search terms")
    # Do not evict the visible results from the preview cache with unseen library hits.
    unique = {}
    for row in rows:
        key = _work(row["id"]) if "abstract" in row else "post:" + row["id"]
        if key not in unique:
            unique[key] = _paper(row) if "abstract" in row else _post(row)
            if len(unique) == 48:
                break
    return list(unique.values())


def _resolve(refs):
    """Resolve exactly the reviewed records. Never accept source text or URLs from a caller."""
    if (not isinstance(refs, list) or not 2 <= len(refs) <= 8
            or not all(isinstance(r, str) and len(r) <= 110 for r in refs)):
        raise Problem("Choose two to eight different sources")
    paper_refs = [r for r in refs if not r.startswith("post:")]
    found = {r["ref"]: _paper(r) for r in papers._selection(paper_refs)} if paper_refs else {}
    if len(paper_refs) != len(refs):
        for row in reading.saved_posts():
            post = _post(row)
            if post["ref"] in refs and len(post["text"].strip()) >= 12:
                found[post["ref"]] = post
    if any(ref not in found for ref in refs):
        raise Problem("A source changed or is no longer available. Search again before continuing.", "changed")
    selected = [found[r] for r in refs]
    if len({_work(r["id"]) for r in selected}) != len(refs):
        raise Problem("Choose distinct sources, including only one version of each paper")
    return selected


def _trail(rows):
    if not isinstance(rows, list) or len(rows) > 24:
        raise Problem("Start a new study after 24 searches")
    for row in rows:
        if (not isinstance(row, dict) or row.keys() != {"scope", "query", "count"}
                or row["scope"] not in ("public", "library")
                or not isinstance(row["query"], str) or not row["query"].isprintable() or len(row["query"]) > 180
                or (row["count"] is not None and (type(row["count"]) is not int or not 0 <= row["count"] <= 48))):
            raise Problem("Check the search history")
    return rows


@call
def research_plan(topic, agent, model=None, effort=None):
    """Suggest subquestions and terms for review. Never contacts an index."""
    return research_agent.plan(topic, agent, model, effort)


@call
def research_brief(topic, refs, agent, model=None, effort=None, trail=None):
    """Synthesize only selected snapshots, and keep the validated result for offline review."""
    history = _trail([] if trail is None else trail)
    sources = _resolve(refs)
    answer = research_agent.synthesize(topic, sources, agent, model, effort)
    report = dict(answer, id=secrets.token_hex(16), createdAt=now(), topic=topic, agent=agent,
                  model=model, sources=sources, trail=history)
    with papers._store(writing=True) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS research_reports (
            id TEXT PRIMARY KEY, created TEXT NOT NULL, topic TEXT NOT NULL, agent TEXT NOT NULL, report TEXT NOT NULL)""")
        db.execute("INSERT INTO research_reports VALUES(?,?,?,?,?)",
                   (report["id"], report["createdAt"], topic, agent, json.dumps(report)))
    return report


@call
def research_reports():
    with papers._store() as db:
        if not papers._has(db, "research_reports"):
            return []
        return [dict(id=id, createdAt=created, topic=topic, agent=agent) for id, created, topic, agent in
                db.execute("SELECT id,created,topic,agent FROM research_reports ORDER BY rowid DESC")]


def _get(db, id):
    if not isinstance(id, str) or not re.fullmatch("[a-f0-9]{32}", id):
        raise Problem("Select a research report")
    if papers._has(db, "research_reports"):
        row = db.execute("SELECT report FROM research_reports WHERE id=?", (id,)).fetchone()
        if row:
            return row[0]
    raise Problem("This research report no longer exists", "not_found")


@call
def research_report(id):
    """Reopen the cited version rather than replacing it with a newer abstract."""
    with papers._store() as db:
        stored = _get(db, id)
    records = []
    try:
        report = json.loads(stored)
        if report["id"] != id:
            raise ValueError
        _trail(report["trail"])
        research_agent.validate_report({key: report[key] for key in research_agent.REPORT_SCHEMA["properties"]},
                                       report["sources"])
        for source in report["sources"]:
            if source["kind"] == "paper":
                record = dict(source, abstract=source["text"])
                expected = _paper(record, remember=False)
                records.append(record)
            else:
                expected = _post(dict(source, id=digest(source["url"])[:32], summary=source["text"]))
            if expected != source:
                raise ValueError
    except (KeyError, ValueError, TypeError, AttributeError, Problem):
        raise Problem("This report no longer matches its sources. Start a new study.", "changed") from None
    for record in records:
        _paper(record)
    return report


@call
def remove_research_report(id):
    with papers._store(writing=True) as db:
        _get(db, id)
        db.execute("DELETE FROM research_reports WHERE id=?", (id,))
