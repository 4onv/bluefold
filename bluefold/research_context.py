"""Local reading feedback and project-scoped research links. No project data in the library."""

import json
import math
import re
from collections import Counter

from . import papers, reading, research_questions, similar, topics, traces
from .engine import Problem
from .engine.api import call
from .repeats import judge


def _entries():
    return [dict(item["paper"], topics=item["topics"]) for item in reading._kept().get("papers", [])] + reading._posts()


def _profile(row):
    return row["title"], row.get("abstract", row.get("summary", "")), row["topics"]


def _terms(profile):
    counts = similar._terms(*profile)
    # Short Han queries do not have word boundaries. Match adjacent characters locally.
    for part in profile[:2]:
        for run in re.findall(r"[\u3400-\u9fff]+", part):
            counts.update(run[i:i + 2] for i in range(len(run) - 1))
    return counts


@call
def research_recommendations(id):
    """Rank cached articles against one question, its evidence and explicit reader feedback."""
    with papers._store() as db:
        research_questions._check(db, id)
        question = research_questions._detail(db, id)
        feedback = {}
        if papers._has(db, "reading_feedback"):
            feedback = {key: (vote, json.loads(data)) for key, vote, data in db.execute(
                "SELECT source,vote,profile FROM reading_feedback WHERE question=? ORDER BY rowid DESC", (id,))}
    title = question["topic"]
    entries = _entries()
    documents = [_terms(_profile(row)) for row in entries]
    freq = Counter(term for doc in documents for term in doc)
    weights = {term: 1 + math.log((1 + len(entries)) / (1 + n)) for term, n in freq.items()}

    def vector(counts):
        values = {term: weights[term] * (1 + math.log(n)) for term, n in counts.items() if term in weights}
        norm = math.sqrt(sum(v * v for v in values.values())) or 1
        return {key: v / norm for key, v in values.items()}

    focus = vector(_terms((title, "", topics.of(title))))
    anchors = [(1, (e["title"], e["quote"], [])) for e in question["excerpts"][:40]]
    anchors += [(vote, profile) for vote, profile in list(feedback.values())[:80]]
    signals = [(vote, profile[0], vector(_terms(profile))) for vote, profile in anchors]
    matches = {}
    for row, doc in zip(entries, documents, strict=True):
        values = vector(doc)

        def score(other, values=values):
            return sum(v * other.get(k, 0) for k, v in values.items())

        positive, reason = max([(score(focus), title), *((score(other) * .8, label) for vote, label, other in signals if vote > 0)])
        negative = max((score(other) for vote, _, other in signals if vote < 0), default=0)
        vote = feedback.get(row["id"], (0,))[0]
        rank = positive - .35 * negative
        if vote or rank > .035:
            matches[row["id"]] = dict(score=round(rank + vote, 5), title=reason, vote=vote)
    return matches


@call
def rate_research_source(id, source, vote):
    """+1 is useful, -1 is excluded for this question only, 0 removes the rating."""
    if type(vote) is not int or vote not in (-1, 0, 1) or not isinstance(source, str):
        raise Problem("Choose useful, exclude or undo")
    row = next((row for row in _entries() if row["id"] == source), None)
    if vote and not row:
        raise Problem("The article is no longer in the inbox.", "not_found")
    with papers._store(writing=True) as db:
        research_questions._check(db, id)
        db.execute("""CREATE TABLE IF NOT EXISTS reading_feedback (
            question TEXT, source TEXT, vote INTEGER, profile TEXT, PRIMARY KEY(question,source))""")
        if vote:
            db.execute("INSERT OR REPLACE INTO reading_feedback VALUES (?,?,?,?)", (id, source, vote, json.dumps(_profile(row))))
        else:
            db.execute("DELETE FROM reading_feedback WHERE question=? AND source=?", (id, source))


@call
def link_research_case(project, question_id, id, revision, linked=True):
    """Only the project stores case IDs. The question itself stays in the local library."""
    if type(linked) is not bool or not isinstance(id, str):
        raise Problem("Choose a project case")
    with papers._store() as library:
        research_questions._check(library, question_id)
    with traces.store(project, writing=True) as db:
        traces.read(db, id, revision)
        db.execute("""CREATE TABLE IF NOT EXISTS research_cases (
            question TEXT, source TEXT, PRIMARY KEY(question,source))""")
        if linked:
            db.execute("INSERT OR IGNORE INTO research_cases VALUES (?,?)", (question_id, id))
        else:
            db.execute("DELETE FROM research_cases WHERE question=? AND source=?", (question_id, id))


@call
def research_cases(project, question_id):
    """Refresh the linked baselines and their protected cases from the active project on each visit."""
    with papers._store() as library:
        research_questions._check(library, question_id)
    with traces.store(project) as db:
        if not db or not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='research_cases'").fetchone():
            return []
        rows = db.execute("""SELECT t.record FROM research_cases c JOIN traces t ON t.id=c.source
                             WHERE c.question=? ORDER BY c.rowid DESC""", (question_id,))
        result = []
        for data, in rows:
            t = json.loads(data)
            suite = traces.regression(db, t["version"], summaries=True)
            result.append(dict(id=t["id"], name=t["name"], version=t["version"], revision=t["revision"],
                               outcome=judge(t["outcome"], t.get("verdict")), use=t["use"], example=t["example"], plan=t.get("changeKind"),
                               protected=[name for name, case in suite.items() if judge(case["outcome"], case.get("verdict")) == "pass"],
                               count=len(suite)))
        return result
