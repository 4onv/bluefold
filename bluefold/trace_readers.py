"""Read one local agent execution, keeping only structural evidence.

Labels come from a fixed vocabulary. Content, tool names, errors, timestamps, paths
and provider IDs stay out of the result. An execution status is not a task score.
"""

import json
import re

from .engine import Problem

_MAX_BYTES = 2 * 1024 * 1024
_MAX_EVENTS = 5000
_MAX_INT = (1 << 53) - 1  # JSON integers must survive a round trip through the window.
INCOMPLETE = "The stream may be incomplete. Check the final event before scoring."
_FORMAT = "Choose one Codex JSONL, Claude Code stream-json or OTLP JSON trace."


def _obj(value):
    return value if isinstance(value, dict) else {}


def _text(value):
    return value if isinstance(value, str) else ""


def _count(value):
    return value if type(value) is int and 0 <= value <= _MAX_INT else None


def _total(values):
    if values and None not in values:
        return _count(sum(values))


def _step(kind, label, status="unknown", parent=None, start=None, duration=None):
    return dict(kind=kind, label=label, status=status, parent=parent, startMs=start, durationMs=duration)


def _trace(source, events, status, inputs=None, outputs=None, duration=None, notes=None):
    return dict(source=source, status=status, durationMs=duration, inputTokens=inputs, outputTokens=outputs, events=events, notes=notes or [])


def parse_trace(text: str) -> dict:
    """Read a single export. A cut-off last stream record leaves earlier events usable."""
    if not isinstance(text, str) or not text:
        raise Problem(_FORMAT)
    try:
        if len(text) > _MAX_BYTES or len(text.encode()) > _MAX_BYTES:
            raise Problem("A trace can be at most 2 MiB. Export a shorter run.")
    except UnicodeError:
        raise Problem("Export the trace as UTF-8.") from None
    text = text.removeprefix("\ufeff")
    try:
        value = json.loads(text)
    except (ValueError, RecursionError):
        value = None
    if "resourceSpans" in _obj(value):
        return _otlp(value["resourceSpans"])

    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n", _MAX_EVENTS + 1)
    if lines and not lines[-1]:
        lines.pop()
    if len(lines) > _MAX_EVENTS:
        raise Problem("Choose an export with at most 5000 lines.")
    while lines and not lines[-1].strip():
        lines.pop()
    rows, partial = [], False
    for n, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except (ValueError, RecursionError):
            if rows and n == len(lines) and line.lstrip().startswith("{"):
                partial = True
                break
            raise Problem(f"Cannot read line {n}. Check the JSON format.") from None
        if not isinstance(row, dict):
            raise Problem(_FORMAT)
        rows.append(row)
    codex = any(r.get("type") in ("thread.started", "turn.started", "turn.failed", "turn.completed", "item.started", "item.updated", "item.completed") for r in rows)
    claude = any(
        (r.get("type") == "system" and r.get("subtype") == "init")
        or (r.get("type") == "result" and "is_error" in r)
        or (r.get("type") == "assistant" and "parent_tool_use_id" in r)
        for r in rows
    )
    if claude == codex:
        raise Problem(_FORMAT)
    key = "thread_id" if codex else "session_id"
    if len({_text(r.get(key)) for r in rows if _text(r.get(key))}) > 1:
        raise Problem("This export contains more than one session. Choose a single session.")
    trace = _codex(rows) if codex else _claude(rows)
    terminal = rows[-1].get("type") in ("turn.completed", "turn.failed") if codex else rows[-1].get("type") == "result"
    if partial or not terminal:
        # Totals from an earlier turn cannot describe a new, unfinished run.
        trace.update(inputTokens=None, outputTokens=None, durationMs=None)
        trace.pop("costUsd", None)
    if partial or trace["status"] == "unknown":
        trace["status"] = "unknown"
        trace["notes"].append(INCOMPLETE)
    return trace


# https://learn.chatgpt.com/docs/non-interactive-mode
_ITEMS = {
    "command_execution": ("tool", "Command"),
    "mcp_tool_call": ("tool", "MCP tool call"),
    "web_search": ("retrieval", "Web search"),
    "file_change": ("tool", "File change"),
    "collab_tool_call": ("tool", "Collaboration tool"),
    "agent_message": ("message", "Agent reply"),
    "reasoning": ("model", "Reasoning event"),
    "todo_list": ("agent", "Plan update"),
    "plan_update": ("agent", "Plan update"),
    "error": ("other", "Item error"),
}


def _item_status(item):
    code, status = item.get("exit_code"), item.get("status")
    if item.get("type") == "error" or item.get("error") is not None or status in ("failed", "error", "declined", "cancelled", "canceled"):
        return "error"
    if type(code) is int and code != 0:
        return "error"
    if status is not None and status not in ("completed", "success", "succeeded"):
        return "unknown"
    if item.get("type") == "command_execution" and status is None and not (type(code) is int and code == 0):
        return "unknown"
    return "ok"


