"""Bounded Prometheus history for one serving replica. Never execute caller-supplied PromQL."""

import json
import math
import re
import time
from collections import defaultdict
from urllib.parse import urlencode, urlsplit

from . import inference_engine, inference_live, metric_relations
from .engine import Problem
from .engine.api import call
from .engine.files import digest

_LIMIT = 4 * 1024**2
_STEPS = {5: 15, 15: 15, 30: 30, 60: 60}
_NAMES = {name for name, engine in inference_engine._ENGINES.items()
          if inference_engine._SERIES[engine][name] != "config"} | {"process_start_time_seconds"}
_INVALID = "Choose a complete Prometheus query_range JSON response with a matrix of timestamped samples."


def _model(value):
    if value is not None and (not isinstance(value, str) or not value.isprintable() or not 1 <= len(value) <= 256):
        raise Problem("Enter a model label of up to 256 characters.")


def _review(target, instance, minutes, model, end):
    _model(model)
    if not isinstance(target, dict) or set(target) not in ({"localPort"}, {"computer", "port"}):
        raise Problem("Choose a loopback port or saved SSH computer for Prometheus.")
    if not isinstance(instance, str) or not re.fullmatch(r"[A-Za-z0-9_.:\[\]-]{1,256}", instance):
        raise Problem("Enter the exact Prometheus instance label, such as worker:8000.")
    if type(minutes) is not int or minutes not in _STEPS:
        raise Problem("Choose a 5, 15, 30 or 60 minute window.")
    if type(end) is not int or not 0 <= int(time.time()) - end <= 300:
        raise Problem("This range expired. Review the query again.", "not_ready")
    resolved, _ = inference_live._resolve(target)
    port = urlsplit(resolved["address"]).port
    step = _STEPS[minutes]
    query = '{__name__=~"' + "|".join(sorted(_NAMES)) + '",instance="' + instance + '"}'
    params = dict(query=query, start=end - minutes * 60, end=end, step=step, limit=513, timeout="5s", lookback_delta=f"{step}s")
    scope = dict(address=f"http://127.0.0.1:{port}", host=resolved["host"], model=model, **params)
    path = "/api/v1/query_range?" + urlencode(params)
    return resolved, path, dict(scope, stamp=digest([resolved, path, model]))


@call
def inference_range_preview(target, instance, minutes=15, model=None):
    """Show the exact target, read-only selector and time bounds before contacting Prometheus."""
    return _review(target, instance, minutes, model, int(time.time()))[2]


@call
def inference_range(target, instance, end, stamp, minutes=15, model=None, approved=False):
    """Read one range over local loopback or a saved SSH tunnel after reviewing the same query."""
    resolved, path, scope = _review(target, instance, minutes, model, end)
    if approved is not True or stamp != scope["stamp"]:
        raise Problem("The query or destination changed. Review the range again.", "not_ready")
    with inference_live._connection(resolved) as (tunnel, _):
        text = inference_live._get(urlsplit(scope["address"]), tunnel, path, None, 8, _LIMIT)
    return _analyze(text, model, scope, instance)


@call
def inference_range_import(text, model=None):
    """Parse a local JSON export with the same replica selection and counters as a reviewed query."""
    _model(model)
    return _analyze(text, model)


def _matrix(text):
    if not isinstance(text, str) or len(text) > _LIMIT or len(text.encode()) > _LIMIT:
        raise Problem("Choose a Prometheus report of at most 4 MiB.")
    payload = json.loads(text)
    if not isinstance(payload, dict) or payload.get("status") != "success" or payload.get("warnings"):
        raise Problem("Prometheus reported an error or warning. Check the query and export a complete matrix.")
    data = payload.get("data")
    if not isinstance(data, dict) or data.get("resultType") != "matrix" or not isinstance(data.get("result"), list):
        raise Problem(_INVALID)
    if len(data["result"]) > 512:
        raise Problem("More than 512 series. Choose a single instance or export fewer metrics.")
    return data["result"]


