"""Copy one approved training file into a private snapshot. No dataset loaders run here."""

import hashlib
import http.client
import json
import os
import re
import secrets
import tempfile
import time
from contextlib import suppress
from pathlib import Path, PurePosixPath
from urllib.parse import quote, urljoin, urlsplit

from . import computers, platforms, projects
from .engine import Problem
from .engine.api import call
from .session_discovery import _directory

_MAX = 64 * 1024 * 1024
_SUFFIXES = {".json", ".jsonl", ".ndjson", ".csv", ".tsv", ".parquet"}
_HUB = "https://huggingface.co"
_HOSTS = {
    "huggingface.co", "cdn-lfs.huggingface.co", "cdn-lfs.hf.co", "cdn-lfs-us-1.hf.co",
    "cdn-lfs-eu-1.hf.co", "cas-bridge.xethub.hf.co", "us.aws.cdn.hf.co", "eu.aws.cdn.hf.co",
}
_SHA = re.compile("[0-9a-f]{40}")


def _approve(approved):
    if approved is not True:
        raise Problem("Review and approve the source first.", "needs_permission")


def _supported(path, ssh=False):
    if not isinstance(path, str) or not path.isprintable() or len(path) > 2048 or "\\" in path:
        return False
    if ssh:
        if not path.startswith(("/", "~/")):
            return False
        path = path.split("/", 1)[1]
    elif re.match(r"[a-zA-Z][a-zA-Z0-9+.-]*:", path):
        return False
    if path.startswith("~/") or any(part in {"", ".", ".."} for part in path.split("/")):
        return False
    return PurePosixPath(path).suffix.lower() in _SUFFIXES


# Only a fixed command reaches the remote shell. Pass the path as hex on stdin.
_REMOTE = """
import os, signal, stat, sys
signal.alarm(45)
path = os.path.expanduser(bytes.fromhex(encoded).decode("utf-8"))
if not path.startswith("/"):
    sys.exit(1)
parts = path[1:].split("/")
folder = os.open("/", os.O_RDONLY | os.O_DIRECTORY)
for part in parts[:-1]:
    child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=folder)
    os.close(folder)
    folder = child
name = parts[-1]

def identity(info):
    if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= limit:
        sys.exit(1)
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns

expected = identity(os.stat(name, dir_fd=folder, follow_symlinks=False))
fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
with os.fdopen(fd, "rb") as stream:
    if identity(os.fstat(fd)) != expected:
        sys.exit(1)
    content = stream.read(expected[2] + 1)
    if len(content) != expected[2] or identity(os.fstat(fd)) != expected:
        sys.exit(1)
if identity(os.stat(name, dir_fd=folder, follow_symlinks=False)) != expected:
    sys.exit(1)
sys.stdout.buffer.write(len(content).to_bytes(8, "big"))
sys.stdout.buffer.write(content)
"""


def _ssh(computer, host, path):
    platforms.require_training()
    if not isinstance(computer, str) or not re.fullmatch(r"[A-Za-z0-9][\w.-]{0,40}", computer):
        raise Problem("Select a saved computer.")
    if not isinstance(host, str) or not computers.HOST.fullmatch(host) or computers.known(computer)["host"] != host:
        raise Problem("The SSH address changed. Select the computer again.", "needs_permission")
    script = f'encoded = "{path.encode().hex()}"\nlimit = {_MAX}\n' + _REMOTE
    try:
        with tempfile.TemporaryFile() as output:
            computers.ssh(host, "python3 -I -S -", given=script.encode(), seconds=60, out=output)
            output.seek(0)
            reply = output.read(_MAX + 9)
    except Problem as exc:
        raise Problem("Check the SSH connection, Python 3 and the file. Choose a regular file up to 64 MiB without symbolic links.", exc.code) from None
    if not 8 < len(reply) <= _MAX + 8 or int.from_bytes(reply[:8], "big") != len(reply) - 8:
        raise Problem("The SSH transfer was incomplete or contained extra output.", "tool_failed")
    return reply[8:]


def _get(url, limit, deadline, *, redirects=0):
    """No ambient credentials or automatic redirects. Validate every HTTPS destination."""
    try:
        for attempt in range(redirects + 1):
            parts = urlsplit(url)
            if parts.scheme != "https" or parts.netloc not in _HOSTS or parts.fragment or "\\" in url:
                raise Problem("Hugging Face redirected to an unsupported address.")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError
            conn = http.client.HTTPSConnection(parts.netloc, timeout=min(remaining, 12))
            try:
                conn.request("GET", parts.path + ("?" + parts.query if parts.query else ""))
                response = conn.getresponse()
                if response.status in (301, 302, 303, 307, 308) and attempt < redirects and response.getheader("Location"):
                    url = urljoin(url, response.getheader("Location"))
                    continue
                if response.status != 200:
                    raise Problem("Check the public dataset, revision and file path on Hugging Face.", "not_found")
                size = response.getheader("Content-Length")
                if size and not 0 < int(size) <= limit:
                    raise Problem("The Hugging Face response is empty or too large.")
                data = bytearray()
                while chunk := response.read1(min(limit + 1 - len(data), 128 * 1024)):
                    if time.monotonic() > deadline:
                        raise TimeoutError
                    data.extend(chunk)
                    if len(data) > limit:
                        raise Problem("The Hugging Face response is too large.")
                if not data or size and len(data) != int(size):
                    raise Problem("The Hugging Face transfer was incomplete.", "tool_failed")
                return data
            finally:
                conn.close()
    except (http.client.HTTPException, OSError, ValueError):
        raise Problem("Could not download from Hugging Face. Check your connection and try again.", "no_internet") from None


