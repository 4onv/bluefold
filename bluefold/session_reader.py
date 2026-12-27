"""Reduce a native session to structural steps. Project metadata never enters the trace."""

import json
from collections.abc import Iterable
from itertools import islice

from .engine import Problem
from .harness_capture import Capture
from .trace_readers import (
    INCOMPLETE,
    _arguments,
    _claude_usage,
    _count,
    _obj,
    _step,
    _text,
    _total,
    _trace,
)

_MAX_LINE = 4 * 1024 * 1024
_MAX_SIZE = 64 * 1024 * 1024
_FORMAT = "Choose a native Codex or Claude Code session with recorded activity."
_BAD_ROW = "Cannot read this session. Check the local JSONL file."


def session_project(provider: str, lines: Iterable[bytes]) -> str | None:
    """Use the first recorded working directory, never tool arguments or conversation text."""
    remaining = 128 * 1024
    for line in islice(lines, 256):
        remaining -= len(line)
        if remaining < 0:
            break
        try:
            row = _obj(json.loads(line.decode("utf-8-sig")))
        except (ValueError, RecursionError):
            continue
        tag = row.get("type")
        if provider == "codex" and tag in ("session_meta", "turn_context"):
            cwd = _obj(row.get("payload")).get("cwd")
        elif provider == "claude" and tag in ("user", "assistant", "system") and _text(row.get("sessionId")):
            cwd = row.get("cwd")
        else:
            continue
        if isinstance(cwd, str) and 0 < len(cwd) <= 4096 and cwd.isprintable():
            return cwd
    return None


def _rows(lines):
    size = 0
    partial = False
    for index, line in enumerate(lines):
        if not isinstance(line, bytes):
            raise Problem(_BAD_ROW)
        size += len(line)
        if len(line) > _MAX_LINE or size > _MAX_SIZE or index >= 100_000:
            raise Problem("Choose a session up to 64 MiB and 100,000 lines, with at most 4 MiB per line.")
        if not line.strip():
            continue
        if partial:
            raise Problem(_BAD_ROW)
        try:
            row = json.loads(line.decode("utf-8-sig"))
        except (ValueError, RecursionError) as error:
            # A live writer may have stopped midway through a JSON object or UTF-8 character.
            truncated = (isinstance(error, json.JSONDecodeError) and
                         (error.pos == len(error.doc) or error.msg.startswith("Unterminated string")))
            if isinstance(error, UnicodeDecodeError):
                truncated = error.reason == "unexpected end of data"
            if truncated and line.lstrip().startswith(b"{") and not line.endswith(b"\n"):
                partial = True
                continue
            raise Problem(_BAD_ROW) from None
        if not isinstance(row, dict) or not isinstance(row.get("type"), str):
            raise Problem(_BAD_ROW)
        yield row
    if partial:
        yield None


class _Session:
    def __init__(self):
        self.events = []
        self.capture = Capture()
        self.session = None
        self.calls = {}
        self.pending = set()
        self.status = "unknown"
        self.inputs = self.outputs = self.duration = self.cached = None

    def identify(self, key):
        if not _text(key):
            return
        if self.session and self.session != key:
            raise Problem("A session file contains multiple session IDs.")
        self.session = key

    def add(self, *args):
        if len(self.events) >= 5000:
            raise Problem("Choose a session with at most 5000 steps.")
        self.events.append(_step(*args))
        return len(self.events) - 1

    def call(self, key, label, parent=None):
        previous = self.calls.get(_text(key))
        if previous in self.pending:
            return
        index = self.add("tool", label, "unknown", parent)
        self.pending.add(index)
        if _text(key):
            self.calls[key] = index
            # A reused ID may be a repeated snapshot of an earlier activity.
            if previous is None:
                return index

    def result(self, key, status, parent=None):
        index = self.calls.get(_text(key))
        if index is None:
            index = self.add("tool", "Tool result", "unknown", parent)
            if _text(key):
                self.calls[key] = index
        if index in self.pending:
            if parent == self.events[index]["parent"]:
                self.capture.complete(index)
            self.pending.remove(index)
        # A rollout can record both a typed completion and a text-only output.
        # The latter must not erase an earlier explicit error or exit code.
        if status == "error" or self.events[index]["status"] == "unknown":
            self.events[index]["status"] = status

    def finish(self, provider):
        if not self.events:
            raise Problem(_FORMAT)
        notes = []
        if self.pending:
            notes.append("Some tools have no result.")
            if self.status == "ok":
                self.status = "unknown"
        if self.status == "unknown":
            # A live tail can retain cumulative counters for earlier turns only.
            self.inputs = self.outputs = self.duration = None
            notes.append(INCOMPLETE)
        elif self.cached is not None:
            self.capture.cache(self.cached)
        return self.capture.finish(_trace(provider, self.events, self.status, self.inputs, self.outputs, self.duration, notes))


