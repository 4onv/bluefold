"""Reduce transient provider data to local step relationships and usage counters."""

import json


def _count(value):
    return value if type(value) is int and 0 <= value < 2**53 else None


def _cache(value, inputs):
    cached = _count(value)
    return cached if inputs is not None and cached is not None and cached <= inputs else None


def owners_by_step(events, agents):
    # The request issuing an Agent tool belongs to the caller. Only its descendants
    # count as child work. Cache the closest ancestor even for out-of-order OTLP spans.
    owners = {}
    for i in range(len(events)):
        path, node = [], i
        while node is not None and node not in owners:
            owners[node] = None  # Unresolved parent chains cannot establish delegation.
            path.append(node)
            parent = events[node]["parent"]
            if parent in agents:
                owners[node] = parent
                break
            node = parent
        owner = owners.get(node)
        for step in path:
            owners[step] = owner
    return owners


class Capture:
    """One reader invocation. Never return names, arguments, identifiers or their fingerprints."""

    def __init__(self):
        self._last = {}
        self._completed = set()
        self._comparable = set()
        self._repeats = []
        self._agents = set()
        self._requests = []
        self._cached = None

    def tool(self, index, name, arguments, scope=None, *, ordered=True):
        if (not isinstance(name, str) or not name.strip() or not isinstance(arguments, (dict, list, str))
                or type(index) is not int or index in self._comparable):
            return
        if isinstance(arguments, str) and not arguments.strip():
            return
        try:
            # Normalize object key order only. Keep array order, types and every value significant.
            args = json.dumps(arguments, sort_keys=True, allow_nan=False, separators=(",", ":"))
            key = scope, name, args
            previous = self._last.get(key)
        except (ValueError, TypeError, RecursionError):
            return
        if previous is not None:
            self._repeats.append(dict(previous=previous, step=index, ordered=ordered and previous in self._completed))
        self._last[key] = index
        self._comparable.add(index)

    def complete(self, index):
        if index in self._comparable:
            self._completed.add(index)

    def usage(self, step, inputs, outputs, cached=None):
        inputs, outputs = _count(inputs), _count(outputs)
        if len(self._requests) < 5000:
            self._requests.append(dict(step=step, inputTokens=inputs, outputTokens=outputs,
                                       cachedTokens=_cache(cached, inputs)))

    def cache(self, cached):
        self._cached = _count(cached)

    def agent(self, index):
        self._agents.add(index)

    def finish(self, trace):
        events = trace["events"]

        def valid(index):
            return type(index) is int and 0 <= index < len(events)

        comparable = sorted(i for i in self._comparable if valid(i) and events[i]["kind"] == "tool")
        agents = sorted(i for i in self._agents if valid(i))
        if agents and trace["source"] == "otlp":
            # A server or workflow can wrap the top-level agent. Only a nested
            # invocation has another agent on its parent chain.
            runs = {i for i, event in enumerate(events) if event["label"] == "Agent run"}
            owners = owners_by_step(events, runs)
            agents = [i for i in agents if owners[i] is not None]
        cached = _cache(self._cached, trace.get("inputTokens"))
        if not comparable and not agents and not self._requests and cached is None:
            return trace
        for request in self._requests:
            if not valid(request["step"]):
                request["step"] = None
        links = []
        for link in self._repeats:
            a, b = link["previous"], link["step"]
            if not valid(a) or not valid(b) or a >= b:
                continue
            if trace["source"] == "otlp":
                # File order alone cannot distinguish a retry from concurrent calls.
                start, end = events[a]["startMs"], events[b]["startMs"]
                duration = events[a]["durationMs"]
                link["ordered"] = None not in (start, end, duration) and start < end and start + duration <= end
            links.append(link)
        trace["harness"] = dict(comparable=comparable, repeats=links, requests=self._requests,
                                agents=agents, cachedTokens=cached)
        self._last.clear()
        return trace
