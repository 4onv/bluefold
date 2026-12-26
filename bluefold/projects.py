"""Project folders: where the user's data, the runs and their history are. Bluefold remembers the ones it has opened."""

import re
from pathlib import Path

from .engine import Problem
from .engine.files import home, locked, now, read_json, write_json


def place():
    """New projects go into a folder of their own, where people find them."""
    return Path.home() / "Bluefold"


def known():
    return read_json(home() / "projects.json", {}) or {}


def is_one(folder):
    return (Path(folder) / "history.jsonl").is_file()


def remember(folder):
    folder = Path(folder).expanduser().absolute()
    if folder == Path.home() or folder == folder.parent:
        raise Problem("A project needs a folder of its own")
    folder.mkdir(parents=True, exist_ok=True)
    with locked(home() / ".projects.lock"):
        write_json(home() / "projects.json", {**{k: v for k, v in known().items() if k != str(folder)}, str(folder): now()})  # the last one at the end
    return dict(name=folder.name, folder=str(folder))


def make(name):
    name = (name or "").strip()
    if not re.fullmatch(r"\w[\w .-]{0,60}", name) or name.endswith("."):
        raise Problem("A project name may hold letters, digits, spaces, dots and dashes")
    folder = place() / name
    if folder.exists() and any(folder.iterdir()):
        raise Problem(f"There already is a folder {folder}", "not_ready")
    return remember(folder)


def forget(folder):
    """Only the list forgets it. The folder stays."""
    with locked(home() / ".projects.lock"):
        write_json(home() / "projects.json", {k: v for k, v in known().items() if k != str(folder)})
    return dict(folder=str(folder), removed=True)


def listing():
    """The last opened first. A folder that is gone is left out."""
    return [dict(name=Path(f).name, folder=f, openedAt=at) for f, at in reversed(known().items()) if Path(f).is_dir()]


def current(folder=None):
    """The folder that was asked for, or this one if it holds runs, or the last one that was open. None at the very first time."""
    if folder:
        return remember(folder)
    if is_one(Path.cwd()):
        return remember(Path.cwd())
    return next(iter(listing()), None)
