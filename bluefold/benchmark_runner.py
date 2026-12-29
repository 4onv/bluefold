"""Run one approved benchmark. No database transaction remains open during network I/O."""

import contextlib
import json
import time
from concurrent.futures import ThreadPoolExecutor

from . import benchmark_optimization, benchmark_transport, benchmarks, traces
from .benchmark_metrics import summarize
from .engine import Problem, tasks
from .engine.files import digest

SIDES = ("before", "after")


def _measure(chat, case, side, timeout, stream):
    start = time.monotonic()
    try:
        reply = chat([{"role": "user", "content": case["prompt"]}], side["maxTokens"], side["temperature"], timeout, stream=stream)
    except Problem as exc:
        return dict(status="error", elapsedMs=(time.monotonic() - start) * 1000, error=str(exc),
                    inputTokens=None, outputTokens=None, costUsd=None, response="")
    elapsed = (time.monotonic() - start) * 1000
    status = "passed" if reply["response"].strip() == case["expected"] else "failed"
    if reply["capped"]:
        status = "capped"
    cost = None
    if side["inputPrice"] is not None and reply["inputTokens"] is not None and reply["outputTokens"] is not None:
        cost = (reply["inputTokens"] * side["inputPrice"] + reply["outputTokens"] * side["outputPrice"]) / 1_000_000
    return dict(**reply, costUsd=cost, error=None, status=status, elapsedMs=elapsed)


def _check(task, project, config, preview, source):
    task.check()
    with traces.store(project) as db:
        rows = benchmarks._workload(db, config["version"])
        if digest(rows) != source:
            raise Problem("The workload changed. Review the current cases before running again.", "not_ready")
    benchmarks.check_reserved(project, rows)
    for side in SIDES:
        if benchmark_transport.describe(config[side]["target"]) != preview[side]:
            raise Problem("A destination changed. Review both connections before running again.", "not_ready")


def _measured(task, project, record, level, attempt, start, replies, side, observations, errors):
    slot = benchmarks.answer_slot(record["config"], level, attempt)
    failure = None
    with traces.store(project, writing=True) as db:
        for i, answer in enumerate(replies, start):
            db.execute("INSERT INTO benchmark_answers VALUES (?,?,?,?,?)",
                       (task.id, i, slot, side, json.dumps(answer, allow_nan=False)))
            observations.append(dict(case=i, attempt=attempt, side=side,
                                     **{k: answer.get(k) for k in ("status", "elapsedMs", "ttftMs", "inputTokens",
                                                                  "outputTokens", "costUsd", "textChunks",
                                                                  "lastTextMs", "maxTextGapMs", "serverQueueMs",
                                                                  "serverTtftMs")}))
            errors[side] = errors[side] + 1 if answer["error"] else 0
            if errors[side] == 3:
                failure = answer["error"]
        record["done"] += len(replies)
        benchmarks.update(db, record)
    task.tell(done=record["done"], at_once=True)
    task.check()
    if failure:
        label = "Baseline" if side == "before" else "Candidate"
        raise Problem(f"{label} failed three requests in a row. {failure}", "tool_failed")


