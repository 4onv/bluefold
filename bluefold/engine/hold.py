"""One model in memory at a time: whoever trains or answers holds this computer."""

import contextlib
import time

from ..platforms import lock_file
from . import Problem
from .files import home, is_locked, read_json, write_json

LOOK = 0.5  # seconds between looks


def paths():
    return home() / "training.lock", home() / "training.json", home() / ".wanted"


@contextlib.contextmanager
def computer(what, wait, **more):
    """Hold the computer. `wait` is called while someone else has it, and returns true to give up; then this yields None.

    The lock belongs to the open file, so a training process that inherits it keeps holding it.
    """
    lock, note, wanted = paths()
    lock.parent.mkdir(parents=True, exist_ok=True)
    with lock.open("a") as f:
        while True:
            try:
                lock_file(f, blocking=False)
                break
            except BlockingIOError:
                if more.get("kind") != "loaded":
                    wanted.touch()  # a model that is only waiting for questions makes room
                if wait():
                    yield None
                    return
        write_json(note, dict(what=what, **more))
        yield f


def holder():
    """Who is using the computer now: {what, kind, env, ...}, or None."""
    lock, note, _ = paths()
    return (read_json(note) or dict(what="another run", kind="run")) if is_locked(lock) else None


def wanted():
    with contextlib.suppress(FileNotFoundError):
        return time.time() - paths()[2].stat().st_mtime < 3
    return False


def refuse_if_busy():
    """For work that somebody is waiting for on the screen. A model waiting for questions makes room by itself."""
    now = holder()
    if now and now.get("kind") != "loaded":
        raise Problem(f"This computer is being used by {now['what']}. Try again when that has ended", "busy")
