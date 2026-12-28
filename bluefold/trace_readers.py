"""Read one local agent execution, keeping only structural evidence.

Labels come from a fixed vocabulary. Content, tool names, errors, timestamps, paths
and provider IDs stay out of the result. An execution status is not a task score.
"""

import json
import re
from collections import Counter

from .engine import Problem
from .harness_capture import Capture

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
        if "harness" in trace:
            trace["harness"]["cachedTokens"] = None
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


def _arguments(value):
    """Compare structured tool inputs only. Ignore omitted, malformed and redacted strings."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (ValueError, RecursionError):
            return None
    return value if isinstance(value, (dict, list)) else None


def _codex_calls(cap, actions, scope):
    # Pair starts and completions only within this turn. An ID reused in a turn
    # cannot establish which start owns the result. Updates are never new calls.
    seen, identities, ambiguous = set(), {}, set()
    for tag, key, index, item in actions:
        identity = index, _text(item.get("type"))
        if (tag, key) in seen or identities.setdefault(key, identity) != identity:
            ambiguous.add(key)
        seen.add((tag, key))
    for tag, key, index, item in actions:
        if not key or key in ambiguous:
            continue
        started = tag == "item.started"
        kind = item.get("type")
        if kind == "command_execution":
            command = _text(item.get("command"))
            if command.strip():
                cap.tool(index, "command", [item.get("cwd"), command], scope, ordered=started)
        elif kind == "mcp_tool_call":
            server, tool = _text(item.get("server")), _text(item.get("tool"))
            if server.strip() and tool.strip():
                cap.tool(index, json.dumps([server, tool]), _arguments(item.get("arguments")), scope, ordered=started)
        elif kind == "collab_tool_call" and item.get("tool") == "spawn_agent":
            cap.agent(index)
        if not started:
            cap.complete(index)


def _codex(rows):
    events, inputs, outputs, notes = [], [], [], []
    cap, calls, cached = Capture(), [], []
    turn, pending, status = None, {}, "unknown"
    scope = 0
    for row in rows:
        tag = row.get("type")
        status = "unknown"
        if tag in ("thread.started", "turn.started", "turn.failed", "turn.completed"):
            _codex_calls(cap, calls, scope)
            calls.clear()
            scope += 1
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
                read = _count(usage.get("cached_input_tokens"))
                cached.append(read if read is not None and inputs[-1] is not None and read <= inputs[-1] else None)
        elif tag in ("item.started", "item.updated", "item.completed"):
            item = _obj(row.get("item"))
            key, info = _text(item.get("id")), _ITEMS.get(_text(item.get("type")))
            done = tag == "item.completed"
            if item.get("type") == "error" and item.get("severity") == "warning":
                event = _step("other", "Warning", parent=turn)
            else:
                event = _step(*(info or ("other", "Unknown item")), _item_status(item) if done and info else "unknown", turn)
            if tag != "item.updated":
                calls.append((tag, key, pending.get(key, len(events)), item))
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
    _codex_calls(cap, calls, scope)
    cap.cache(_total(cached))
    return cap.finish(_trace("codex", events, status, _total(inputs), _total(outputs), notes=list(dict.fromkeys(notes))))


# https://code.claude.com/docs/en/headless
def _claude_usage(usage):
    # The uncached, newly written and cache-read inputs are disjoint here.
    inputs = _total([_count(usage.get("input_tokens")), _count(usage.get("cache_creation_input_tokens", 0)),
                     _count(usage.get("cache_read_input_tokens", 0))])
    return inputs, _count(usage.get("output_tokens")), _count(usage.get("cache_read_input_tokens"))


def _claude(rows):
    cost, cached = None, None
    events, calls, notes = [], {}, []
    pending = {}
    cap, requests, linked_calls = Capture(), {}, set()
    turn = 0
    uses = Counter(
        _text(b.get("id")) for r in rows if r.get("type") == "assistant"
        if isinstance(blocks := _obj(r.get("message")).get("content"), list)
        for b in blocks if _obj(b).get("type") == "tool_use"
    )
    status, inputs, outputs, duration = "unknown", None, None, None
    for row in rows:
        tag = row.get("type")
        # A resumed session can omit the next user prompt. Child runs must
        # leave the caller's scope and outstanding tool calls intact.
        if row.get("parent_tool_use_id") is None and (tag == "result" or tag == "system" and row.get("subtype") == "init"):
            turn += 1
            calls.clear()
            linked_calls.clear()
            pending.clear()
        parent_id = _text(row.get("parent_tool_use_id"))
        parent = calls.get(parent_id)
        linked = row.get("parent_tool_use_id") is None or parent_id in linked_calls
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
            inputs, outputs, cached = _claude_usage(usage)
            duration = _count(row.get("duration_ms"))
            cost = row.get("total_cost_usd")
        elif tag in ("assistant", "user"):
            status = "unknown"
            anchor = len(events)
            message = _obj(row.get("message"))
            blocks = message.get("content")
            if tag == "user" and not parent_id and (isinstance(blocks, str) or isinstance(blocks, list)
                                                     and any(_obj(b).get("type") == "text" for b in blocks)):
                turn += 1
            if not isinstance(blocks, list):
                blocks = []
            for block in blocks:
                block = _obj(block)
                kind = block.get("type")
                if tag == "assistant" and kind == "tool_use":
                    key = _text(block.get("id"))
                    if key:
                        calls[key] = len(events)
                        pending[len(events)] = parent_id
                    if linked and key and uses[key] == 1:
                        linked_calls.add(key)
                        name = _text(block.get("name"))
                        cap.tool(len(events), name, _arguments(block.get("input")), (turn, parent))
                        if name in ("Agent", "Task"):
                            cap.agent(len(events))
                    events.append(_step("tool", "Tool call", parent=parent))
                elif tag == "user" and kind == "tool_result":
                    index = calls.get(_text(block.get("tool_use_id")))
                    failed = block.get("is_error", False)
                    state = "error" if failed is True else "ok" if failed is False else "unknown"
                    if index is None:
                        events.append(_step("tool", "Tool result", state, parent))
                    elif index in pending and pending[index] == parent_id and parent == events[index]["parent"]:
                        # Only the first result in the call's own scope can resolve it.
                        del pending[index]
                        events[index]["status"] = state
                        if linked:
                            cap.complete(index)
                elif tag == "assistant" and kind in ("text", "thinking", "redacted_thinking"):
                    info = ("message", "Agent reply") if kind == "text" else ("model", "Reasoning event")
                    events.append(_step(*info, "error" if row.get("error") else "ok", parent))
                if len(events) > _MAX_EVENTS:
                    raise Problem("Choose an export with at most 5000 steps.")
            # A response can span several assistant rows. Keep its first step
            # and the latest available usage, never the sum of the fragments.
            key = _text(message.get("id"))
            if tag == "assistant" and linked and key and (anchor < len(events) or key in requests):
                stats = _obj(message.get("usage"))
                if key in requests and (requests[key] is None or events[requests[key][0]]["parent"] != parent):
                    # A reused message ID across scopes cannot identify the owner.
                    requests[key] = None
                elif stats or key not in requests:
                    requests[key] = (requests[key][0] if key in requests else anchor, _claude_usage(stats))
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
    for request in requests.values():
        if request is not None:
            cap.usage(request[0], *request[1])
    cap.cache(cached)
    return cap.finish(trace)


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


def _otlp_arguments(value):
    if "stringValue" in value:
        return _arguments(value["stringValue"])
    # Retain OTLP type wrappers for a structured AnyValue. Object key order
    # is immaterial, but scalars of different types must never compare equal.
    entries = _obj(value.get("kvlistValue")).get("values")
    if isinstance(entries, list):
        pairs = {}
        for entry in entries:
            key, item = _text(_obj(entry).get("key")), _obj(_obj(entry).get("value"))
            if not key or key in pairs or not item:
                return None
            pairs[key] = item
        return pairs


# OpenInference uses the same transport with a different operation vocabulary.
# Never copy a span name, provider content or raw tool argument into a snapshot.
_OPENINFERENCE = {
    "AGENT": "invoke_agent", "TOOL": "execute_tool", "LLM": "chat",
    "EMBEDDING": "embeddings", "RETRIEVER": "retrieval",
    "CHAIN": "chain", "RERANKER": "rerank",
}
_OPERATIONS.update(chain=("other", "Chain"), rerank=("retrieval", "Reranker"))


def _semantic_fields(span, notes):
    attrs = span.get("attributes")
    values = {_text(a.get("key")): _obj(a.get("value")) for a in attrs if isinstance(a, dict)} if isinstance(attrs, list) else {}
    gen = _text(values.get("gen_ai.operation.name", {}).get("stringValue"))
    oi = _OPENINFERENCE.get(_text(values.get("openinference.span.kind", {}).get("stringValue")))
    if gen in _OPERATIONS and oi and oi != "chain" and _OPERATIONS[gen][0] != _OPERATIONS[oi][0]:
        notes.append("Conflicting span types. Check the tracing configuration.")
        return "", {}
    operation = gen if gen in _OPERATIONS else oi or ""
    if oi:
        for source, target in (
            ("llm.token_count.prompt", "gen_ai.usage.input_tokens"),
            ("llm.token_count.completion", "gen_ai.usage.output_tokens"),
            ("llm.token_count.prompt_details.cache_read", "gen_ai.usage.cache_read.input_tokens"),
            ("tool.name", "gen_ai.tool.name"),
        ):
            if source in values:
                values.setdefault(target, values[source])
        # input.value may be masked, partial or just a string. Only explicit
        # structured call arguments can establish equivalent invocations.
    return operation, values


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
    cap, cached = Capture(), []
    first, duration = spans[0][0], None
    if timed:
        # Subtract as integers before converting to milliseconds. Siblings may overlap.
        duration = (max(s[1] for s in spans) - first) / 1e6
    else:
        notes.append("Some timestamps are missing or invalid. Durations are unavailable.")
    for start, end, _, span in spans:
        operation, values = _semantic_fields(span, notes)
        if not operation:
            notes.append("Some spans have no recognized operation. Tool and model counts may be incomplete.")
        kind, label = _OPERATIONS.get(operation, ("other", "Span"))
        if kind == "model":
            inputs.append(_count(_number(values.get("gen_ai.usage.input_tokens", {}).get("intValue"))))
            outputs.append(_count(_number(values.get("gen_ai.usage.output_tokens", {}).get("intValue"))))
            read = _count(_number(values.get("gen_ai.usage.cache_read.input_tokens", {}).get("intValue")))
            cached.append(read if read is not None and inputs[-1] is not None and read <= inputs[-1] else None)
        parent_id = span.get("parentSpanId")
        parent = positions.get(_text(parent_id).lower())
        state = _status(span)
        root = parent_id in (None, "", "0" * 16)
        if root:
            roots.append(state)
        elif parent is None:
            notes.append("Some parent spans are missing.")
        if kind == "tool" and (root or parent is not None):
            name = _text(values.get("gen_ai.tool.name", {}).get("stringValue"))
            args = _otlp_arguments(values.get("gen_ai.tool.call.arguments", {}))
            cap.tool(len(events), name, args, parent)
        elif kind == "model" and operation != "embeddings" and (root or parent is not None):
            cap.usage(len(events), inputs[-1], outputs[-1], cached[-1])
        elif operation == "invoke_agent" and parent is not None:
            cap.agent(len(events))
        events.append(_step(kind, label, state, parent, (start - first) / 1e6 if timed else None, (end - start) / 1e6 if timed else None))
        if kind == "model":
            events[-1].update({k: n for k, n in (("inputTokens", inputs[-1]), ("outputTokens", outputs[-1])) if n is not None})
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
    cap.cache(_total(cached))
    return cap.finish(_trace("otlp", events, status, _total(inputs), _total(outputs), duration, list(dict.fromkeys(notes))))
