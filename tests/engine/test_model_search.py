"""Model suggestions have no access to download credentials and never begin a download."""

import io
import json
import urllib.error
import urllib.parse
import urllib.request

import pytest

from bluefold.engine import Problem, api, models


@pytest.fixture(autouse=True)
def public(monkeypatch):
    monkeypatch.delenv("HF_HUB_OFFLINE", raising=False)
    monkeypatch.setenv("HF_ENDPOINT", "https://mirror.example/")
    monkeypatch.setattr(models, "token", lambda: pytest.fail("Public suggestions must not read the login"))
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **kw: pytest.fail("Unexpected Hub request"))


def results(monkeypatch, rows):
    calls = []

    def read(request, timeout):
        url = urllib.parse.urlsplit(request.full_url)
        assert (url.scheme, url.netloc, url.path) == ("https", "mirror.example", "/api/models")
        assert not request.has_header("Authorization") and 0 < timeout <= 5
        calls.append(urllib.parse.parse_qs(url.query))
        return io.BytesIO(json.dumps(rows).encode())

    monkeypatch.setattr(urllib.request, "urlopen", read)
    return calls


def test_typing_a_family_ranks_prefixes_and_limits_the_list(monkeypatch):
    rows = [{"id": "other/my-Qwen"}, {"modelId": "Qwen/Qwen3-0.6B"}, {"id": "qwen/qwen3-0.6b"}]
    calls = results(monkeypatch, rows + [{"id": f"Qwen/Qwen3-{n}B"} for n in range(1, 20)])
    assert api.search_models("  Qwen  ") == ["Qwen/Qwen3-0.6B", *(f"Qwen/Qwen3-{n}B" for n in range(1, 8))]
    assert len(calls) == 1 and calls[0]["search"] == ["Qwen"] and calls[0]["filter"] == ["safetensors"]
    assert int(calls[0]["limit"][0]) <= 50 and calls[0]["sort"] == ["downloads"]
    assert not api.tasks(kind="download")


def test_separated_terms_prefer_the_exact_name_and_respect_the_requested_owner(monkeypatch):
    rows = ["other/Qwen3-0.6B-Base", "other/Qwen_Qwen3-0.6B", "Qwen/Qwen3-0.6B-FP8", "Qwen/Qwen3-0.6B"]
    calls = results(monkeypatch, [{"id": name} for name in rows])
    assert api.search_models("qwen 3 0.6b")[0] == "Qwen/Qwen3-0.6B"
    assert calls[0]["search"] == ["qwen 3 0.6b"]
    assert api.search_models("qwen/qwen3_0.6B") == ["Qwen/Qwen3-0.6B", "Qwen/Qwen3-0.6B-FP8"]


def test_skip_invalid_candidates_and_queries(monkeypatch):
    for query in (None, " ", "a", ".-4", "../model", "/tmp/model", "./model", "https://example.org", "x/y/z", "x" * 201, "qwen&filter=all"):
        assert api.search_models(query) == []
    invalid = ["../model", "a/.", "-a/models", "a/model.", "a--b/x", "a/repos.git", "a/" + "b" * 97, "a/b/c", "a/b?x", "a/b%2fc", 42]
    results(monkeypatch, [None, {}, *({"id": item} for item in invalid)])
    assert api.search_models("model") == []


def test_offline_setting_never_contacts_the_hub(monkeypatch):
    monkeypatch.setenv("HF_HUB_OFFLINE", "yes")
    with pytest.raises(Problem, match="offline") as exc:
        api.search_models("qwen")
    assert exc.value.code == "no_internet"


@pytest.mark.parametrize("problem", [TimeoutError(), urllib.error.HTTPError("", 401, "", {}, None)])
def test_failed_search_does_not_request_a_login(monkeypatch, problem):
    def fail(*args, **kwargs):
        raise problem

    monkeypatch.setattr(urllib.request, "urlopen", fail)
    with pytest.raises(Problem, match="enter the full model ID") as exc:
        api.search_models("qwen")
    assert exc.value.code == "no_internet" and "login" not in str(exc.value)


@pytest.mark.parametrize("rows", [{"error": "unexpected"}, [{"id": "x" * 256_000}]])
def test_invalid_or_oversize_responses_are_not_empty_results(monkeypatch, rows):
    results(monkeypatch, rows)
    with pytest.raises(Problem) as exc:
        api.search_models("qwen")
    assert exc.value.code == "tool_failed"


@pytest.mark.parametrize("term", ["qewn", "qwn", "qween", "qwan"])
def test_family_typos_can_use_a_broader_query(monkeypatch, term):
    calls = []

    def read(query, timeout):
        calls.append(query)
        if len(calls) == 1:
            return [("other/my_" + term, True)]
        return [("Qwen/Qwen3-0.6B", True), ("xyz/NotRelated", False)]

    monkeypatch.setattr(models, "_public_models", read)
    assert "Qwen/Qwen3-0.6B" in api.search_models(term)
    assert len(calls) == 2
    calls.clear()
    assert api.search_models("private/" + term) == []
    assert len(calls) == 1