def _tool_status(item):
    status, code = item.get("status"), item.get("exit_code")
    if (item.get("error") is not None or item.get("is_error") is True or item.get("success") is False
            or status in ("failed", "error", "declined", "cancelled", "canceled") or type(code) is int and code != 0):
        return "error"
    if status in ("completed", "success", "succeeded") or type(code) is int and code == 0 or item.get("success") is True:
        return "ok"
    return "unknown"


def _output_status(item):
    status = _tool_status(item)
    # Older shell outputs wrap the result in a JSON string. Use only its exit
    # metadata. Searching the command's free text would misread quoted statuses.
    output = item.get("output")
    if status == "unknown" and isinstance(output, str) and output.startswith("{"):
        try:
            data = _obj(json.loads(output))
        except (ValueError, RecursionError):
            return status
        if "output" in data:
            return _tool_status(_obj(data.get("metadata")))
    return status


def _codex_call(trace, item, turn, scope):
    kind, name = item["type"], _text(item.get("name"))
    command = kind == "local_shell_call" or name in ("shell", "shell_command", "exec_command")
    index = trace.call(item.get("call_id"), "Command" if command else "Tool call", turn)
    if index is None:
        return
    if kind == "function_call":
        arguments = _arguments(item.get("arguments"))
        if name == "spawn_agent":
            trace.capture.agent(index)
    elif kind == "custom_tool_call":
        arguments = item.get("input")
    else:
        name, arguments = "local_shell", item.get("action")
    if name.strip():
        identity = json.dumps([kind, _text(item.get("namespace")), name])
        trace.capture.tool(index, identity, arguments, scope=scope)


def _codex(rows):
    trace = _Session()
    turn = None
    scope = 0
    durations = []
    native = False
    requests = set()
    for row in rows:
        if row is None:
            trace.status = "unknown"
            break
        tag, item = row["type"], _obj(row.get("payload"))
        kind = item.get("type")
        if tag in ("event_msg", "response_item") and not _text(kind):
            raise Problem(_BAD_ROW)
        if tag == "session_meta":
            trace.identify(item.get("id") or item.get("session_id"))
            native = bool(trace.session or _text(item.get("cwd")))
        elif tag == "token_usage_record" or tag == "event_msg" and kind == "token_count":
            # Two representations of the same cumulative counters, including cached input.
            if tag == "token_usage_record":
                totals, last = item.get("thread_token_usage"), _obj(item.get("usage"))
            else:
                info = _obj(item.get("info"))
                totals, last = info.get("total_token_usage"), _obj(info.get("last_token_usage"))
            if isinstance(totals, dict):
                trace.inputs = _count(totals.get("input_tokens"))
                trace.outputs = _count(totals.get("output_tokens"))
                trace.cached = _count(totals.get("cached_input_tokens"))
                # The running totals identify an update, not a request size. A
                # repeated snapshot or the other representation must count once.
                key = trace.inputs, trace.outputs
                if last and None not in key and any(key) and key not in requests and len(requests) < 5000:
                    incoming, outgoing = _count(last.get("input_tokens")), _count(last.get("output_tokens"))
                    if incoming is not None or outgoing is not None:
                        requests.add(key)
                        trace.capture.usage(turn, incoming, outgoing, _count(last.get("cached_input_tokens")))
        elif tag == "event_msg":
            if kind in ("task_started", "turn_started"):
                turn = trace.add("agent", "Turn")
                scope += 1
                trace.calls.clear()
                trace.status = "unknown"
                trace.inputs = trace.outputs = trace.cached = None
            elif kind in ("task_complete", "turn_complete", "turn_aborted", "task_aborted", "turn_failed"):
                trace.status = "ok" if kind in ("task_complete", "turn_complete") and item.get("error") is None else "error"
                if turn is not None:
                    trace.events[turn]["status"] = trace.status
                trace.add("agent", "Turn end", trace.status, turn)
                durations.append(_count(item.get("duration_ms")))
                turn = None
                scope += 1
            elif kind == "error":
                trace.status = "error"
                trace.add("other", "Runtime error", "error", turn)
            elif kind == "user_message":
                scope += 1
                trace.status = "unknown"
                trace.add("message", "User input", "ok", turn)
            elif kind in ("exec_command_end", "mcp_tool_call_end", "patch_apply_end"):
                trace.result(item.get("call_id"), _tool_status(item), turn)
            elif kind == "item_completed":
                completed = _obj(item.get("item"))
                if completed.get("type") == "UserMessage":
                    scope += 1
                    trace.status = "unknown"
                    trace.add("message", "User input", "ok", turn)
                elif completed.get("type") in ("CommandExecution", "McpToolCall", "FileChange", "DynamicToolCall"):
                    trace.result(completed.get("id"), _tool_status(completed), turn)
        elif tag == "response_item":
            trace.status = "unknown"
            if kind == "message" and item.get("role") == "assistant":
                trace.add("message", "Agent reply", "ok", turn)
            elif kind == "message" and item.get("role") == "user":
                scope += 1
            elif kind == "reasoning":
                trace.add("model", "Reasoning event", "ok", turn)
            elif kind in ("function_call", "custom_tool_call", "local_shell_call"):
                _codex_call(trace, item, turn, scope)
            elif kind in ("function_call_output", "custom_tool_call_output"):
                trace.result(item.get("call_id"), _output_status(item), turn)
            elif kind == "web_search_call":
                trace.add("retrieval", "Web search", _tool_status(item), turn)
        elif tag in ("assistant", "user", "thread.started", "turn.started"):
            raise Problem(_FORMAT)
    if not native:
        raise Problem(_FORMAT)
    if trace.status != "unknown" and turn is None:
        # Do not count idle time between interactive turns as execution time.
        trace.duration = _total(durations)
    return trace.finish("codex")


