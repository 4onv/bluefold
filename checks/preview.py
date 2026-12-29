"""Run .venv/bin/python checks/preview.py to serve a source-only branch."""

import argparse
import os
from pathlib import Path

from merge_checks import window

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    os.chdir(Path(__file__).resolve().parents[1])
    os.environ.setdefault("BLUEFOLD_HOME", str(Path("dist/preview-home").resolve()))
    from bluefold import server

    server.WEB = window(notices=False).resolve()
    server.serve(port=0, browser=not args.no_browser)
