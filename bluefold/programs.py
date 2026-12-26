"""Run a program of the user's and wait for that program only.

Some of them leave a helper behind, such as an updater or the shared connection of ssh. It would keep a pipe open for as
long as it lives, so what they print goes into files.
"""

import contextlib
import os
import signal
import subprocess
import tempfile


def end(child):
    """Ask first, then insist, with everything it started in its own group."""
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
        child = subprocess.Popen(command, stdin=first, stdout=out or second, stderr=third, start_new_session=True, **options)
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
