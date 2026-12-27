"""Blog posts in the window and in the library. Pages and pictures are written here and nothing asks the network."""

import contextlib
import io
import os
import sqlite3
from collections import OrderedDict
from email.message import Message
from types import SimpleNamespace

import pytest

from bluefold import api, blogs, paper_sources, papers, reading
from bluefold.engine import Problem
from bluefold.engine.files import home

PAGE = "<h1>Agents</h1><p>Text — with a dash.</p>"
PICTURE = "https://pictures.example/a.png"


def post(n):
    return dict(url=f"https://lab.example/{n}", title=f"Agents {n}", source="Lab", published=f"2026-12-{n:02d}", summary="How we run them.", topics=["agents"])


def show(monkeypatch, *posts):
    """Load a list with these posts."""
    monkeypatch.setattr(blogs, "fetch", lambda: (list(posts), []))
    return api.refresh_reading_list()["posts"]


@pytest.fixture(autouse=True)
def site(place, monkeypatch):
    """What the network would answer, and what was asked for."""
    asked = []

    def get(url, allowed, limit):
        asked.append(url)
        headers = Message()
        headers["Content-Type"] = "image/png" if url == PICTURE else "text/html; charset=utf-8"
        return b"\x89PNG" if url == PICTURE else PAGE.encode(), headers

    monkeypatch.setattr(blogs, "SOURCES", (("Lab", "lab.example", ("https://lab.example/feed",), None),))
    monkeypatch.setattr(blogs, "_get", get)
    monkeypatch.setattr(paper_sources, "daily", lambda: [])
    monkeypatch.setattr(papers, "_recent", OrderedDict())
    return asked


def test_read_save_and_remove(monkeypatch, site):
    first, second = show(monkeypatch, post(9), post(3))
    assert api.saved_posts() == [] and not (home() / "research.sqlite3").exists()
    assert api.read_post(first["id"]) == api.read_post(first["id"]) == dict(html=PAGE)
    picture = reading.picture(first["id"], PICTURE)
    assert picture == reading.picture(first["id"], PICTURE) and picture.read_bytes() == b"\x89PNG" and picture.suffix == ".png"
    assert site == [first["url"], PICTURE]  # both once

    api.save_post(first["id"])
    api.save_post(second["id"])
    newer, saved = api.saved_posts()
    assert (saved["title"], saved["notes"], saved["read"], saved["hasPage"], newer["hasPage"], "near" in saved) == ("Agents 9", "", False, True, False, False)
    revision = api.update_post(saved["id"], saved["revision"], "Try this", True)
    api.save_post(saved["id"])  # a second time changes nothing
    assert api.saved_posts()[1] == dict(saved, revision=revision, notes="Try this", read=True)
    for change in (lambda: api.update_post(saved["id"], saved["revision"], "Older window", False), lambda: api.remove_post(saved["id"], saved["revision"])):
        with pytest.raises(Problem) as stale:
            change()
        assert stale.value.code == "changed" and "This post" in str(stale.value)

    # A saved post stays when the list moves on, with its page and pictures.
    show(monkeypatch, post(20))
    assert api.read_post(saved["id"]) == dict(html=PAGE) and len(site) == 2
    api.remove_post(saved["id"], revision)
    assert not (home() / "posts" / saved["id"]).exists() and [row["title"] for row in api.saved_posts()] == ["Agents 3"]
    with pytest.raises(Problem) as gone:
        api.read_post(saved["id"])
    assert gone.value.code == "not_found"


def test_new_entries_are_compared_with_saved_posts(monkeypatch):
    cats = dict(post(1), title="Dancing with cats", summary="A story.", topics=[])
    first, *_ = show(monkeypatch, post(9), post(3), cats)
    assert [row["near"] for row in api.reading_list()["posts"]] == [None] * 3
    api.save_post(first["id"])
    _, other, far = api.reading_list()["posts"]
    assert other["near"]["title"] == "Agents 9" and far["near"] is None


@pytest.mark.parametrize("id", [None, 7, "", "../secret", "A" * 32, "a" * 31, "a" * 32])
def test_only_posts_from_the_list_or_the_library(monkeypatch, site, id):
    show(monkeypatch, post(9))
    for ask in (api.read_post, api.save_post, lambda id: reading.picture(id, PICTURE)):
        with pytest.raises(Problem) as unknown:
            ask(id)
        assert unknown.value.code == "not_found"
    with pytest.raises(Problem):
        api.remove_post(id, 1)
    assert site == [] and api.saved_posts() == []


