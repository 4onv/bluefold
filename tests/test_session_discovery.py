"""All session paths are artificial. No developer login or home directory is consulted."""

import json
import os
import re
from contextlib import contextmanager

import pytest

from bluefold import session_discovery as discovery
from bluefold.engine import Problem


@pytest.fixture(autouse=True)
def home(monkeypatch, tmp_path):
    for variable in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(variable, str(tmp_path))
    for variable in ("CODEX_HOME", "CLAUDE_CONFIG_DIR"):
        monkeypatch.delenv(variable, raising=False)
    return tmp_path


def _file(root, provider, number=1, cwd="/private/team/product"):
    if provider == "codex":
        file = root / "sessions/2026/12/21" / f"rollout-2026-12-21T09-01-00-{number}.jsonl"
        rows = [
            {"type": "session_meta", "payload": {"id": f"private-{number}", "cwd": cwd}},
            {"type": "event_msg", "payload": {"type": "task_started"}},
            {"type": "event_msg", "payload": {"type": "task_complete", "last_agent_message": "private answer"}},
        ]
    else:
        file = root / "projects/-private-team-product" / f"135a01f7-60cd-4089-856f-{number:012d}.jsonl"
        rows = [
            {"type": "user", "sessionId": "private-id", "cwd": cwd, "message": {"role": "user", "content": "private question"}},
            {"type": "assistant", "sessionId": "private-id", "cwd": cwd, "message": {"role": "assistant", "id": "private-message",
             "content": [{"type": "text", "text": "private answer"}], "stop_reason": "end_turn"}},
        ]
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(b"".join(json.dumps(row).encode() + b"\n" for row in rows))
    os.utime(file, (1704067200 + number, 1704067200 + number))
    return file


@pytest.mark.parametrize("provider,env", [("codex", "CODEX_HOME"), ("claude", "CLAUDE_CONFIG_DIR")])
def test_default_and_override_paths_read_only_metadata_and_explicit_load(home, provider, env, monkeypatch):
    assert discovery.discover(provider) == dict(sessions=[], skipped=0, truncated=False)
    root = home / ("." + provider)
    assert not root.exists()
    _file(root, provider)
    assert discovery.discover(provider)["sessions"][0]["project"] == "product"
    custom = home / "private override"
    monkeypatch.setenv(env, str(custom))
    log = _file(custom, provider, cwd=r"C:\private\Repo")
    before = log.read_bytes()
    result = discovery.discover(provider)
    assert result == discovery.discover(provider)
    item, = result["sessions"]
    assert set(item) == {"id", "group", "modified", "size", "project"}
    assert item["project"] == "Repo" and item["size"] == len(before)
    assert item["modified"] == "2024-01-01T00:00:01+00:00"
    assert all(re.fullmatch("[0-9a-f]{64}", item[k]) for k in ("id", "group"))
    trace = discovery.load_session(provider, item["id"])
    assert trace["status"] == "ok"
    assert "private" not in json.dumps([result, trace])
    assert log.read_bytes() == before and list(log.parent.iterdir()) == [log]


def test_order_grouping_and_no_implicit_load(home, monkeypatch):
    root = home / ".codex"
    for i, cwd in enumerate(("/a/repo", "/b/repo", "/a/repo/", None, None), 1):
        _file(root, "codex", i, cwd)
    real = discovery.read_session
    calls = []

    def load(provider, lines):
        calls.append(provider)
        return real(provider, lines)

    monkeypatch.setattr(discovery, "read_session", load)
    items = discovery.discover("codex")["sessions"]
    assert calls == []
    assert [item["project"] for item in items] == ["Unknown project"] * 2 + ["repo"] * 3
    assert items[0]["group"] != items[1]["group"]
    assert items[2]["group"] == items[4]["group"] != items[3]["group"]
    chosen = [items[4], items[2]]
    pairs = discovery.load_sessions("codex", [item["id"] for item in chosen])
    assert [item for item, _ in pairs] == chosen and calls == ["codex", "codex"]


