"""Local reading list positions and dismissals. Search text and private notes stay out of this state."""

import re

from . import papers, reading, topics
from .engine import Problem
from .engine.api import call


@call
def reading_view():
    """Last selected items for Inbox and Library, and hidden feed entries. Never fetch a source."""
    with papers._store() as db:
        views = {}
        if papers._has(db, "reading_views"):
            for tab, topic, kind, unread, item in db.execute("SELECT tab,topic,kind,unread,item FROM reading_views"):
                views[tab] = dict(topic=topic, kind=kind, unread=bool(unread), item=item)
        dismissed = []
        if papers._has(db, "reading_dismissals"):
            dismissed = [row[0] for row in db.execute("SELECT id FROM reading_dismissals ORDER BY rowid")]
    return dict(views=views, dismissed=dismissed)


@call
def keep_reading_view(tab, topic, kind, unread, item):
    """Store a tab's filters and current article ID, independently of its reading progress."""
    allowed = ["", *(t["id"] for t in topics.NAMES)]
    if tab == "discover":
        allowed.append("for-you")
    if (tab not in ("discover", "library") or topic not in allowed
            or kind not in ("all", "papers", "blogs") or type(unread) is not bool
            or not isinstance(item, str) or (item and not re.fullmatch(r"(?:[a-f0-9]{32}|\d{4}\.\d{4,5}(?:v\d{1,6})?)", item))):
        raise Problem("Choose a reading list and a valid filter")
    with papers._store(writing=True) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS reading_views (
            tab TEXT PRIMARY KEY, topic TEXT, kind TEXT, unread INTEGER, item TEXT)""")
        db.execute("INSERT OR REPLACE INTO reading_views VALUES(?,?,?,?,?)", (tab, topic, kind, unread, item))


@call
def dismiss_reading_item(id, dismissed):
    """Hide or restore a feed item without changing the library, its notes or its evidence."""
    if not isinstance(id, str) or type(dismissed) is not bool:
        raise Problem("Choose an item from the inbox")
    if dismissed and not (any(id == p["id"] for p in reading._posts()) or
                          any(id == row["paper"]["id"] for row in reading._kept().get("papers", []))):
        raise Problem("This entry is no longer in the inbox", "not_found")
    with papers._store(writing=True) as db:
        db.execute("CREATE TABLE IF NOT EXISTS reading_dismissals (id TEXT PRIMARY KEY)")
        if dismissed:
            db.execute("INSERT OR IGNORE INTO reading_dismissals VALUES(?)", (id,))
        else:
            db.execute("DELETE FROM reading_dismissals WHERE id=?", (id,))