def _claude(rows):
    trace = _Session()
    usage = {}
    anchors = {}
    turn = 0
    for row in rows:
        if row is None:
            trace.status = "unknown"
            break
        tag = row["type"]
        if tag in ("session_meta", "response_item", "event_msg", "result"):
            raise Problem(_FORMAT)
        if tag not in ("assistant", "user"):
            continue
        trace.identify(row.get("sessionId"))
        message = _obj(row.get("message"))
        if not message or message.get("role", tag) != tag:
            raise Problem(_BAD_ROW)
        trace.status = "unknown"
        blocks = message.get("content")
        if isinstance(blocks, str):
            blocks = [{"type": "text"}]
        if not isinstance(blocks, list):
            raise Problem(_BAD_ROW)
        parent = trace.calls.get(_text(row.get("parent_tool_use_id")))
        linked = row.get("parent_tool_use_id") is None or parent is not None
        first = len(trace.events)
        if tag == "assistant":
            # One API response can occupy several transcript rows with the same ID.
            key = _text(message.get("id")) or _text(row.get("requestId")) or len(usage)
            stats = _obj(message.get("usage"))
            if stats or key not in usage:
                usage[key] = _claude_usage(stats)
            if len(usage) > 5000:
                raise Problem("Choose a session with at most 5000 steps.")
            if row.get("isApiErrorMessage") or row.get("error"):
                trace.status = "error"
                trace.add("other", "Runtime error", "error", parent)
            elif message.get("stop_reason") in ("end_turn", "stop_sequence"):
                trace.status = "ok"
        for block in blocks:
            block = _obj(block)
            kind = block.get("type")
            if tag == "assistant" and kind == "tool_use":
                index = trace.call(block.get("id"), "Tool call", parent)
                if linked and index is not None:
                    name = _text(block.get("name"))
                    trace.capture.tool(index, name, _arguments(block.get("input")), scope=(turn, parent))
                    if name in ("Agent", "Task"):
                        trace.capture.agent(index)
            elif tag == "user" and kind == "tool_result":
                failed = block.get("is_error", False)
                trace.result(block.get("tool_use_id"), "error" if failed is True else "ok" if failed is False else "unknown", parent)
            elif kind == "text":
                if tag == "user" and parent is None:
                    turn += 1
                label = "Agent reply" if tag == "assistant" else "User input"
                trace.add("message", label, "error" if trace.status == "error" else "ok", parent)
            elif tag == "assistant" and kind in ("thinking", "redacted_thinking"):
                trace.add("model", "Reasoning event", "ok", parent)
        if tag == "assistant" and linked and len(trace.events) > first:
            anchors.setdefault(key, first)
    if not trace.session:
        raise Problem(_FORMAT)
    trace.inputs = _total([pair[0] for pair in usage.values()])
    trace.outputs = _total([pair[1] for pair in usage.values()])
    trace.cached = _total([pair[2] for pair in usage.values()])
    for key, (incoming, outgoing, cached) in usage.items():
        if isinstance(key, str) and (incoming is not None or outgoing is not None):
            trace.capture.usage(anchors.get(key), incoming, outgoing, cached)
    return trace.finish("claude")


def read_session(provider: str, lines: Iterable[bytes]) -> dict:
    """Read a selected native JSONL transcript without retaining prompts or provider metadata."""
    if provider == "codex":
        return _codex(_rows(lines))
    if provider == "claude":
        return _claude(_rows(lines))
    raise Problem("Choose Codex or Claude Code.")
