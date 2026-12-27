"""Read-only diagnostics from recorded execution structure. Never change the task score."""

from collections import defaultdict

from .agent_metrics import checked_outcome
from .harness_capture import owners_by_step


def _overlap_free_time(events, agents):
    """Time covered by at least one child span. Never add nested or parallel durations."""
    spans = []
    for i in agents:
        start, duration = events[i]["startMs"], events[i]["durationMs"]
        if start is None or duration is None:
            return None
        spans.append((start, start + duration))
    covered = right = 0
    for start, end in sorted(spans):
        covered += max(0, end - max(start, right))
        right = max(right, end)
    return covered if spans else None


def _context(trace, evidence):
    events, requests = trace["events"], evidence.get("requests", [])
    agents = set(evidence.get("agents", []))
    branches = agents
    if trace["source"] == "otlp":
        branches = {i for i, event in enumerate(events) if event["label"] == "Agent run"}
    owners = owners_by_step(events, branches) if branches else {}
    children, inputs, groups = [], [], defaultdict(list)
    for r in requests:
        owner = owners.get(r["step"])
        if owner in agents:
            children.append(r)
        if r["inputTokens"] is not None:
            inputs.append(r["inputTokens"])
            if r["step"] is not None or (trace["source"] == "codex" and not agents):
                groups[owner].append(r)
    # Never combine a parent request with a delegated request when looking for growth.
    growth = None
    for group in groups.values():
        if len(group) < 2:
            continue
        first = group[0]
        peak = max(group, key=lambda r: r["inputTokens"])
        start, high = first["inputTokens"], peak["inputTokens"]
        if trace["source"] == "otlp":
            if first["step"] is None or peak["step"] is None:
                continue
            a, b = events[first["step"]], events[peak["step"]]
            if a["startMs"] is None or b["startMs"] is None or a["startMs"] >= b["startMs"]:
                continue
        if start > 0 and high >= 2 * start and high - start >= 1024 and (not growth or high > growth[1]["inputTokens"]):
            growth = first, peak

    measured = [r["inputTokens"] + r["outputTokens"] for r in children
                if r["inputTokens"] is not None and r["outputTokens"] is not None]
    total = sum(measured)
    child_tokens = total if children and len(measured) == len(children) and total < 2**53 else None
    return dict(requests=len(requests), measuredInputs=len(inputs), peakInput=max(inputs, default=None),
                cachedTokens=evidence.get("cachedTokens"), agents=len(agents), childRequests=len(children),
                childMeasured=len(measured), childTokens=child_tokens, childTimeMs=_overlap_free_time(events, agents)), growth


def _proposal(trace, kind, note, *, prefer_tokens=False):
    metric = "correctness"
    if checked_outcome(trace) == "pass":
        tokens = trace.get("inputTokens") is not None and trace.get("outputTokens") is not None
        if trace.get("costUsd") and not (prefer_tokens and tokens):
            metric = "cost"
        elif tokens and trace["inputTokens"] + trace["outputTokens"] > 0:
            metric = "tokens"
        elif trace.get("durationMs"):
            metric = "latency"
    target = {
        "correctness": "Pass this task and preserve every baseline pass.",
        "tokens": "Reduce tokens per passed task without losing a baseline pass.",
        "cost": "Reduce cost per passed task without losing a baseline pass.",
        "latency": "Reduce P95 duration without losing a baseline pass.",
    }[metric]
    return dict(kind=kind, metric=metric, note=note,
                target=target + " Repeat both versions on the same tasks with the same checks.")


def _steps(values):
    return list(dict.fromkeys(i for i in values if i is not None))[:6]