def _level(task, project, preview, record, cases, clients, monitors, pool, level, results, errors):
    config = record["config"]
    limit = level or config["concurrency"]
    stream = config.get("optimization", {}).get("stream", False)
    labels = dict(before="Baseline", after="Candidate")
    prefix = f"Concurrency {limit} · " if level else ""
    observations = []
    seconds = dict.fromkeys(SIDES, 0.0)
    try:
        for _ in range(config["warmup"]):
            for side in SIDES:
                _check(task, project, config, preview, record["source"])
                task.tell(prefix + "Warming up " + labels[side].lower(), done=record["done"])
                reply = _measure(clients[side], cases[0], config[side], config["timeout"], stream)
                record["done"] += 1
                if reply["error"]:
                    raise Problem(f"{labels[side]} warmup failed. {reply['error']}", "tool_failed")
        for attempt in range(config["repeats"]):
            # Alternate the order for each wave. Avoid contention between the two arms.
            for batch, start in enumerate(range(0, len(cases), limit)):
                chunk = cases[start:start + limit]
                for side in (SIDES if (batch + attempt) % 2 == 0 else SIDES[::-1]):
                    _check(task, project, config, preview, record["source"])
                    task.tell(prefix + f"{labels[side]} · Attempt {attempt + 1} of {config['repeats']}", done=record["done"])
                    with monitors[side].measure(level) if side in monitors else contextlib.nullcontext():
                        begin = time.monotonic()
                        jobs = [pool.submit(_measure, clients[side], row, config[side], config["timeout"], stream)
                                for row in chunk]
                        replies = [future.result() for future in jobs]
                        seconds[side] += time.monotonic() - begin
                    _measured(task, project, record, level, attempt, start, replies, side, observations, errors)
    finally:
        if observations:
            summary = summarize(observations, len(cases), config["repeats"], seconds["before"], seconds["after"],
                                before_hourly=config["before"].get("hourlyPrice"), after_hourly=config["after"].get("hourlyPrice"),
                                options=config.get("optimization"))
            if level is None:
                record["summary"] = summary
            else:
                for key in SIDES:
                    summary[key].update(gpu=monitors[key].summary(level) if key in monitors else None,
                                        hourlyPrice=config[key]["hourlyPrice"], quantization=config[key]["quantization"])
                results.append(dict(level=level, summary=summary,
                                    passes=_outcomes(observations, "passed"), failures=_outcomes(observations, "failed")))


def _outcomes(observations, status):
    return {side: {(r["case"], r["attempt"]) for r in observations if r["side"] == side and r["status"] == status}
            for side in SIDES}


def _run(task, project, preview, record, cases, results):
    options = record["config"].get("optimization", {})
    levels = options.get("levels", [None])
    errors = dict.fromkeys(SIDES, 0)
    with contextlib.ExitStack() as stack:
        clients, monitors = {}, {}
        for side in SIDES:
            task.check()
            task.tell("Connecting to " + ("baseline" if side == "before" else "candidate"), done=0)
            clients[side] = stack.enter_context(benchmark_transport.open_target(preview[side]))
            if options.get("gpu"):
                from . import benchmark_gpu

                if benchmark_gpu.location(preview[side]):
                    monitors[side] = stack.enter_context(benchmark_gpu.monitor(preview[side], True, identify="gpuReference" in record["config"]))
        pool = stack.enter_context(ThreadPoolExecutor(max_workers=levels[-1] or record["config"]["concurrency"]))
        for level in levels:
            _level(task, project, preview, record, cases, clients, monitors, pool, level, results, errors)


def work(task, project, stamp):
    with traces.store(project, writing=True) as db:
        record = benchmarks.get(db, task.id)
        if record["state"] != "waiting":
            raise Problem("This benchmark has already started.", "not_ready")
        record.update(state="running", reason="Checking the approved inputs")
        benchmarks.update(db, record)

    results = []
    try:
        task.check()
        preview, config, cases = benchmarks.packet(project, record["config"], stamp)
        if (any(record[k] != preview[k] for k in SIDES) or digest(cases) != record["source"]
                or record["total"] != preview["requests"] or record["config"] != config):
            raise Problem("The saved benchmark differs from its approval. Review it again.", "not_ready")
        _run(task, project, preview, record, cases, results)
        record.update(state="done", reason="Benchmark finished")
    except tasks.Cancelled:
        record.update(state="cancelled", reason="Cancelled. Completed requests may still incur charges.")
        raise
    except Problem as exc:
        record.update(state="failed", reason=str(exc))
        raise
    except Exception:
        record.update(state="failed", reason="The benchmark stopped unexpectedly. Check the connections and workload.")
        raise Problem(record["reason"], "tool_failed") from None
    finally:
        if options := record["config"].get("optimization"):
            record["optimization"] = benchmark_optimization.assess(options, results, record["state"] == "done")
        with traces.store(project, writing=True) as db:
            benchmarks.update(db, record)
    return dict(id=task.id)
