"""A simulated Zotero desktop API. No real library or network access."""

import json

import pytest

from bluefold import api, zotero
from bluefold.engine import Problem


@pytest.fixture(autouse=True)
def desktop(monkeypatch):
    class Fake:
        status, body, total = 200, [], "0"
        requests = []
        closed = 0

        def __init__(self, host, port, timeout):
            assert (host, port, timeout) == ("127.0.0.1", 23119, 5)

        def request(self, method, path, headers):
            assert method == "GET" and headers == {"Accept": "application/json", "Zotero-API-Version": "3"}
            self.requests.append(path)

        def getresponse(self):
            return self

        def getheader(self, name, default):
            assert name == "Total-Results"
            return self.total

        def read(self, size):
            assert size == 2 * 1024 * 1024 + 1
            return json.dumps(self.body).encode()[:size]

        def close(self):
            Fake.closed += 1

    monkeypatch.setattr(zotero.http.client, "HTTPConnection", Fake)
    return Fake


def test_zotero_requires_approval_and_safe_selection(desktop):
    for kwargs in ({}, {"approved": 1}, {"approved": "yes"}, {"approved": True, "start": -1},
                   {"approved": True, "start": True}, {"approved": True, "collection": "../../remote"}):
        with pytest.raises(Problem):
            api.zotero_library(**kwargs)
    assert not desktop.requests


def test_zotero_collection_pages_and_only_supported_identifiers(desktop):
    desktop.total = "3"
    desktop.body = [{"key": "ABCD1234", "data": {"name": "Inference", "private": "PRIVATE"}}]
    assert api.zotero_library(approved=True) == dict(items=[dict(key="ABCD1234", label="Inference")], omitted=0, next=1)
    desktop.body = [{"data": row} for row in [
        {"title": "A", "url": "https://arxiv.org/abs/2203.11171v4", "note": "PRIVATE", "DOI": "10.48550/arXiv.2203.11171"},
        {"title": "B", "archiveID": "arXiv:1706.03762", "abstractNote": "PRIVATE"},
        {"title": "C", "DOI": "10.48550/arXiv.2406.12045"},
        {"title": "Duplicate", "archiveID": "1706.03762"},
        {"itemType": "attachment", "title": "PRIVATE", "url": "https://arxiv.org/abs/2407.01502"},
        {"title": "PRIVATE", "url": "https://example.org/abs/2203.11171"},
        {"title": "Conflict", "archiveID": "1706.03762", "url": "https://arxiv.org/abs/2203.11171"},
    ]]
    page = api.zotero_library("ABCD1234", start=50, approved=True)
    assert page == dict(items=[dict(key="2203.11171v4", label="A"), dict(key="1706.03762", label="B"),
                               dict(key="2406.12045", label="C")], omitted=4, next=None)
    assert desktop.requests == ["/api/users/0/collections?start=0&limit=50",
                                "/api/users/0/collections/ABCD1234/items/top?start=50&limit=50"]
    assert desktop.closed == 2 and "PRIVATE" not in json.dumps(page)


@pytest.mark.parametrize("status,body", [(403, []), (302, []), (200, {}), (200, [1] * 51), (200, ["PRIVATE" * 300000])])
def test_unknown_pages_redirects_and_oversized_responses_are_refused(desktop, status, body):
    desktop.status, desktop.body = status, body
    with pytest.raises(Problem) as error:
        api.zotero_library(approved=True)
    assert desktop.closed == 1 and len(desktop.requests) == 1 and "PRIVATE" not in str(error.value)
