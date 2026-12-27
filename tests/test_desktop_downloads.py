"""A restored CI cache may be absent, stale or corrupt."""

import hashlib
import io

import pytest

from desktop import runtime

ARCHIVE = b"relocatable CPython"
DIGEST = hashlib.sha256(ARCHIVE).hexdigest()
URL = "https://example.test/python.tar.gz"


def test_runtime_cache_checks_each_archive_before_unpacking(tmp_path, monkeypatch):
    cache = tmp_path / "shared"
    monkeypatch.setenv("BLUEFOLD_PYTHON_CACHE", str(cache))
    requests = []

    def download(request, timeout):
        requests.append(request.full_url)
        return io.BytesIO(ARCHIVE)

    monkeypatch.setattr(runtime.urllib.request, "urlopen", download)
    for attempt in ("cold", "warm", "corrupt"):
        if attempt == "corrupt":
            (cache / (DIGEST + ".tar.gz")).write_bytes(b"corrupt")
        work = tmp_path / attempt
        work.mkdir()
        assert runtime.python_archive(work, URL, DIGEST).read_bytes() == ARCHIVE
        assert len(requests) == (2 if attempt == "corrupt" else 1)
    assert (cache / (DIGEST + ".tar.gz")).read_bytes() == ARCHIVE


@pytest.mark.parametrize("cached", [True, False])
def test_bad_runtime_download_is_never_cached_or_used(tmp_path, monkeypatch, cached):
    cache = tmp_path / "shared"
    monkeypatch.delenv("BLUEFOLD_PYTHON_CACHE", raising=False)
    if cached:
        monkeypatch.setenv("BLUEFOLD_PYTHON_CACHE", str(cache))
    monkeypatch.setattr(runtime.urllib.request, "urlopen", lambda *a, **kw: io.BytesIO(b"invalid"))
    with pytest.raises(SystemExit, match="checksum"):
        runtime.python_archive(tmp_path, URL, DIGEST)
    assert not cache.exists()
