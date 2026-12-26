"""Local desktop transport. Send a single handshake over a private pipe."""

import json
import sys
import threading

from . import __version__, server


def connect(address, window):
    print(json.dumps(dict(url=address, owned=window is not None, version=__version__)), flush=True)
    if window is not None:
        # Closing the parent window (or losing its process) closes the pipe.
        # Detached workers have their own sessions and continue training.
        def watch():
            try:
                sys.stdin.buffer.read(1)
            finally:
                window.shutdown()

        threading.Thread(target=watch, daemon=True).start()


if __name__ == "__main__":
    server.serve(port=0, browser=False, desktop=connect)
