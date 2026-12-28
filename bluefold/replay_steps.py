"""Align recorded steps without executing a tool or comparing private content.

"Same" describes the visible fields in a record only. Labels can be generic,
statuses can be unknown, and aliases like Tool 1 have scope within one run.
A difference in recorded order cannot establish causation or task success.
"""

_MAX_STEPS = 5000
_MAX_CELLS = 500_000
_BAND = 64
_GAP = 2
_PAIR, _REMOVE, _ADD = range(3)
_FIELDS = ("kind", "label", "status")


def _unavailable(reason):
    return dict(status="unavailable", reason=reason, firstDifference=None, rows=[])


def _valid(events):
    for event in events:
        if not isinstance(event, dict) or event.get("running"):
            return False
        if event.get("kind") not in ("agent", "tool", "model", "message", "retrieval", "other"):
            return False
        label = event.get("label")
        if not isinstance(label, str) or not 1 <= len(label) <= 256 or event.get("status") not in ("ok", "error", "unknown"):
            return False
        parent = event.get("parent")
        if parent is not None and (type(parent) is not int or not 0 <= parent < len(events)):
            return False

    # OTLP parents can arrive after their children. Detect cycles without
    # recursion, even for a long chain ordered from leaf to root.
    done = set()
    for i in range(len(events)):
        chain = set()
        cursor = i
        while cursor is not None and cursor not in done:
            if cursor in chain:
                return False
            chain.add(cursor)
            cursor = events[cursor].get("parent")
        done.update(chain)
    return True


def _align(a, b):
    """Find a minimum-cost sequence of paired steps and gaps, or decline.

    An exact match costs zero. Prefer a status update to a renamed step and
    a renamed step to changing kind. Two gaps cost more than any one edit.
    """
    n, m = len(a), len(b)
    if not n or not m:
        return [(i, None) for i in range(n)] + [(None, j) for j in range(m)]
    # Long, mostly identical runs only need the diagonal band. Leaving the
    # band costs at least BAND + 1 gaps. Decline if optimality is uncertain.
    band = max(n, m) if n * m <= _MAX_CELLS else _BAND
    if abs(n - m) > band:
        return None
    links, previous = [], {}
    inf = (n + m + 1) * _GAP
    for i in range(n + 1):
        path, costs = bytearray(), {}
        for j in range(max(0, i - band), min(m, i + band) + 1):
            if not i or not j:
                costs[j] = (i + j) * _GAP
                path.append(_REMOVE if i else _ADD)
                continue
            x, y = a[i - 1], b[j - 1]
            edit = 3 if x[0] != y[0] else 2 if x[1] != y[1] else int(x[2] != y[2])
            pair = previous[j - 1] + edit
            remove = previous.get(j, inf) + _GAP
            add = costs.get(j - 1, inf) + _GAP
            best = costs[j] = min(pair, remove, add)
            path.append(_PAIR if pair == best else _REMOVE if remove == best else _ADD)
        links.append(path)
        previous = costs
    if band < max(n, m) and costs[m] > band * _GAP:
        return None

    i, j = n, m
    pairs = []
    while i or j:
        move = links[i][j - max(0, i - band)]
        if move != _ADD:
            i -= 1
        if move != _REMOVE:
            j -= 1
        pairs.append((None if move == _ADD else i, None if move == _REMOVE else j))
    return pairs[::-1]


def _pairs(before, after):
    a, b = [[tuple(event[k] for k in _FIELDS) for event in events] for events in (before, after)]
    # Match identical ends first for stable alignment of repeated steps.
    start = tail = 0
    limit = min(len(a), len(b))
    while start < limit and a[start] == b[start]:
        start += 1
    while start + tail < limit and a[-1 - tail] == b[-1 - tail]:
        tail += 1
    middle = _align(a[start:len(a) - tail], b[start:len(b) - tail])
    if middle is None:
        return None
    pairs = [(i, i) for i in range(start)]
    pairs.extend((None if i is None else i + start, None if j is None else j + start) for i, j in middle)
    pairs.extend((len(a) - k, len(b) - k) for k in range(tail, 0, -1))
    return pairs


def compare(before, after):
    """Return zero-based indices only. No labels, timings or caller data leave the comparison."""
    for record in (before, after):
        if record.get("answerOnly") or record.get("promptTrial"):
            return _unavailable("Answer-only results have no recorded execution steps.")
        if (record.get("workflowId") or record.get("reproductionId")) and not record.get("workflowSteps"):
            return _unavailable("The workflow reported totals only. Supply recorded steps to compare calls.")
        events = record.get("events")
        if not isinstance(events, list) or not events:
            return _unavailable("Both runs need recorded execution steps.")
        if len(events) > _MAX_STEPS:
            return _unavailable("Choose runs with at most 5,000 steps each.")
        if record.get("steps", len(events)) != len(events) or not _valid(events):
            return _unavailable("The recorded steps are incomplete or invalid.")

    left, right = before["events"], after["events"]
    pairs = _pairs(left, right)
    if pairs is None:
        return _unavailable("These long traces differ too much to align reliably. Compare shorter recordings.")
    # Compare aligned parents, not raw ordinals. A removed parent must not
    # match a root, even though both would otherwise map to None.
    parents = {i: j for i, j in pairs if i is not None and j is not None}
    rows, first = [], None
    for i, j in pairs:
        fields = []
        if i is None:
            change = "added"
        elif j is None:
            change = "removed"
        else:
            a, b = left[i], right[j]
            fields = [key.title() for key in _FIELDS if a[key] != b[key]]
            if "parent" in a and "parent" in b:
                aligned_parent = None if a["parent"] is None else parents.get(a["parent"], -1)
                if aligned_parent != b["parent"]:
                    fields.append("Parent")
            change = "changed" if fields else "same"
        if change != "same" and first is None:
            first = len(rows)
        rows.append(dict(before=i, after=j, change=change, fields=fields))
    return dict(status="available", reason=None, firstDifference=first, rows=rows)