@pytest.mark.parametrize("provider", ["../codex", "unknown", "/tmp", None, [], {}])
def test_bad_provider(provider):
    with pytest.raises(Problem):
        discovery.discover(provider)


@pytest.mark.parametrize("sessions", [[], None, [123], ["../private"], ["a" * 64] * 2, [f"{n:064x}" for n in range(13)]])
def test_selection_is_bounded_and_opaque(sessions):
    with pytest.raises(Problem) as error:
        discovery.load_sessions("codex", sessions)
    assert "private" not in str(error.value)


def test_snapshot_changed_replaced_deleted_or_wrong_source(home):
    log = _file(home / ".codex", "codex")
    _file(home / ".claude", "claude")
    before = log.stat()

    def key():
        return discovery.discover("codex")["sessions"][0]["id"]

    original = key()
    with pytest.raises(Problem, match="changed"):
        discovery.load_session("claude", original)
    log.write_bytes(log.read_bytes().replace(b"private answer", b"another answer"))
    os.utime(log, ns=(before.st_atime_ns, before.st_mtime_ns))
    assert log.stat().st_size == before.st_size
    with pytest.raises(Problem, match="changed"):
        discovery.load_session("codex", original)
    changed = key()
    sibling = log.with_suffix(".tmp")
    sibling.write_bytes(log.read_bytes())
    os.utime(sibling, ns=(before.st_atime_ns, before.st_mtime_ns))
    sibling.replace(log)
    with pytest.raises(Problem, match="changed"):
        discovery.load_session("codex", changed)
    latest = key()
    log.unlink()
    with pytest.raises(Problem, match="changed"):
        discovery.load_session("codex", latest)


def test_log_still_growing_during_parse_is_rejected(home, monkeypatch):
    log = _file(home / ".codex", "codex")
    session = discovery.discover("codex")["sessions"][0]["id"]
    real = discovery.read_session

    def append(provider, lines):
        parsed = real(provider, lines)
        with log.open("ab") as file:
            file.write(b"{}\n")
        return parsed

    monkeypatch.setattr(discovery, "read_session", append)
    with pytest.raises(Problem, match="changed"):
        discovery.load_session("codex", session)


def test_unselected_unreadable_file_does_not_break_batch(home, monkeypatch):
    logs = [_file(home / ".codex", "codex", i) for i in range(3)]
    first, _, third = discovery.discover("codex")["sessions"]
    original = discovery._snapshot
    opened = []

    @contextmanager
    def unreadable(root, parts, info):
        opened.append(parts[-1])
        if parts[-1] == logs[1].name:
            raise PermissionError("private name")
        with original(root, parts, info) as source:
            yield source

    monkeypatch.setattr(discovery, "_snapshot", unreadable)
    assert discovery.discover("codex")["skipped"] == 1
    opened.clear()
    assert [row for row, _ in discovery.load_sessions("codex", [first["id"], third["id"]])] == [first, third]
    assert opened == [logs[2].name, logs[0].name]


def test_excludes_unrelated_files_and_nested_subagents(home):
    log = _file(home / ".claude", "claude")
    for name in ("agent-a.jsonl", "session.json", "nested/subagents/agent-a.jsonl", ".hidden.jsonl"):
        file = log.parent / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(log.read_bytes())
    assert len(discovery.discover("claude")["sessions"]) == 1
    codex = _file(home / ".codex", "codex")
    for file in (codex.parent / "history.jsonl", codex.parent.parent / codex.name, codex.with_suffix(".jsonl.zst")):
        file.write_bytes(codex.read_bytes())
    assert len(discovery.discover("codex")["sessions"]) == 1


