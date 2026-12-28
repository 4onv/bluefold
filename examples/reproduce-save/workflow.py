"""An offline workflow for the SQLite save task. Each process gets its own store."""

import hashlib
import json
import sqlite3
import sys
import uuid
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory


def run(task, instruction):
    if task != "Save this run's item." or instruction not in ("", "Commit before reply."):
        raise ValueError("Use the SQLite sample task and its documented instruction.")

    target = "item-" + uuid.uuid4().hex
    steps = [dict(kind="agent", label="Agent run", status="ok")]
    with TemporaryDirectory() as folder:
        database = Path(folder) / "items.sqlite3"
        with closing(sqlite3.connect(database)) as writer, writer:
            writer.execute("CREATE TABLE items (value TEXT NOT NULL)")
            writer.execute("INSERT INTO items VALUES ('old')")
            if instruction:
                writer.execute("UPDATE items SET value = ?", (target,))
                steps.append(dict(kind="tool", label="Write", status="ok", parent=0))

        # A successful read can still return the wrong value. Keep its status
        # separate from the verdict on the contents of the committed store.
        with closing(sqlite3.connect(database)) as reader:
            observed, = reader.execute("SELECT value FROM items").fetchone()
        steps.append(dict(kind="tool", label="Read", status="ok", parent=0))
        steps.append(dict(kind="message", label="Message", status="ok", parent=0))

    return dict(
        response="saved", steps=steps, verdict="pass" if observed == target else "fail",
        check=dict(id="save@1", kind="state", fingerprint="fresh-read-equals-current-target"),
        state=dict(source="live", fingerprint=hashlib.sha256(observed.encode()).hexdigest(), runId=uuid.uuid4().hex),
    )


if __name__ == "__main__":
    request = json.load(sys.stdin)
    if not isinstance(request, dict) or set(request) != {"task", "instruction"}:
        raise SystemExit("Expected a task and an instruction.")
    print(json.dumps(run(request["task"], request["instruction"])))