def _codex(rows):
    events, inputs, outputs, notes = [], [], [], []
    turn, pending, status = None, {}, "unknown"
    for row in rows:
        tag = row.get("type")
        status = "unknown"
        if tag in ("thread.started", "turn.started", "turn.failed", "turn.completed"):
            if pending or turn is not None and tag.endswith(".started"):
                notes.append("Some steps have no end event.")
            pending.clear()
            if tag == "thread.started":
                turn = None
                events.append(_step("other", "Session start", "ok"))
            elif tag == "turn.started":
                turn = len(events)
                events.append(_step("agent", "Turn"))
            else:
                status = "ok" if tag == "turn.completed" else "error"
                if turn is not None:
                    events[turn]["status"] = status
                events.append(_step("agent", "Turn end", status, turn))
                turn = None
                # Cached and reasoning counts are subsets of these counters.
                usage = _obj(row.get("usage"))
                inputs.append(_count(usage.get("input_tokens")))
                outputs.append(_count(usage.get("output_tokens")))
        elif tag in ("item.started", "item.updated", "item.completed"):
            item = _obj(row.get("item"))
            key, info = _text(item.get("id")), _ITEMS.get(_text(item.get("type")))
            done = tag == "item.completed"
            if item.get("type") == "error" and item.get("severity") == "warning":
                event = _step("other", "Warning", parent=turn)
            else:
                event = _step(*(info or ("other", "Unknown item")), _item_status(item) if done and info else "unknown", turn)
            if key in pending:
                if done:
                    events[pending.pop(key)] = event
            else:
                if key and not done:
                    pending[key] = len(events)
                events.append(event)
        elif tag == "error":
            events.append(_step("other", "Runtime error", "error", turn))
        else:
            events.append(_step("other", "Unknown event", parent=turn))
    return _trace("codex", events, status, _total(inputs), _total(outputs), notes=list(dict.fromkeys(notes)))


# https://code.claude.com/docs/en/headless
def _claude(rows):
    cost = None
    events, calls, notes = [], {}, []
    status, inputs, outputs, duration = "unknown", None, None, None
    for row in rows:
        tag = row.get("type")
        parent = calls.get(_text(row.get("parent_tool_use_id")))
        if tag == "system" and row.get("subtype") == "init":
            events.append(_step("other", "Session start", "ok"))
            status = "unknown"
        elif tag == "result":
            # is_error can be true even on a result with subtype "success".
            failed, subtype = row.get("is_error"), _text(row.get("subtype"))
            if failed is True or subtype.startswith("error"):
                status = "error"
            elif failed is False and subtype == "success":
                status = "ok"
            else:
                status = "unknown"
            events.append(_step("agent", "Run result", status))
            usage = _obj(row.get("usage"))
            # The result carries running totals. Do not count assistant messages again.
            inputs = _total([_count(usage.get("input_tokens")), _count(usage.get("cache_creation_input_tokens", 0)), _count(usage.get("cache_read_input_tokens", 0))])
            outputs = _count(usage.get("output_tokens"))
            duration = _count(row.get("duration_ms"))
            cost = row.get("total_cost_usd")
        elif tag in ("assistant", "user"):
            status = "unknown"
            blocks = _obj(row.get("message")).get("content")
            if not isinstance(blocks, list):
                blocks = []
            for block in blocks:
                block = _obj(block)
                kind = block.get("type")
                if tag == "assistant" and kind == "tool_use":
                    key = _text(block.get("id"))
                    if key:
                        calls[key] = len(events)
                    events.append(_step("tool", "Tool call", parent=parent))
                elif tag == "user" and kind == "tool_result":
                    index = calls.get(_text(block.get("tool_use_id")))
                    failed = block.get("is_error", False)
                    state = "error" if failed is True else "ok" if failed is False else "unknown"
                    if index is None:
                        events.append(_step("tool", "Tool result", state, parent))
                    else:
                        events[index]["status"] = state
                elif tag == "assistant" and kind in ("text", "thinking", "redacted_thinking"):
                    info = ("message", "Agent reply") if kind == "text" else ("model", "Reasoning event")
                    events.append(_step(*info, "error" if row.get("error") else "ok", parent))
                if len(events) > _MAX_EVENTS:
                    raise Problem("Choose an export with at most 5000 steps.")
        elif tag == "stream_event":
            # Partial messages appear again in the assembled assistant message.
            status = "unknown"
    if not events:
        raise Problem(_FORMAT)
    if len(events) > _MAX_EVENTS:
        raise Problem("Choose an export with at most 5000 steps.")
    if any(e["kind"] == "tool" and e["status"] == "unknown" for e in events):
        notes.append("Some tools have no result.")
    trace = _trace("claude", events, status, inputs, outputs, duration, notes)
    if rows[-1].get("type") == "result" and type(cost) in (int, float) and 0 <= cost <= _MAX_INT:
        trace["costUsd"] = cost
    return trace