def diagnose(trace):
    """Use only normalized, local evidence. Matching calls need not be unnecessary."""
    events = trace["events"]
    evidence = trace.get("harness", {})
    stats, growth = _context(trace, evidence)
    repeats = evidence.get("repeats", [])
    after_ok, retries, uncertain = [], [], []
    for pair in repeats:
        previous = events[pair["previous"]]["status"] if pair["ordered"] else "unknown"
        {"ok": after_ok, "error": retries, "unknown": uncertain}[previous].append(pair)
    failed = sum(events[p["step"]]["status"] == "error" for p in retries)
    pending = sum(events[p["step"]]["status"] == "unknown" for p in retries)
    stats.update(toolCalls=trace["toolCalls"], comparable=len(evidence.get("comparable", [])),
                 afterSuccess=len(after_ok), retries=len(retries), failedRetries=failed, unknownRetries=pending, uncertain=len(uncertain))
    findings = []

    def add(code, title, detail, steps, proposal=None):
        findings.append(dict(code=code, title=title, detail=detail, steps=_steps(steps), proposal=proposal))

    def links(pairs):
        return [i for pair in pairs for i in (pair["previous"], pair["step"])]

    if after_ok:
        add("repeated_success", "Repeated after success",
            f"Same tool and arguments after a successful result · {len(after_ok)}. Check whether the result was still valid.",
            links(after_ok), _proposal(trace, "tools",
                "Reuse a confirmed, still-valid result for identical read-only calls within the task. Keep writes and freshness checks unchanged."))
    if retries:
        add("retry", "Retry after failure",
            f"Same tool and arguments after an error · {len(retries)}. Failed again · {failed}."
            + (f" Unknown outcome · {pending}." if pending else "") + " Inspect the error before changing retries.",
            links(retries), _proposal(trace, "workflow",
                "Test one retry limit for the failing read-only call. Keep the fallback and all write operations unchanged."))
    if uncertain:
        add("unordered", "Matching calls with uncertain order or result",
            f"Matching calls · {len(uncertain)}. Check for overlapping work or missing results before treating these as retries.",
            links(uncertain))
    if growth:
        first, peak = growth
        detail = f"First measured input · {first['inputTokens']:,} tokens. Peak · {peak['inputTokens']:,}."
        if first["cachedTokens"] is not None and peak["cachedTokens"] is not None:
            detail += f" Cache reads · {first['cachedTokens']:,} → {peak['cachedTokens']:,} tokens."
        add("input_growth", "Input growth", detail + " Check which context the later request needed.",
            [first["step"], peak["step"]], _proposal(trace, "context",
                "Limit optional history for later requests. Preserve task instructions, required tool results and the model.",
                prefer_tokens=True))
    if stats["agents"]:
        child_steps = sorted(evidence["agents"])
        pieces = [f"Delegations · {stats['agents']}"]
        if stats["childTokens"] is not None:
            pieces.append(f"Tokens in linked requests · {stats['childTokens']:,}")
        else:
            pieces.append("Child token usage unavailable")
        if stats["childTimeMs"] is not None:
            pieces.append(f"Time in child spans · {stats['childTimeMs']:,.2f} ms, overlaps counted once")
        add("delegation", "Subagent work", ". ".join(pieces) + ". Check whether the parent used the result.",
            child_steps, _proposal(trace, "routing",
                "Test one narrower delegation rule for optional subtasks. Keep the model, mandatory reviews and checks fixed."))
    return dict(metrics=stats, findings=findings)


def compare(before, after):
    """Show observed changes on a matched pair. Do not infer savings or decide a goal."""
    if before["source"] != after["source"] or not all(t.get("harness") and t["status"] == "ok" for t in (before, after)):
        return {}
    sides = [diagnose(t)["metrics"] for t in (before, after)]
    fields = []
    if all(m["toolCalls"] and m["comparable"] == m["toolCalls"] and not m["uncertain"] and not m["unknownRetries"] for m in sides):
        fields.extend(["afterSuccess", "retries", "failedRetries"])
    if all(m["requests"] and m["measuredInputs"] == m["requests"] for m in sides):
        fields.append("peakInput")
    if all(m["childTokens"] is not None for m in sides):
        fields.append("childTokens")
    return {key: [m[key] for m in sides] for key in fields}
