"""Read fixed-format trainer progress records. Never evaluate or retain arbitrary console text."""

import math
import re

# Only discover conventional names when scanning a folder. Any explicit .log or .txt path can be opened.
NAME = re.compile(r"(?:train(?:ing)?|megatron(?:-lm)?|deepspeed|stdout)(?:[-_.][a-z0-9_.-]+)?\.(?:log|txt)", re.I)
_NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")
_ITERATION = re.compile(r"iteration\s+([0-9]+)\s*/\s*([0-9]+)\s*\|", re.I)
_VALIDATION = re.compile(r"validation loss at iteration\s+([0-9]+)(?: on validation set)?\s*\|", re.I)
_PROGRESS = re.compile(r"step=([0-9]+),\s*skipped=([0-9]+),\s*lr=\[([^\]]+)\](?:,\s*mom=.*)?", re.I)
_TIMER = re.compile(r"epoch=[0-9]+/micro_step=[0-9]+/global_step=([0-9]+),", re.I)
_PIPE = re.compile(r"steps:\s*([0-9]+)\s+loss:\s*(\S+)\s+(.*?)iter time \(s\):\s*(\S+)\s+samples/sec:\s*(\S+)", re.I)
_MEASURES = {
    "lm loss": "loss", "gpt loss": "loss", "loss": "loss", "grad norm": "grad_norm",
    "learning rate": "learning_rate", "global batch size": "global_batch_size",
    "elapsed time per iteration (ms)": "step_time_ms", "throughput per gpu (tflop/s/gpu)": "tflops_per_gpu",
    "consumed samples": "consumed_samples", "power per gpu (w/gpu)": "watts_per_gpu",
    "energy per gpu (j/iter/gpu)": "joules_per_iteration_per_gpu",
    "loss scale": "loss_scale", "number of skipped iterations": "skipped_iterations",
    "number of nan iterations": "nan_iterations",
}
_SPEEDS = {
    "currsamplespersec": "samples_per_second", "runningavgsamplespersec": "running_samples_per_second",
    "memallocated": "allocated_gib", "maxmemallocated": "perf/max_memory_allocated_gb",
}
_MAX_LINE = 32 * 1024


def _integer(text):
    if len(text) <= 16 and text.isascii() and text.isdigit() and int(text) < 2**53:
        return int(text)


def _number(text):
    if len(text) <= 64 and _NUMBER.fullmatch(text):
        value = float(text)
        if math.isfinite(value) and value >= 0:
            return value


def _fields(body, separator, join, names):
    """Only accept whole, unambiguous named quantities with known units."""
    for field in body.split(separator):
        name, _, text = field.partition(join)
        key = names.get(name.strip().lower())
        if not key:
            continue
        text = text.strip()
        if key in ("allocated_gib", "perf/max_memory_allocated_gb"):
            # DeepSpeed's throughput timer divides bytes by 1024**3 despite printing "GB".
            if not text.endswith("GB"):
                continue
            text = text[:-2]
        if key == "consumed_samples":
            # Some versions also print the target count and a percentage after a slash.
            yield key, _integer(text.partition("/")[0].strip())
        elif key in ("global_batch_size", "nan_iterations", "skipped_iterations"):
            yield key, _integer(text)
        elif key in ("loss", "eval_loss", "grad_norm") and text.lower() == "nan":
            # Retain explicit NaN for training diagnostics only. Charts filter non-finite values.
            yield key, math.nan
        else:
            yield key, _number(text)


def _record(line):
    if match := _ITERATION.match(line):
        step, total = map(_integer, match.groups())
        body = line[match.end():]
        if step is not None and total and step <= total and any(
            label in body.lower() for label in ("elapsed time per iteration (ms):", "lm loss:", "global batch size:")
        ):
            return "Megatron-LM", step, _fields(body, "|", ":", _MEASURES)
    elif match := _VALIDATION.match(line):
        names = {"lm loss value": "eval_loss", "gpt loss value": "eval_loss"}
        return "Megatron-LM", _integer(match[1]), _fields(line[match.end():], "|", ":", names)
    elif match := _TIMER.match(line):
        return "DeepSpeed", _integer(match[1]), _fields(line[match.end():], ",", "=", _SPEEDS)
    elif match := _PROGRESS.fullmatch(line):
        # A run can have several optimizer parameter groups. Never pick one arbitrarily.
        rates = {_number(rate.strip()) for rate in match[3].split(",")}
        return "DeepSpeed", _integer(match[1]), (
            ("skipped_steps", _integer(match[2])), ("learning_rate", rates.pop() if len(rates) == 1 else None),
        )
    elif match := _PIPE.fullmatch(line):
        if not re.search(r"\b(?:steps|loss|samples/sec|iter time \(s\)):", match[3], re.I):
            return "DeepSpeed", _integer(match[1]), (
                ("loss", math.nan if match[2].lower() == "nan" else _number(match[2])),
                ("step_time", _number(match[4])), ("samples_per_second", _number(match[5])),
            )


def read(path):
    """Separate frameworks and discard conflicting values at a repeated step or rank."""
    with path.open("rb") as stream:
        return read_stream(stream)


def read_stream(stream):
    """Share the same parser with bounded in-memory job log snapshots."""
    reports = {}
    while raw := stream.readline(_MAX_LINE + 1):
        if len(raw) > _MAX_LINE:
            while raw and not raw.endswith(b"\n"):
                raw = stream.readline(_MAX_LINE + 1)
            continue
        line = re.sub(r"\x1b\[[0-9;]*m", "", raw.decode("utf-8-sig", errors="replace")).strip()
        # Optional timestamp, DeepSpeed logger location and distributed rank prefixes.
        line = re.sub(r"^(?:\[[^\]\r\n]{1,128}\]:?\s*)+", "", line)
        record = _record(line)
        if not record or record[1] is None:
            continue
        kind, step, fields = record
        for key, value in fields:
            if value is None:
                continue
            values = reports.setdefault(kind, {}).setdefault(key, {})
            previous = values.setdefault(step, value)
            if previous is not None and previous != value and not (math.isnan(previous) and math.isnan(value)):
                values[step] = None
    result = {}
    for kind, tags in reports.items():
        series = {}
        for key, values in tags.items():
            if points := [(step, value, None) for step, value in sorted(values.items()) if value is not None]:
                series[key] = points
        if series:
            result[kind] = series
    return result
