"""Read-only discovery of native agent sessions. No paths or raw records cross the API."""

import hashlib
import io
import os
import re
import stat
from contextlib import ExitStack, contextmanager
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath, PureWindowsPath

from . import platforms
from .engine import Problem
from .session_reader import read_session, session_project

_LIMIT = 100
_ENTRIES = 10_000
_PREFIX = 128 * 1024
_MAX_BYTES = 64 * 1024 * 1024
_MAX_LINE = 4 * 1024 * 1024
_CHANGED = "A selected session changed or is no longer available. Refresh the list and select it again."
_LAYOUT = {
    "codex": ("CODEX_HOME", ".codex", "sessions", (r"[0-9]{4}", r"[0-9]{2}", r"[0-9]{2}", r"rollout-[a-zA-Z0-9_-]+\.jsonl")),
    "claude": ("CLAUDE_CONFIG_DIR", ".claude", "projects", (r"[^.].*", r"(?!agent-)[a-zA-Z0-9_-]+\.jsonl")),
}


def _hash(*fields):
    return hashlib.sha256(repr(fields).encode("utf-8", "surrogatepass")).hexdigest()


def _linked(info):
    return stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT


@contextmanager
def _directory(root, parts):
    """Pin each directory on POSIX. On Windows reject junctions as well as symlinks."""
    path = Path()
    parent = None
    with ExitStack() as stack:
        for component in (root, *parts):
            if os.name == "nt":
                path = path / component
                info = path.lstat()
                if _linked(info) or not stat.S_ISDIR(info.st_mode):
                    raise OSError
            else:
                parent = os.open(component, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
                stack.callback(os.close, parent)
        yield parent if parent is not None else path


def _identity(info):
    if not stat.S_ISREG(info.st_mode) or _linked(info) or info.st_nlink != 1 or not 0 < info.st_size <= _MAX_BYTES:
        raise OSError
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


@contextmanager
def _snapshot(root, parts, info):
    """Reopen without trusting prior directory entries. Reject replacements or writes during a read."""
    expected = _identity(info)
    with _directory(root, parts[:-1]) as folder:
        fd = folder if isinstance(folder, int) else None
        name = parts[-1] if fd is not None else folder / parts[-1]
        flags = getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0)

        def check():
            if _identity(os.stat(name, dir_fd=fd, follow_symlinks=False)) != expected:
                raise OSError

        check()
        with open(name, "rb", opener=lambda name, mode: os.open(name, mode | flags, dir_fd=fd)) as source:
            handle = os.fstat(source.fileno())
            opened = _identity(handle)
            # Windows path stat can report creation time as ctime while the
            # handle reports change time. Compare each ctime with its own API.
            if platforms.WINDOWS:
                same = (opened[:-1] == expected[:-1] and
                        getattr(handle, "st_birthtime_ns", None) == getattr(info, "st_birthtime_ns", None))
            else:
                same = opened == expected
            if not same:
                raise OSError
            yield source
            if _identity(os.fstat(source.fileno())) != opened:
                raise OSError
        check()


def _candidates(provider):
    if not isinstance(provider, str) or provider not in _LAYOUT:
        raise Problem("Choose Codex or Claude Code.")
    env, default, directory, patterns = _LAYOUT[provider]
    root = Path(os.environ[env]) if os.getenv(env) else Path.home() / default
    if not root.is_absolute() or ".." in root.parts or str(root).startswith(("//", "\\\\")):
        raise Problem("Choose an absolute local agent configuration folder.")
    files = []
    skipped = scanned = 0

    def visit(parts, patterns):
        nonlocal scanned, skipped
        children = []
        try:
            with _directory(root, parts) as folder, os.scandir(folder) as entries:
                for entry in entries:
                    scanned += 1
                    if scanned > _ENTRIES:
                        break
                    if not re.fullmatch(patterns[0], entry.name):
                        continue
                    item = (*parts, entry.name)
                    if len(patterns) > 1:
                        children.append(item)
                        continue
                    try:
                        info = Path(entry.path).lstat() if os.name == "nt" else entry.stat(follow_symlinks=False)
                        _identity(info)
                        files.append((item, info))
                    except OSError:
                        skipped += 1
        except FileNotFoundError:
            return
        except OSError:
            skipped += 1
            return
        for child in sorted(children, reverse=True):
            if scanned > _ENTRIES:
                break
            visit(child, patterns[1:])

    visit((directory,), patterns)
    files.sort(key=lambda item: (item[1].st_mtime_ns, item[0]), reverse=True)
    return root, files[:_LIMIT], scanned > _ENTRIES or len(files) > _LIMIT, skipped


