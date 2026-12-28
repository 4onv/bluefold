"""What is new: papers and blog posts from public sources, and the posts that stay in the library. Only an explicit request contacts a source."""

import http.client
import json
import re
import secrets
import shutil
import time
from concurrent.futures import ThreadPoolExecutor

from . import blogs, paper_sources, papers, similar, topics
from .engine import Problem
from .engine.files import digest, home, locked, now, read_json, write_json

MOST_PICTURES, MOST_BYTES = 300, 200_000_000  # of one post. Real ones stay below 25 MB


def _list():
    return home() / "reading-list.json"


def _kept():
    """The last list. It is only a copy of public pages, so a damaged one is read as none."""
    try:
        kept = read_json(_list(), {})
    except ValueError:
        kept = {}
    return kept if isinstance(kept, dict) else {}


def _posts():
    return [dict(post, id=digest(post["url"])[:32]) for post in _kept().get("posts", [])]


def reading_list():
    """What the last refresh found, and what of it is close to the library. No network."""
    kept = _kept()
    # The reference of a paper covers its own record only, so votes and topics never change it.
    found = [dict(papers._preview(row["paper"]), votes=row["votes"], topics=row["topics"]) for row in kept.get("papers", [])]
    posts = _posts()

    def said(rows):
        return [(row["title"], row["abstract"] if "abstract" in row else row["summary"], row["topics"]) for row in rows]

    for row, match in zip(found + posts, similar.closest(said(papers.library() + saved_posts()), said(found + posts)), strict=True):
        row["near"] = match
    sources = ["Hugging Face Papers", *(name for name, *_ in blogs.SOURCES)]
    return dict(topics=topics.NAMES, blogs=len(blogs.SOURCES), sources=sources, updatedAt=kept.get("updatedAt"), failed=kept.get("failed", []), papers=found, posts=posts)


def _daily():
    try:
        found = paper_sources.daily()
    except (OSError, http.client.HTTPException, ValueError):
        return None
    # A paper without a topic stays, as it can still be close to the library.
    return [dict(paper=paper, votes=votes, topics=topics.of(paper["title"], paper["abstract"])) for paper, votes in found]


def _refresh_one(source, old):
    """Only allow built-in feeds. Never pass a user-supplied URL to a reader."""
    if not old.get("updatedAt"):
        raise Problem("Load the inbox before refreshing a single source")
    posts, found = old.get("posts", []), old.get("papers", [])
    if source == "Hugging Face Papers":
        papers_today = _daily()
        offline = papers_today is None
        if not offline:
            found = papers_today
    else:
        target = next((item for item in blogs.SOURCES if item[0] == source), None)
        if target is None:
            raise Problem("Choose a source from the inbox")
        _, items, offline = blogs._source(target)
        if not offline:
            posts = items + [post for post in posts if post["source"] != source]
    failed = [name for name in old.get("failed", []) if name != source]
    if offline:
        failed.append(source)
    return found, posts, failed


def refresh_reading_list(source=None):
    """Read the public feeds of every blog and the daily papers once. A source that fails keeps what it had."""
    with locked(home() / ".reading-list.lock", wait=0) as mine:
        if mine is None:
            raise Problem("The list is already being refreshed", "busy")
        old = _kept()
        if source is not None:
            found, posts, failed = _refresh_one(source, old)
        else:
            with ThreadPoolExecutor(1) as pool:
                daily = pool.submit(_daily)
                posts, failed = blogs.fetch()
                found = daily.result()
            posts += [post for post in old.get("posts", []) if post["source"] in failed]
            if found is None:
                found, failed = old.get("papers", []), [*failed, "Hugging Face Papers"]
            if not posts and not found:
                raise Problem("No source could be reached. Check your connection and try again.", "paper_source")
        posts.sort(key=lambda post: post["published"], reverse=True)
        found.sort(key=lambda row: row["paper"]["published"], reverse=True)
        write_json(_list(), dict(updatedAt=old["updatedAt"] if source is not None else now(), failed=failed, papers=found, posts=posts))
        _tidy()
    return reading_list()


