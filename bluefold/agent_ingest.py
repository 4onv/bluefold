"""Per-run structural capture. IDs are local, and no provider payload reaches SQLite."""

import json
import math
import re

from .harness_capture import Capture
from .trace_readers import _count, _otlp, _spans, _step, _total, _trace

KINDS = dict(agent="Agent run", tool="Tool call", model="Model call", other="Span", retrieval="Retrieval")
MAX_STEPS = 2000
LIMIT = 2 * 1024 * 1024


def _id(value):
    if not isinstance(value, str) or not re.fullmatch("[1-9][0-9]{0,8}", value):
        raise ValueError
    return value


def _ms(value):
    if type(value) not in (int, float) or not 0 <= value <= 1e10 or not math.isfinite(value):
        raise ValueError
    return value


def _graph(payload):
    nodes, edges, seen = [], [], set()
    if len(payload["nodes"]) > 256 or len(payload["edges"]) > 1024:
        raise ValueError
    for n in payload["nodes"]:
        key, label = _id(n["id"]), n["label"]
        if key in seen or not re.fullmatch(r"Start|End|Node [0-9]{1,6}", label):
            raise ValueError
        seen.add(key)
        nodes.append(dict(id=key, label=label))
    for edge in payload["edges"]:
        a, b = edge["from"], edge["to"]
        if a not in seen or b not in seen:
            raise ValueError
        edges.append({"from": a, "to": b})
    return dict(nodes=nodes, edges=edges)


class Probe:
    """One launch. Start and finish share an ordinal even if types arrive late."""

    def __init__(self):
        self.rows = {}
        self.graph = None
        self.lines = {}
        self.rejected = False

    def receive(self, data):
        packet = json.loads(data)
        if packet["type"] == "graph":
            self.graph = _graph(packet)
            for node in packet["nodes"]:
                if node["label"].startswith("Node "):
                    self._line(node["label"], node)
            return
        if packet["type"] != "span":
            raise ValueError
        row = packet["row"]
        key, parent, kind = _id(row["id"]), row["parent"], row["kind"]
        if (parent is None) != (key == "1") or key == parent:
            raise ValueError
        if parent is not None:
            _id(parent)
        running, status = row["running"], row["status"]
        if type(running) is not bool or status not in ("ok", "error", "unknown"):
            raise ValueError
        event = _step(kind, KINDS[kind], "unknown" if running else status, parent,
                      _ms(row["startMs"]), None if running else _ms(row["durationMs"]))
        if running:
            event["running"] = True
        alias = row.get("alias")
        if alias and re.fullmatch(r"(?:Tool|Node|Agent|Model|Retrieval) [0-9]{1,6}", alias):
            event["alias"] = alias
        for field in ("inputTokens", "outputTokens"):
            n = _count(row.get(field))
            if kind == "model" and n is not None:
                event[field] = n
        match = _id(row["match"]) if row.get("match") else None
        node = _id(row["node"]) if row.get("node") else None
        if key in self.rows:
            old = self.rows[key][0]
            if not old.get("running"):
                return
            if old["parent"] != parent:
                raise ValueError
        elif len(self.rows) >= MAX_STEPS:
            raise ValueError
        # Reject cycles, including those formed when an out-of-order parent arrives.
        cursor = parent
        while cursor is not None:
            if cursor == key:
                raise ValueError
            if cursor not in self.rows:
                break
            cursor = self.rows[cursor][0]["parent"]
        self.rows[key] = (event, match, node)
        if kind == "tool" and event.get("alias", "").startswith("Tool "):
            self._line(alias, row)

    def _line(self, alias, row):
        # This table is separate from the trace. Never persist source locations.
        line = row.get("definition")
        if type(line) is int and 1 <= line <= 524288 and len(self.lines) < MAX_STEPS:
            self.lines[alias] = line

    def snapshot(self, final=False):
        if not self.rows:
            return None
        positions = {key: i for i, key in enumerate(self.rows)}
        events, notes, steps, inputs, outputs = [], [], {}, [], []
        nodes = {item["id"] for item in self.graph["nodes"]} if self.graph else set()
        cap = Capture()
        for i, (event, match, node) in enumerate(self.rows.values()):
            parent = positions.get(event["parent"])
            e = dict(event, parent=parent)
            events.append(e)
            if final and e.pop("running", False):
                notes.append("Some steps did not report a finish.")
            if event["parent"] and parent is None:
                notes.append("Some parent spans are missing.")
            if node in nodes:
                steps[str(i)] = node
            if e["kind"] == "model":
                inputs.append(e.get("inputTokens"))
                outputs.append(e.get("outputTokens"))
                cap.usage(i, inputs[-1], outputs[-1])
            if e["kind"] == "tool" and match and parent is not None:
                cap.tool(i, "call", [match], parent)
            if e["kind"] == "agent" and parent is not None:
                cap.agent(i)
        root = events[positions["1"]] if "1" in positions else {}
        if root:
            root.update(label="Python process", kind="other")
        if not any(e["kind"] in ("model", "tool", "agent", "retrieval") for e in events):
            notes.append("No model, agent or tool steps identified. Check the adapter and entry point.")
        if self.rejected:
            notes.append("Some steps could not be collected. Measurements may be incomplete.")
        result = _trace("otlp", events, root.get("status", "unknown"), _total(inputs), _total(outputs),
                        root.get("durationMs"), list(dict.fromkeys(notes)))
        if self.graph:
            result["workflow"] = dict(self.graph, steps=steps)
        return cap.finish(result)


def binary_supported():
    try:
        from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import (
            ExportTraceServiceRequest,  # noqa: F401
        )
    except ImportError:
        return False
    return True


def _decode(data, binary):
    if not binary:
        return json.loads(data)["resourceSpans"]
    from google.protobuf.json_format import MessageToDict
    from google.protobuf.message import DecodeError
    from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import (
        ExportTraceServiceRequest,
    )

    try:
        request = ExportTraceServiceRequest.FromString(data)
    except DecodeError:
        raise ValueError from None
    # Generic protobuf JSON uses base64 for IDs. The OTLP JSON reader expects hex.
    spans = []
    for group in request.resource_spans:
        for scope in group.scope_spans:
            for span in scope.spans:
                row = MessageToDict(span, use_integers_for_enums=True)
                row.update(traceId=span.trace_id.hex(), spanId=span.span_id.hex(), parentSpanId=span.parent_span_id.hex())
                spans.append(row)
    return [{"scopeSpans": [{"spans": spans}]}]


class Exports:
    """One bounded receive window. Merge split batches before committing a trace."""

    def __init__(self):
        self.groups = {}
        self.size = 0
        self.snapshots = {}

    def receive(self, data, binary=False):
        groups = {}
        added = False
        for span in _spans(_decode(data, binary)):
            trace, key = span["traceId"].lower(), span["spanId"].lower()
            if trace not in groups:
                groups[trace] = self.groups.get(trace, {}).copy()
            existing = groups[trace].setdefault(key, span)
            if existing != span:
                raise ValueError
            added |= existing is span
        if not added:
            return
        if self.size + len(data) > 8 * LIMIT:
            raise ValueError
        merged = self.groups | groups
        if len(merged) > 100 or sum(map(len, merged.values())) > 5000:
            raise ValueError
        parsed = {}
        for trace, spans in groups.items():
            parsed[trace] = _otlp([{"scopeSpans": [{"spans": list(spans.values())}]}])
        self.size += len(data)
        self.groups.update(groups)
        for key, result in parsed.items():
            self.snapshots.pop(key, None)
            self.snapshots[key] = result

    def clear(self):
        self.groups.clear()
        self.snapshots.clear()