# https://opentelemetry.io/docs/specs/otlp/
_OPERATIONS = {
    "execute_tool": ("tool", "Tool call"),
    "tool_call": ("tool", "Tool call"),
    "invoke_agent": ("agent", "Agent run"),
    "invoke_workflow": ("agent", "Workflow"),
    "create_agent": ("agent", "Agent setup"),
    "embeddings": ("model", "Embeddings"),
    "retrieval": ("retrieval", "Retrieval"),
    **dict.fromkeys(("chat", "generate_content", "text_completion", "completion", "responses", "generate_text"), ("model", "Model call")),
}


def _number(value):
    if type(value) is int:
        return value
    if isinstance(value, str) and re.fullmatch("[0-9]{1,20}", value):
        return int(value)


def _nanos(value):
    n = _number(value)
    return n if n is not None and 0 < n < 1 << 64 else None


def _array(value):
    if not isinstance(value, list):
        raise Problem("Check the resourceSpans, scopeSpans and spans arrays in the OTLP file.")
    return value


def _spans(resources):
    for resource in _array(resources):
        for scope in _array(_obj(resource).get("scopeSpans")):
            for raw in _array(_obj(scope).get("spans")):
                yield _obj(raw)


def _status(span):
    code = _obj(span.get("status")).get("code")
    if type(code) is int or isinstance(code, str):
        if code in (1, "1", "STATUS_CODE_OK", "OK"):
            return "ok"
        if code in (2, "2", "STATUS_CODE_ERROR", "ERROR"):
            return "error"
    return "unknown"


def _otlp(resources):
    trace_id, spans, seen, timed = None, [], set(), True
    for span in _spans(resources):
        if len(spans) >= _MAX_EVENTS:
            raise Problem("Choose a trace with at most 5000 spans.")
        trace = _text(span.get("traceId")).lower()
        key = _text(span.get("spanId")).lower()
        if not re.fullmatch("[0-9a-f]{32}", trace) or not int(trace, 16):
            raise Problem("The OTLP file needs a valid traceId for each span.")
        if trace_id and trace_id != trace:
            raise Problem("This OTLP file contains multiple traces. Export a single traceId.")
        trace_id = trace
        if not re.fullmatch("[0-9a-f]{16}", key) or not int(key, 16) or key in seen:
            raise Problem("Each OTLP span needs a valid, unique spanId.")
        seen.add(key)
        start, end = _nanos(span.get("startTimeUnixNano")), _nanos(span.get("endTimeUnixNano"))
        if start is None or end is None or end < start:
            timed = False
        spans.append((start, end, key, span))
    if not spans:
        raise Problem("No spans in this OTLP file.")
    spans.sort(key=lambda span: span[0] or 1 << 64)
    positions = {span[2]: n for n, span in enumerate(spans)}
    events, inputs, outputs, roots, notes = [], [], [], [], []
    first, duration = spans[0][0], None
    if timed:
        # Subtract as integers before converting to milliseconds. Siblings may overlap.
        duration = (max(s[1] for s in spans) - first) / 1e6
    else:
        notes.append("Some timestamps are missing or invalid. Durations are unavailable.")
    for start, end, _, span in spans:
        attrs = span.get("attributes")
        values = {_text(a.get("key")): _obj(a.get("value")) for a in attrs if isinstance(a, dict)} if isinstance(attrs, list) else {}
        operation = _text(values.get("gen_ai.operation.name", {}).get("stringValue"))
        kind, label = _OPERATIONS.get(operation, ("other", "Span"))
        if kind == "model":
            inputs.append(_count(_number(values.get("gen_ai.usage.input_tokens", {}).get("intValue"))))
            outputs.append(_count(_number(values.get("gen_ai.usage.output_tokens", {}).get("intValue"))))
        parent_id = span.get("parentSpanId")
        parent = positions.get(_text(parent_id).lower())
        state = _status(span)
        if parent_id in (None, "", "0" * 16):
            roots.append(state)
        elif parent is None:
            notes.append("Some parent spans are missing.")
        events.append(_step(kind, label, state, parent, (start - first) / 1e6 if timed else None, (end - start) / 1e6 if timed else None))
    # Parents may appear later in the file. Check each chain once without recursion.
    checked = set()
    for index in range(len(events)):
        path = set()
        while index is not None and index not in checked:
            if index in path:
                raise Problem("The OTLP parent links form a cycle. Check the original trace.")
            path.add(index)
            index = events[index]["parent"]
        checked.update(path)
    status = roots[0] if len(roots) == 1 else "unknown"
    if len(roots) != 1:
        notes.append("No single root span. The execution status is unknown.")
    return _trace("otlp", events, status, _total(inputs), _total(outputs), duration, list(dict.fromkeys(notes)))