@pytest.mark.skipif(os.name == "nt", reason="POSIX filesystem fixtures")
def test_rejects_links_pipes_and_linked_directories(home, monkeypatch):
    root = home / ".codex"
    log = _file(root, "codex")
    secret = home / "private"
    secret.write_bytes(log.read_bytes())
    log.unlink()
    log.symlink_to(secret)
    (log.parent / "rollout-linked.jsonl").hardlink_to(secret)
    os.mkfifo(log.parent / "rollout-pipe.jsonl")
    assert discovery.discover("codex") == dict(sessions=[], truncated=False, skipped=3)
    other = _file(home / "outside", "codex")
    (root / "sessions/2025").symlink_to(other.parents[2], target_is_directory=True)
    assert not discovery.discover("codex")["sessions"]
    alias = home / "alias"
    alias.symlink_to(home / "outside", target_is_directory=True)
    monkeypatch.setenv("CODEX_HOME", str(alias))
    assert not discovery.discover("codex")["sessions"]


def test_size_metadata_and_scan_bounds(home, monkeypatch):
    for i in range(4):
        _file(home / ".codex", "codex", i)
    monkeypatch.setattr(discovery, "_LIMIT", 2)
    monkeypatch.setattr(discovery, "_PREFIX", 20)
    result = discovery.discover("codex")
    assert result["truncated"] and len(result["sessions"]) == 2
    assert all(item["project"] == "Unknown project" for item in result["sessions"])
    assert result["sessions"][0]["modified"].endswith("03+00:00")
    monkeypatch.setattr(discovery, "_ENTRIES", 1)
    assert discovery.discover("codex")["truncated"]


def test_single_and_batch_bytes_and_line_size(home, monkeypatch):
    log = _file(home / ".claude", "claude")
    _file(home / ".claude", "claude", 2)
    monkeypatch.setattr(discovery, "_MAX_BYTES", log.stat().st_size)
    ids = [row["id"] for row in discovery.discover("claude")["sessions"]]
    with pytest.raises(Problem, match="64 MiB"):
        discovery.load_sessions("claude", ids)
    monkeypatch.setattr(discovery, "_MAX_LINE", 2)
    with pytest.raises(Problem, match="4 MiB"):
        discovery.load_session("claude", ids[0])
    monkeypatch.setattr(discovery, "_MAX_BYTES", 4)
    assert discovery.discover("claude") == dict(sessions=[], truncated=False, skipped=2)


@pytest.mark.parametrize("root", ["relative", "//remote/share", "/ab/../projects"])
def test_no_remote_or_relative_config_paths(root, monkeypatch):
    monkeypatch.setenv("CODEX_HOME", root)
    with pytest.raises(Problem, match="absolute local"):
        discovery.discover("codex")


@pytest.mark.parametrize("mutation", [None, "st_ino", "st_size", "st_mtime_ns", "st_birthtime_ns", "during_read"])
def test_windows_path_and_handle_ctime_are_independent(home, monkeypatch, mutation):
    """Keep cross-API identity checks and full same-handle stability checks."""
    from types import SimpleNamespace

    path = _file(home / ".codex", "codex")
    previous = path.stat()
    original = os.fstat
    reads = 0

    def handle_stat(fd):
        nonlocal reads
        s = original(fd)
        if not os.path.samestat(previous, s):
            return s
        reads += 1
        fields = {k: getattr(s, k) for k in dir(s) if k.startswith("st_")}
        fields["st_ctime_ns"] += 5000000
        if mutation == "during_read":
            fields["st_ctime_ns"] += reads
        elif mutation is not None:
            fields[mutation] = (fields.get(mutation) or 0) + 1
        return SimpleNamespace(**fields)

    monkeypatch.setattr(discovery.platforms, "WINDOWS", True)
    monkeypatch.setattr(os, "fstat", handle_stat)
    result = discovery.discover("codex")
    assert len(result["sessions"]) == int(mutation is None)
    assert result["skipped"] == int(mutation is not None)
    if mutation is None:
        assert discovery.load_session("codex", result["sessions"][0]["id"])["status"] == "ok"