def _folder(id):
    if not isinstance(id, str) or not re.fullmatch("[a-f0-9]{32}", id):
        raise Problem("Choose a post from the list or the library", "not_found")
    return home() / "posts" / id


def _tidy():
    """The files of a post that was opened but not saved go after a day."""
    saved = {row["id"] for row in saved_posts()}
    for folder in (home() / "posts").glob("*"):
        if folder.name not in saved and time.time() - folder.stat().st_mtime > 86400:
            shutil.rmtree(folder, ignore_errors=True)


def saved_posts():
    with papers._store() as db:
        if not papers._has(db, "posts"):
            return []
        places = papers._reading_places(db, "post")
        rows = db.execute("SELECT metadata,saved,notes,finished,revision FROM posts ORDER BY rowid DESC").fetchall()
    saved = [dict(json.loads(meta), savedAt=at, notes=notes, read=bool(read), revision=rev) for meta, at, notes, read, rev in rows]
    return [dict(row, readingPlace=places.get(row["id"]), hasPage=(_folder(row["id"]) / "page.html").is_file()) for row in saved]


def _find(id):
    """The post itself. A saved one brings its own record, as the list drops older entries."""
    _folder(id)
    for post in [*_posts(), *saved_posts()]:
        if post["id"] == id:
            return post
    raise Problem("This post is no longer in the list. Refresh it, or open the original.", "not_found")


def read_post(id, *, cached=False):
    """The page of a post from the list or the library. It is downloaded once and then read from this computer."""
    if type(cached) is not bool:
        raise Problem("Choose whether to open a cached page only")
    post, file = _find(id), _folder(id) / "page.html"
    if not file.is_file():
        if cached:
            raise Problem("This post is no longer available offline", "not_ready")
        try:
            page = blogs.page(post["url"], post["source"])
        except blogs.FAILURES as e:
            raise Problem(f"{post['source']} did not send this post. Try again, or open the original.", "post_source") from e
        papers.keep(file, page.encode())
    return dict(html=file.read_bytes().decode())


def picture(id, url):
    """The file of one picture in a post that was opened. Downloaded once, so the post can be read offline."""
    folder, name = _folder(id), digest(url)[:32]
    if not (folder / "page.html").is_file():
        raise Problem("Open the post first", "not_found")
    if kept := next(folder.glob(name + ".*"), None):
        return kept
    sizes = [file.stat().st_size for file in folder.iterdir() if file.suffix != ".part"]
    if len(sizes) > MOST_PICTURES or sum(sizes) > MOST_BYTES:
        raise Problem("This post has too many pictures")
    try:
        data, suffix = blogs.picture(url)
    except blogs.FAILURES as e:
        raise Problem("This picture could not be downloaded", "post_source") from e
    papers.keep(folder / (name + suffix), data)
    return folder / (name + suffix)


def save_post(id):
    """Keep a post in the library, with the page and pictures that are already here."""
    post = _find(id)
    record = {key: post[key] for key in ("id", "url", "title", "source", "published", "summary", "topics")}
    with papers._store(writing=True) as db:
        db.execute("INSERT INTO posts(id,metadata,saved,revision) VALUES(?,?,?,?) ON CONFLICT(id) DO NOTHING", (id, json.dumps(record), now(), secrets.randbits(48) + 1))


def update_post(id, revision, notes, read):
    return papers.update(id, revision, notes, read, "posts")


def remove_post(id, revision):
    folder = _folder(id)
    if type(revision) is not int:
        raise Problem("Select a saved post")
    with papers._store(writing=True) as db:
        papers._check(db, id, revision, "posts")
        db.execute("DELETE FROM reading_places WHERE kind='post' AND id=?", (id,))
        db.execute("DELETE FROM posts WHERE id=?", (id,))
    shutil.rmtree(folder, ignore_errors=True)