def _info(repo, revision, deadline):
    if (not isinstance(repo, str) or not 1 <= len(repo) <= 192 or ".." in repo or repo.count("/") > 1
            or not all(re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,95}", part) for part in repo.split("/"))):
        raise Problem("Enter a Hugging Face dataset ID, such as org/dataset.")
    if not isinstance(revision, str) or not (revision == "main" or _SHA.fullmatch(revision)):
        raise Problem("Choose main or a full 40-character commit hash.")
    raw = _get(f"{_HUB}/api/datasets/{repo}/revision/{revision}?blobs=true", 4 * 1024 * 1024, deadline)
    try:
        info = json.loads(raw)
        sha = info["sha"]
        if info["id"] != repo or info["private"] or info.get("gated"):
            raise Problem("Choose a public, ungated dataset and check the capitalization of the dataset ID.")
        if not _SHA.fullmatch(sha) or revision not in ("main", sha):
            raise Problem("The dataset revision did not match. Review the source again.")
        files = {f["rfilename"]: f for f in info["siblings"] if _supported(f["rfilename"])}
        return sha, files
    except (ValueError, TypeError, KeyError, RecursionError):
        raise Problem("Could not read the Hugging Face dataset metadata.", "tool_failed") from None


@call
def training_hub_files(repo, revision="main", approved=False):
    """List at most 500 supported data files, with the exact commit to use for import."""
    _approve(approved)
    sha, files = _info(repo, revision, time.monotonic() + 30)
    return dict(revision=sha, files=sorted(files)[:500], truncated=len(files) > 500)


def _hub(repo, revision, path):
    deadline = time.monotonic() + 60
    sha, files = _info(repo, revision, deadline)
    if path not in files:
        raise Problem("This file is missing at the selected revision.", "not_found")
    size = files[path].get("size")
    if type(size) is not int or not 0 < size <= _MAX:
        raise Problem("Choose a nonempty file up to 64 MiB with a known size.")
    data = _get(f"{_HUB}/datasets/{repo}/resolve/{sha}/{quote(path)}", size, deadline, redirects=4)
    lfs = files[path].get("lfs")
    if len(data) != size or lfs is not None and (not isinstance(lfs, dict) or lfs.get("sha256") != hashlib.sha256(data).hexdigest()):
        raise Problem("The downloaded file does not match the dataset metadata.", "tool_failed")
    return data, sha


def _save(root, suffix, data):
    """A random subfolder keeps snapshots separate even when two sources share a name."""
    folder = "snapshot-" + secrets.token_hex(12)
    name = "dataset" + suffix
    with _directory(root, ()) as parent:
        with suppress(FileExistsError):
            if isinstance(parent, int):
                os.mkdir("uploads", mode=0o700, dir_fd=parent)
            else:
                (parent / "uploads").mkdir()
    with _directory(root, ("uploads",)) as uploads:
        if isinstance(uploads, int):
            os.mkdir(folder, mode=0o700, dir_fd=uploads)
        else:
            (uploads / folder).mkdir()
        try:
            with _directory(root, ("uploads", folder)) as dest:
                fd = dest if isinstance(dest, int) else None
                file = name if fd is not None else dest / name
                handle = os.open(file, os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0), 0o600, dir_fd=fd)
                try:
                    with os.fdopen(handle, "wb") as output:
                        output.write(data)
                except OSError:
                    os.unlink(file, dir_fd=fd)
                    raise
        except OSError:
            with suppress(OSError):
                if isinstance(uploads, int):
                    os.rmdir(folder, dir_fd=uploads)
                else:
                    (uploads / folder).rmdir()
            raise
    return root / "uploads" / folder / name


@call
def training_fetch(project, source, approved=False):
    """Copy only the reviewed source into an open project, leaving the original intact."""
    _approve(approved)
    if not isinstance(project, (str, Path)) or str(project) not in projects.known():
        raise Problem("Open the destination project first.", "not_found")
    root = Path(project)
    if not root.is_absolute() or root.is_symlink() or not root.is_dir():
        raise Problem("Choose an existing project folder without a symbolic link.")
    if not isinstance(source, dict) or source.get("kind") not in ("hub", "ssh"):
        raise Problem("Select a saved computer or a public Hugging Face dataset.")
    ssh = source["kind"] == "ssh"
    expected = {"kind", "computer", "host", "path"} if ssh else {"kind", "repo", "revision", "path"}
    if set(source) != expected:
        raise Problem("Review the computer or dataset, revision and exact file path.")
    path = source["path"]
    if not _supported(path, ssh):
        raise Problem("Choose one JSONL, NDJSON, JSON, CSV, TSV or Parquet file using the required path format.")
    result = dict(name=path.split("/")[-1])
    if ssh:
        data = _ssh(source["computer"], source["host"], path)
    else:
        data, result["revision"] = _hub(source["repo"], source["revision"], path)
    file = _save(root, PurePosixPath(path).suffix.lower(), data)
    return dict(result, path=str(file), size=len(data))
