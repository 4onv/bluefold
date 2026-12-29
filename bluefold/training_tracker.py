"""Read one explicitly chosen tracker history. No SDK, account discovery or artifact downloads."""

import csv
import hashlib
import json
import re
import sqlite3
from collections import defaultdict
from contextlib import closing
from http.client import HTTPConnection, HTTPException
from pathlib import Path
from time import monotonic
from urllib.parse import urlencode

from . import training_audit, training_metrics
from .engine import Problem
from .engine.api import call
from .training_files import selected

_MAX = 200_000
_LIMIT = "Choose a smaller export with up to 200 runs, 200,000 readings and 500 model-linked measurements."
_FAILED = "Choose a readable local MLflow database or W&B history CSV or JSONL file without links."


def _fingerprint(*values):
    return hashlib.sha256(json.dumps(values).encode()).hexdigest()[:12]


def _checkpoint(checkpoints, model, key, step, value, dataset, digest):
    if not model or not isinstance(model, str):
        return
    for _, phase, _, (_, label, unit), points in training_metrics.readings({key: [(step, value)]}, named=True):
        if len(checkpoints) >= 500:
            raise Problem(_LIMIT)
        checkpoints.append(dict(model=_fingerprint(model), step=points[0][0], value=points[0][1],
                                label=label, phase=phase, unit=unit,
                                dataset=_fingerprint(dataset, digest) if digest else None))


def _focus(runs, run):
    if not runs:
        raise Problem("No runs were found in this export.")
    if len(runs) > 200:
        raise Problem(_LIMIT)
    if run is None:
        return runs[0]["id"]
    if not any(item["id"] == run for item in runs):
        raise Problem("Choose a run listed in the selected export.")
    return run


def _database(file, run, series, checkpoints):
    # Immutable snapshots avoid creating SQLite sidecars. A WAL can contain newer values.
    if any(Path(str(file) + suffix).exists() for suffix in ("-wal", "-journal")):
        raise Problem("Create a standalone SQLite backup to include pending journal data.")
    with closing(sqlite3.connect(file.absolute().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA temp_store=MEMORY")
        db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 2**20)
        deadline = monotonic() + 5
        db.set_progress_handler(lambda: int(monotonic() > deadline), 10_000)
        tables = {row[0] for row in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND sql LIKE 'CREATE TABLE %' "
            "AND name IN ('runs','metrics','logged_model_metrics')")}
        if not {"runs", "metrics"} <= tables:
            raise Problem(_FAILED)
        runs = [dict(id=key, name=name or key) for key, name in db.execute(
            "SELECT run_uuid, substr(name,1,96) FROM runs WHERE lifecycle_stage='active' "
            "AND length(run_uuid) BETWEEN 1 AND 128 ORDER BY run_uuid LIMIT 201")
                if isinstance(key, str) and (name is None or isinstance(name, str))]
        focus = _focus(runs, run)
        for i, (key, step, value) in enumerate(db.execute(
                "SELECT key,step,value FROM metrics WHERE run_uuid=? AND NOT is_nan AND length(key)<=128 "
                "ORDER BY step,timestamp LIMIT ?", (focus, _MAX + 1))):
            if i >= _MAX:
                raise Problem(_LIMIT)
            if training_metrics.field(key, named=True):
                series[key].append((step, value))
        if "logged_model_metrics" in tables:
            for i, row in enumerate(db.execute(
                    "SELECT model_id,metric_name,metric_step,metric_value,dataset_name,dataset_digest "
                    "FROM logged_model_metrics WHERE run_id=? ORDER BY metric_step,metric_timestamp_ms LIMIT 501", (focus,))):
                if i >= 500:
                    raise Problem(_LIMIT)
                _checkpoint(checkpoints, *row)
        return "MLflow SQLite", runs, focus, "step"


def _step(value):
    if type(value) is int:
        return value
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,16}(?:\.0+)?", value):
        return int(value.split(".")[0])
    if type(value) is float and value.is_integer():
        return int(value)
    return -1


def _history(file, run, series):
    # A W&B CSV chart can include several run columns. Never merge them or their envelopes.
    axes = ("train/global_step", "global_step", "step", "Step", "_step")
    chosen, names, total = None, {}, 0
    for i, row in enumerate(training_audit._records(file, hashlib.sha256())):
        if i >= _MAX or not isinstance(row, dict) or len(row) > 2048 or None in row:
            raise Problem("Choose a valid history export with at most 200,000 rows and 2,048 columns.")
        values = []
        for column, value in row.items():
            if not isinstance(column, str) or len(column) > 256 or value is None or value == "":
                continue
            prefix, _, key = column.rpartition(" - ")
            if training_metrics.field(key, named=True):
                values.append((prefix or "History", key, value))
        if not values:
            continue
        axis = next((key for key in axes if row.get(key) not in ("", None)), None)
        if axis is None or chosen and chosen != axis or not 0 <= (step := _step(row[axis])) < 2**53:
            raise Problem("Export one consistent integer step field for every row with metrics.")
        chosen = axis
        for name, tag, value in values:
            total += 1
            key = names.setdefault(name, _fingerprint(name))
            if len(names) > 200 or total > _MAX:
                raise Problem(_LIMIT)
            if key == (run or next(iter(names.values()))):
                series[tag].append((step, value))
    runs = [dict(id=key, name=name) for name, key in names.items()]
    return "W&B history", runs, _focus(runs, run), chosen