def _project(provider, cwd, parts):
    if cwd:
        path = PurePosixPath(cwd) if cwd.startswith("/") else PureWindowsPath(cwd)
        if (path.is_absolute() and path.name not in ("", ".", "..") and "\\" not in path.name
                and path.name.isprintable() and len(path.name) <= 80):
            return path.name, _hash(provider, "cwd", str(path))
    # Claude has a per-project folder. Codex stores unrelated sessions in each date folder.
    return "Unknown project", _hash(provider, "unknown", parts[:-1] if provider == "claude" else parts)


def _locator(provider, parts, info):
    # Filter by a one-way snapshot locator before reopening anything for preview or import.
    return _hash(provider, parts, _identity(info))[:24]


def _metadata(provider, parts, info, source):
    prefix = source.read(_PREFIX)
    locator = _locator(provider, parts, info)
    key = locator + _hash(locator, hashlib.sha256(prefix).digest())[:40]
    if info.st_size > len(prefix):
        prefix = prefix[:prefix.rfind(b"\n") + 1]
    project, group = _project(provider, session_project(provider, io.BytesIO(prefix)), parts)
    modified = datetime.fromtimestamp(info.st_mtime, UTC).isoformat(timespec="seconds")
    return dict(id=key, project=project, group=group, modified=modified, size=info.st_size)


def discover(provider: str) -> dict:
    """Read only a bounded prefix of recent session files under the selected provider."""
    root, files, truncated, skipped = _candidates(provider)
    sessions = []
    for parts, info in files:
        try:
            with _snapshot(root, parts, info) as source:
                item = _metadata(provider, parts, info, source)
            sessions.append(item)
        except (OSError, ValueError, OverflowError, Problem):
            skipped += 1
    return dict(sessions=sessions, truncated=truncated, skipped=skipped)


def _lines(source, size):
    while size:
        row = source.readline(min(size, _MAX_LINE + 1))
        if not row:
            raise OSError
        if len(row) > _MAX_LINE:
            raise Problem("A session record exceeds 4 MiB. Choose a shorter session.")
        size -= len(row)
        yield row


def load_sessions(provider: str, sessions: list[str]) -> list[tuple[dict, dict]]:
    """Resolve all opaque IDs in one scan. Parse only matching snapshots, in caller order."""
    if (not isinstance(sessions, list) or not 1 <= len(sessions) <= 12
            or not all(isinstance(s, str) and re.fullmatch("[a-f0-9]{64}", s) for s in sessions)
            or len(set(sessions)) != len(sessions)):
        raise Problem("Select 1 to 12 different sessions from the list.")
    root, files, _, _ = _candidates(provider)
    results = {}
    remaining = _MAX_BYTES
    wanted = {s[:24] for s in sessions}
    for parts, info in files:
        if _locator(provider, parts, info) not in wanted:
            continue
        try:
            with _snapshot(root, parts, info) as source:
                item = _metadata(provider, parts, info, source)
                if item["id"] not in sessions:
                    continue
                remaining -= info.st_size
                if remaining < 0:
                    raise Problem("Select sessions totaling at most 64 MiB.")
                source.seek(0)
                trace = read_session(provider, _lines(source, info.st_size))
        except (OSError, OverflowError, ValueError):
            continue
        results[item["id"]] = item, trace
        if len(results) == len(sessions):
            break
    if len(results) != len(sessions):
        raise Problem(_CHANGED, "changed")
    return [results[s] for s in sessions]


def load_session(provider: str, session: str) -> dict:
    return load_sessions(provider, [session])[0][1]
