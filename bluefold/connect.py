"""Explicit local session imports. Discovery never creates a Bluefold project."""

from . import projects, session_discovery, traces
from .engine import Problem


def discover(provider, project=None):
    result = session_discovery.discover(provider)
    saved = {}
    if project:
        with traces.store(project) as db:
            if db and db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='session_imports'").fetchone():
                saved = dict(db.execute("SELECT snapshot, trace FROM session_imports WHERE provider=?", (provider,)))
    for item in result["sessions"]:
        item["traceId"] = saved.get(item["id"])
    return result


def import_selected(provider, sessions, version, project, new_project, name):
    if bool(project) == bool(new_project) or not isinstance(project or new_project, str):
        raise Problem("Choose an open project or give a new project name")
    version = traces.field(version, 40, "a version")
    loaded = session_discovery.load_sessions(provider, sessions)
    if name is not None and len(loaded) != 1:
        raise Problem("A custom case name needs a single session")
    if len({item["group"] for item, _ in loaded}) != 1:
        raise Problem("Select sessions from one source project at a time")
    # Validate the whole selection before creating a project. Case names never
    # come from a transcript, project path, provider ID or user message.
    prefix = "Codex" if provider == "codex" else "Claude Code"
    pending = [
        (item["id"], traces.make(parsed, name if name is not None else f"{prefix} · {item['id'][:8]}", version))
        for item, parsed in loaded
    ]
    if new_project:
        project = projects.make(new_project)["folder"]
    ids, added = [], 0
    with traces.store(project, writing=True) as db:
        # Preserve existing labels and decisions even on a concurrent second import.
        # Insert oldest first so the newest session appears first in Monitor.
        for snapshot, trace in reversed(pending):
            previous = db.execute("SELECT trace FROM session_imports WHERE provider=? AND snapshot=?", (provider, snapshot)).fetchone()
            if previous:
                ids.append(previous[0])
                continue
            traces.persist(db, trace)
            db.execute("INSERT INTO session_imports VALUES(?,?,?)", (provider, snapshot, trace["id"]))
            ids.append(trace["id"])
            added += 1
    return dict(project=str(project), ids=ids[::-1], added=added)