def test_a_page_comes_from_the_site_of_its_blog_only(monkeypatch):
    asked = []

    def open_(request, timeout):
        asked.append(request)
        answer = io.BytesIO(PAGE.encode("latin-1", "replace"))
        answer.headers = Message()
        answer.headers["Content-Type"] = kind
        return answer

    def build(handler):
        assert all(handler.allowed(url) for url in ("https://lab.example/new", "https://www.lab.example/"))
        assert not any(handler.allowed(url) for url in ("http://lab.example/", "https://other.example/", "https://notlab.example/", "https://lab.example.evil/", "https://lab.example@evil.example/"))
        assert handler.redirect_request(None, None, 302, "", {}, "https://other.example/") is None
        return SimpleNamespace(open=open_)

    monkeypatch.undo()
    monkeypatch.setattr(blogs, "SOURCES", (("Lab", "lab.example", ("https://lab.example/feed",), None),))
    monkeypatch.setattr(blogs.urllib.request, "build_opener", build)
    kind = "text/html; charset=latin-1"
    assert blogs.page("https://lab.example/1", "Lab").startswith("<h1>Agents</h1>")
    kind = "application/pdf"
    with pytest.raises(ValueError, match="Not a page"):
        blogs.page("https://lab.example/1", "Lab")
    for url in ("https://other.example/1", "http://lab.example/1", "file:///etc/passwd"):
        with pytest.raises(ValueError, match="Not an address"):
            blogs.page(url, "Lab")
    assert len(asked) == 2 and not any(request.has_header("Cookie") or request.has_header("Referer") for request in asked)


@pytest.mark.parametrize("url, kind, fails", [(PICTURE, "image/png", False), (PICTURE, "image/svg+xml; charset=utf-8", False), (PICTURE, "text/html", True), (PICTURE, "", True), ("http://pictures.example/a.png", "image/png", True), ("file:///etc/passwd", "image/png", True)])
def test_a_picture_is_a_picture(monkeypatch, url, kind, fails):
    def get(url, allowed, limit):
        assert allowed("https://other.example/") and not allowed("http://other.example/") and limit == blogs.MAX_PICTURE
        headers = Message()
        headers["Content-Type"] = kind
        return b"data", headers

    monkeypatch.setattr(blogs, "_get", get)
    if fails:
        with pytest.raises(blogs.FAILURES):
            blogs.picture(url)
    else:
        assert blogs.picture(url)[0] == b"data"


def test_a_source_that_fails(monkeypatch):
    (row,) = show(monkeypatch, post(9))
    api.read_post(row["id"])
    monkeypatch.setattr(blogs, "_get", lambda *_: (_ for _ in ()).throw(TimeoutError()))
    with pytest.raises(Problem) as picture:
        reading.picture(row["id"], PICTURE)
    for limit in ("MOST_PICTURES", "MOST_BYTES"):
        with monkeypatch.context() as patch, pytest.raises(Problem, match="too many"):
            patch.setattr(reading, limit, 0)
            reading.picture(row["id"], PICTURE)
    (home() / "posts" / row["id"] / "page.html").unlink()
    with pytest.raises(Problem) as page:
        api.read_post(row["id"])
    assert picture.value.code == page.value.code == "post_source" and str(page.value).startswith("Lab did not send this post")
    assert not list((home() / "posts" / row["id"]).iterdir())


def test_the_files_of_a_post_that_was_not_saved_go_after_a_day(monkeypatch):
    old, kept, fresh = rows = show(monkeypatch, post(9), post(8), post(7))
    for row in rows:
        api.read_post(row["id"])
    api.save_post(kept["id"])
    for row in (old, kept):
        os.utime(home() / "posts" / row["id"], (0, 0))
    show(monkeypatch, *map(post, (9, 8, 7)))
    assert {folder.name for folder in (home() / "posts").iterdir()} == {kept["id"], fresh["id"]}


def test_a_library_of_an_earlier_version(monkeypatch):
    (row,) = show(monkeypatch, post(9))
    api.save_post(row["id"])
    with contextlib.closing(sqlite3.connect(home() / "research.sqlite3")) as db, db:
        db.execute("DROP TABLE posts")
    assert api.saved_posts() == [] and api.reading_list()["posts"][0]["near"] is None
    api.save_post(row["id"])
    assert len(api.saved_posts()) == 1
