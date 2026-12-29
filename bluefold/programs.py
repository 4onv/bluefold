"""Run a program of the user's and wait for that program only.

Some of them leave a helper behind, such as an updater or the shared connection of ssh. It would keep a pipe open for as
long as it lives, so what they print goes into files.
"""

import contextlib
import json
import os
import signal
import subprocess
import tempfile
import time

SESSION = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {"start_new_session": True}


def end(child):
    """Stop our child. On POSIX, also stop everything in its process group."""
    if os.name == "nt":
        # No POSIX process groups on Windows. Only signal the child we started.
        child.kill()
        child.wait()
        return
    for sig, wait in ((signal.SIGTERM, 3), (signal.SIGKILL, 3)):
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(child.pid, sig)
        with contextlib.suppress(subprocess.TimeoutExpired):
            child.wait(wait)
            return


def run(command, given=b"", out=None, seconds=60, **options):
    """(exit code, output, errors), both in bytes. The exit code is None when it did not end in time."""
    with tempfile.TemporaryFile() as first, tempfile.TemporaryFile() as second, tempfile.TemporaryFile() as third:
        first.write(given)
        first.seek(0)
        child = subprocess.Popen(command, stdin=first, stdout=out or second, stderr=third, **SESSION, **options)
        try:
            code = child.wait(seconds)
        except subprocess.TimeoutExpired:
            code = None
        finally:
            if child.poll() is None:
                end(child)
        second.seek(0)
        third.seek(0)
        return code, second.read(), third.read()


def converse(command, messages, enough, seconds=30, *, exit_grace=0, **options):
    """What a program prints that reads one JSON message a line and leaves as soon as nobody can write to it any more.

    Close stdin when enough has arrived. Allow up to exit_grace seconds for cleanup within the deadline.
    """
    with tempfile.TemporaryFile() as out:
        child = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=out, stderr=subprocess.DEVNULL, **SESSION, **options)
        until = time.monotonic() + seconds

        def printed():
            return os.pread(out.fileno(), os.fstat(out.fileno()).st_size, 0).decode(errors="replace")

        try:
            with contextlib.suppress(BrokenPipeError):
                child.stdin.write("".join(json.dumps(m) + "\n" for m in messages).encode())
                child.stdin.flush()
            while child.poll() is None and time.monotonic() < until and not enough(printed()):
                time.sleep(0.05)
            return printed()
        finally:
            with contextlib.suppress(BrokenPipeError):
                child.stdin.close()
            remaining = min(exit_grace, until - time.monotonic())
            if remaining > 0:
                with contextlib.suppress(subprocess.TimeoutExpired):
                    child.wait(remaining)
            if child.poll() is None:
                end(child)
