"""Open only a selected ordinary local file, without resolving remote or linked sources."""

import os
import stat
from contextlib import contextmanager
from pathlib import Path

from .engine import Problem
from .session_discovery import _linked


def selected(path, extensions):
    if not isinstance(path, (Path, str)) or str(path).startswith(("//", "\\\\")):
        raise OSError
    file = Path(path).expanduser()
    if file.suffix.lower() not in extensions:
        raise OSError
    info = file.lstat()
    if not stat.S_ISREG(info.st_mode) or _linked(info):
        raise OSError
    return file, info


@contextmanager
def binary(path, extensions, limit=None):
    file, info = selected(path, extensions)
    flags = getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with open(file, "rb", opener=lambda name, mode: os.open(name, mode | flags)) as stream:
        opened = os.fstat(stream.fileno())
        if not os.path.samestat(info, opened):
            raise OSError
        if limit and opened.st_size > limit:
            raise Problem(f"Choose a file up to {limit // 2**20} MiB.")
        yield stream, opened.st_size
        end = os.fstat(stream.fileno())
        if (opened.st_mtime_ns, opened.st_size) != (end.st_mtime_ns, end.st_size):
            raise OSError