def _local(run, series, checkpoints):
    if not isinstance(run, str) or not re.fullmatch("[a-zA-Z0-9_-]{1,64}", run):
        raise Problem("Enter an MLflow run ID.")
    deadline, calls, remaining = monotonic() + 12, 0, 16 * 2**20

    def fetch(endpoint, **params):
        nonlocal calls, remaining
        calls += 1
        if calls > 64 or monotonic() >= deadline:
            raise Problem("This run exceeds the local request budget. Open an MLflow SQLite backup.")
        with closing(HTTPConnection("127.0.0.1", 5000, timeout=2)) as conn:
            conn.request("GET", "/api/2.0/mlflow/" + endpoint + "?" + urlencode(dict(run_id=run, **params)))
            response = conn.getresponse()
            if response.status != 200:
                raise ValueError
            raw = response.read(remaining + 1)
            remaining -= len(raw)
            if remaining < 0:
                raise Problem("Use an MLflow SQLite backup for histories over 16 MiB.")
            return json.loads(raw)

    try:
        item = fetch("runs/get")["run"]
        info = item["info"]
        if info["run_id"] != run or info.get("lifecycle_stage", "active") != "active":
            raise ValueError
        keys = {m["key"] for m in item["data"].get("metrics", [])
                if training_metrics.field(m["key"], named=True) and len(m["key"]) <= 128}
        total = 0
        for key in sorted(keys):
            params = dict(metric_key=key, max_results=1000)
            while True:
                page = fetch("metrics/get-history", **params)
                for row in page.get("metrics", []):
                    if row["key"] != key or row.get("run_id", run) != run:
                        raise ValueError
                    total += 1
                    if total > _MAX:
                        raise Problem(_LIMIT)
                    step = _step(row.get("step", 0))
                    series[key].append((step, row["value"], int(row.get("timestamp", 0))))
                    _checkpoint(checkpoints, row.get("model_id"), key, step, row["value"],
                                row.get("dataset_name"), row.get("dataset_digest"))
                if not (token := page.get("next_page_token")):
                    break
                if not isinstance(token, str) or len(token) > 4096:
                    raise ValueError
                params["page_token"] = token
            series[key].sort(key=lambda p: p[2])
        return "MLflow API", [dict(id=run, name=run)], run, "step"
    except (OSError, HTTPException, ValueError, TypeError, KeyError, AttributeError, RecursionError, OverflowError):
        raise Problem("Check your MLflow server at 127.0.0.1:5000 and the active run ID. Authentication and redirects are disabled.") from None


@call
def training_tracker(path=None, run=None, local_run=None):
    """Select a history without opening an arbitrary network location or storing credentials."""
    series, checkpoints = defaultdict(list), []
    if local_run is not None:
        if path is not None or run is not None:
            raise Problem("Choose either a file or a local MLflow run.")
        source = _local(local_run, series, checkpoints)
    else:
        try:
            file, info = selected(path, {".db", ".sqlite", ".sqlite3", ".csv", ".jsonl", ".ndjson"})
            if info.st_size > training_audit._MAX_BYTES:
                raise Problem("Choose a tracker export up to 500 MB.")
            if file.suffix.lower() in {".db", ".sqlite", ".sqlite3"}:
                source = _database(file, run, series, checkpoints)
            else:
                source = _history(file, run, series)
        except (sqlite3.Error, ValueError, OSError, RuntimeError, TypeError, csv.Error, training_audit._TooLarge):
            raise Problem(_FAILED) from None
    kind, runs, focus, axis = source
    if len(series) > 256:
        raise Problem("Export up to 256 metric tags.")
    metrics = training_metrics.metric_series(series, named=True)
    for metric in metrics:
        if any(value and not 1e-250 <= abs(value) <= 1e250 for _, value in metric["points"]):
            raise Problem("Rescale extreme metric values before charting this history.")
        phase, name, _ = training_metrics.field(metric["source"], named=True)
        metric["identity"] = f"{phase}/{name}"
    return dict(format=kind, runs=runs, focus=focus, axis=axis, metrics=metrics, checkpoints=checkpoints)
