"""Exercise training transfers without an SSH server, network or model."""

import hashlib
import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from bluefold import projects
from bluefold import training_fetch as fetch
from bluefold.engine import Problem

_SHA = "a" * 40
_DATA = b"prompt,response\nquestion,answer\n"
_HUB = dict(kind="hub", repo="org/data", path="data/train set.csv", revision="main")
_SSH = dict(kind="ssh", computer="gpu", host="engineer@lab", path="~/train.jsonl")


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setenv("BLUEFOLD_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(fetch.computers, "every", lambda: {"gpu": {"host": _SSH["host"]}})
    monkeypatch.setattr(fetch.computers, "ssh", lambda *a, **k: pytest.fail("unexpected SSH"))
    monkeypatch.setattr(fetch.http.client, "HTTPSConnection", lambda *a, **k: pytest.fail("unexpected HTTPS"))
    root = tmp_path / "work"
    projects.remember(root)
    return root


@pytest.mark.parametrize("source", [
    {}, dict(_HUB, kind="url"), dict(_HUB, repo="https://host"), dict(_HUB, repo="a/b/c"),
    dict(_HUB, path="../data.csv"), dict(_HUB, path="folder/../train.csv"), dict(_HUB, path="/train.csv"),
    dict(_HUB, path="file:///train.csv"), dict(_HUB, path="file:train.csv"), dict(_HUB, path="data.py"), dict(_HUB, revision="feature"),
    dict(_HUB, token="secret"), dict(_SSH, host="other"), dict(_SSH, path="train.csv"),
    dict(_SSH, computer="unknown"), dict(_SSH, path="/data/\ntrain.csv"), dict(_SSH, path="//server/file.json"),
])
def test_reject_unknown_and_unsafe_targets(project, source):
    with pytest.raises(Problem):
        fetch.training_fetch(project, source, approved=True)
    assert not (project / "uploads").exists()


def test_requires_project_and_explicit_permission(project):
    for approved in (False, "true", 1, None):
        with pytest.raises(Problem, match="approve"):
            fetch.training_fetch(project, _SSH, approved=approved)
        with pytest.raises(Problem, match="approve"):
            fetch.training_hub_files("org/data", approved=approved)
    with pytest.raises(Problem, match="Open"):
        fetch.training_fetch(project.parent, _HUB, approved=True)


@pytest.fixture
def remote(project, monkeypatch):
    if sys.platform == "win32":
        pytest.skip("SSH training requires a POSIX system")
    home = project.parent.resolve()

    def run(host, command, given, seconds, out):
        assert command == "python3 -I -S -" and host == _SSH["host"] and seconds <= 60
        result = subprocess.run([sys.executable, "-I", "-S", "-"], input=given, capture_output=True,
                                cwd=home, env={**os.environ, "HOME": str(home)}, timeout=10)
        if result.returncode:
            raise Problem("private remote details", "tool_failed", detail=result.stderr.decode())
        out.write(result.stdout)

    monkeypatch.setattr(fetch.computers, "ssh", run)
    return home


def test_shell_metacharacters_are_ordinary_filename_characters(project, remote):
    file = remote / "train '$(touch unexpected).csv"
    file.write_bytes(_DATA)
    snapshots = []
    for path in ("~/" + file.name, str(file)):
        result = fetch.training_fetch(project, dict(_SSH, path=path), approved=True)
        dest = Path(result["path"])
        assert result["name"] == file.name and result["size"] == len(_DATA)
        assert dest.is_relative_to(project / "uploads") and dest.read_bytes() == _DATA
        assert dest.stat().st_mode & 0o077 == dest.parent.stat().st_mode & 0o077 == 0
        snapshots.append(dest)
    assert snapshots[0] != snapshots[1]
    assert file.read_bytes() == _DATA and not (remote / "unexpected").exists()


def test_reject_remote_links_pipes_empty_or_oversized_files(project, remote, monkeypatch):
    monkeypatch.setattr(fetch, "_MAX", 10)
    (remote / "file.csv").write_bytes(b"a,b\n")
    (remote / "link.csv").symlink_to("file.csv")
    (remote / "alias").symlink_to(remote, target_is_directory=True)
    (remote / "empty.csv").touch()
    (remote / "big.csv").write_bytes(b"x" * 11)
    os.mkfifo(remote / "pipe.csv")
    for path in ("link.csv", "alias/file.csv", "empty.csv", "big.csv", "pipe.csv", "missing.csv"):
        with pytest.raises(Problem, match="SSH") as failure:
            fetch.training_fetch(project, dict(_SSH, path="~/" + path), approved=True)
        assert failure.value.detail is None and "private" not in str(failure.value)
    assert not (project / "uploads").exists()


def test_reject_ssh_login_banner(project, remote, monkeypatch):
    monkeypatch.setattr(fetch.computers, "ssh", lambda *a, **kw: kw["out"].write(b"Welcome!\n" + _DATA))
    with pytest.raises(Problem, match="extra output"):
        fetch.training_fetch(project, _SSH, approved=True)


class Response(io.BytesIO):
    def __init__(self, data=b"", status=200, **headers):
        super().__init__(data)
        self.status, self.headers = status, headers

    def getheader(self, key):
        return self.headers.get(key)


@pytest.fixture
def network(project, monkeypatch):
    queue, requests = [], []

    class Connection:
        def __init__(self, host, timeout):
            assert 0 < timeout <= 12
            self.host = host

        def request(self, method, path):
            assert method == "GET"
            requests.append((self.host, path))

        def getresponse(self):
            return queue.pop(0)

        def close(self):
            pass

    monkeypatch.setenv("HF_TOKEN", "never-sent")
    monkeypatch.setattr(fetch.http.client, "HTTPSConnection", Connection)
    return queue, requests


def metadata(**changes):
    file = dict(rfilename=_HUB["path"], size=len(_DATA), lfs={"sha256": hashlib.sha256(_DATA).hexdigest()})
    info = dict(id=_HUB["repo"], private=False, gated=False, sha=_SHA,
                siblings=[file, dict(rfilename="script.py"), dict(rfilename="README.md")])
    return Response(json.dumps({**info, **changes}).encode())


def test_hub_lists_and_downloads_pinned_file(project, network):
    queue, requests = network
    queue.extend([metadata(), metadata(), Response(status=302, Location="/api/resolve-cache/datasets/data"),
                  Response(status=302, Location="https://us.aws.cdn.hf.co/file?signature=transient"), Response(_DATA)])
    listing = fetch.training_hub_files("org/data", approved=True)
    assert listing == dict(revision=_SHA, files=[_HUB["path"]], truncated=False)
    result = fetch.training_fetch(project, dict(_HUB, revision=listing["revision"]), approved=True)
    assert result["revision"] == _SHA and result["name"] == "train set.csv"
    assert Path(result["path"]).read_bytes() == _DATA and result["size"] == len(_DATA)
    assert requests == [
        ("huggingface.co", "/api/datasets/org/data/revision/main?blobs=true"),
        ("huggingface.co", f"/api/datasets/org/data/revision/{_SHA}?blobs=true"),
        ("huggingface.co", f"/datasets/org/data/resolve/{_SHA}/data/train%20set.csv"),
        ("huggingface.co", "/api/resolve-cache/datasets/data"),
        ("us.aws.cdn.hf.co", "/file?signature=transient"),
    ]
    assert "signature" not in str(result)


@pytest.mark.parametrize("location", [
    "http://huggingface.co/data", "//example.org/data", "https://huggingface.co@example.org/x",
    "https://user@huggingface.co/x", "https://127.0.0.1/x", "https://huggingface.co:8080/x", "file:///x",
])
def test_revalidate_redirect_destinations(project, network, location):
    queue, requests = network
    queue.extend([metadata(), Response(status=302, Location=location)])
    with pytest.raises(Problem):
        fetch.training_fetch(project, _HUB, approved=True)
    assert len(requests) == 2 and not (project / "uploads").exists()


def test_invalid_metadata_and_transfers_leave_no_partial_copy(project, network):
    queue, _ = network
    for response in [metadata(gated="auto"), metadata(private=True), metadata(id="other/name"),
                     metadata(sha="b" * 40), metadata(siblings=[]), Response(b"not JSON"),
                     metadata(siblings=[dict(rfilename=_HUB["path"], size=fetch._MAX + 1)])]:
        queue.append(response)
        with pytest.raises(Problem):
            fetch.training_fetch(project, dict(_HUB, revision=_SHA), approved=True)
    for content in [b"", b"x", b"x" * len(_DATA), _DATA + b"x"]:
        queue.extend([metadata(), Response(content)])
        with pytest.raises(Problem):
            fetch.training_fetch(project, _HUB, approved=True)
    assert not queue and not (project / "uploads").exists()


@pytest.mark.skipif(sys.platform == "win32", reason="creating a symlink requires Windows privileges")
def test_must_not_follow_project_upload_link(project, network):
    queue, _ = network
    outside = project.parent / "outside"
    outside.mkdir()
    (project / "uploads").symlink_to(outside, target_is_directory=True)
    queue.extend([metadata(), Response(_DATA)])
    with pytest.raises(Problem):
        fetch.training_fetch(project, _HUB, approved=True)
    assert not list(outside.iterdir())