def _samples(text, scope, instance):
    series = []
    seen = set()
    for row in _matrix(text):
        if not isinstance(row, dict) or not isinstance(row.get("metric"), dict):
            raise Problem(_INVALID)
        labels = row["metric"].copy()
        name = labels.pop("__name__", None)
        if name not in _NAMES:
            continue
        if instance and labels.get("instance") != instance:
            raise Problem("Prometheus returned a different instance from the one requested.")
        if len(labels) > 64 or any(not isinstance(v, str) or len(k) > 128 or len(v) > 512 for k, v in labels.items()):
            raise Problem(_INVALID)
        values = row.get("values")
        key = (name, tuple(sorted(labels.items())))
        if key in seen or not isinstance(values, list) or not 1 <= len(values) <= 120:
            raise Problem("Choose distinct series with 1 to 120 readings each.")
        seen.add(key)
        points = []
        series.append((name, labels, points))
        last = -1
        for sample in values:
            if not isinstance(sample, list) or len(sample) != 2:
                raise Problem(_INVALID)
            ts, raw = sample
            if (type(ts) not in (int, float) or not 0 <= ts < 253402300800
                    or not isinstance(raw, str) or len(raw) > 64 or not re.fullmatch(inference_engine._NUMBER, raw)):
                raise Problem(_INVALID)
            ms = round(ts * 1000)
            value = float(raw)
            if ms <= last or not math.isfinite(value) or not 0 <= value <= 1e20:
                raise Problem("Use increasing timestamps with finite, nonnegative metric values.")
            if scope and (not scope["start"] * 1000 <= ms <= scope["end"] * 1000 or
                          (ms - scope["start"] * 1000) % (scope["step"] * 1000)):
                raise Problem("Prometheus returned timestamps outside the approved grid.")
            last = ms
            points.append((ms, value))
    return series


def _analyze(text, model, scope=None, instance=None):
    try:
        series = _samples(text, scope, instance)
    except (ValueError, TypeError, RecursionError, OverflowError):
        raise Problem(_INVALID) from None
    engines = {inference_engine._ENGINES[k] for k, _, _ in series if k in inference_engine._ENGINES}
    if len(engines) != 1:
        raise Problem("Choose one supported inference engine and include its original metric names.")
    framework = engines.pop()
    notes = []
    # Validate the entire window as well as each evaluation. Replicas may appear at disjoint times.
    if model and not any(labels.get(key) == model for _, labels, _ in series for key in inference_engine._MODEL_KEYS):
        raise Problem("The selected model label was not found in this response.")
    selected, model, _ = inference_engine._select(series, model, notes, framework)
    if not selected:
        raise Problem(notes[0] if notes else "Choose one consistent model label in the source metrics.")
    samples = defaultdict(list)
    for name, labels, points in selected:
        for ms, value in points:
            samples[ms].append((name, labels, value))
            if len(samples) > 120:
                raise Problem("Choose up to 120 distinct sample times.")
    times = sorted(samples)
    step = scope["step"] * 1000 if scope else min((b - a for a, b in zip(times, times[1:], strict=False)), default=0)
    values = defaultdict(list)
    previous = last = None
    start = times[0]
    for ts in times:
        rows = samples[ts]
        elapsed = ts - last if last is not None else 0
        result = inference_engine.inspect_samples(rows, model, previous=previous if elapsed == step else None, seconds=elapsed / 1000)
        state = result["state"]
        if previous is not None and (state.get("counterReset") or previous.get("source") != state.get("source") or elapsed != step):
            start = ts
            values.clear()
        previous, last = state, ts
        for key, value in result["metrics"].items():
            if value is not None and key in metric_relations.INFERENCE:
                values[key].append([ts, value])
        notes.extend(result["notes"])
    if not values:
        raise Problem("No comparable readings. Include consecutive evaluations from one model and replica.")
    tracks = [dict(key=key, label=label, unit=unit, points=values[key])
              for key, (label, unit) in metric_relations.INFERENCE.items() if key in values]
    analysis = dict(findings=metric_relations.analyze("inference", values), tracks=tracks, ambiguous=0, device=None, packet=None)
    return dict(framework=framework, start=start, end=times[-1], count=len(times) - times.index(start),
                excluded=times.index(start), analysis=analysis, notes=list(dict.fromkeys(notes)))
