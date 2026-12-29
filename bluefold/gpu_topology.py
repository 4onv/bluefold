"""Single-host GPU path matrix, directional traffic trends and controlled TP experiments."""

import re
from collections import deque
from dataclasses import dataclass, field
from statistics import median

_GPU = re.compile(r"GPU(0|[1-9][0-9]{0,4})")
_LINK = re.compile(r"NV[1-9][0-9]{0,2}|PIX|PXB|PHB|NODE|SYS")
# Prefer a group with fewer slow crossings. This is a placement heuristic, never measured throughput.
_ORDER = {"PIX": 4, "PXB": 3, "PHB": 2, "NODE": 1, "SYS": 0}
_TRAFFIC = ("nvlinkTxGBs", "nvlinkRxGBs", "pcieTxGBs", "pcieRxGBs")


def matrix(raw, indices):
    """Validate both directions against the complete inventory. Drop NIC names and affinity details."""
    if not raw or len(raw) > 65_536:
        return None
    try:
        lines = iter(line.split() for line in raw.decode().splitlines() if line.strip())
        header = next(lines)
    except (UnicodeError, StopIteration):
        return None
    ids = ["GPU" + i for i in indices]
    n = len(ids)
    if (not 2 <= n <= 64 or set(header[:n]) != set(ids)
            or any(_GPU.fullmatch(item) for item in header[n:])):
        return None
    rows = {}
    order = [header.index(gpu) + 1 for gpu in ids]
    for row in lines:
        if not _GPU.fullmatch(row[0]):
            continue
        if row[0] not in ids or row[0] in rows or len(row) <= n:
            return None
        rows[row[0]] = [row[i] for i in order]
    if rows.keys() != set(ids):
        return None
    links = [rows[gpu] for gpu in ids]
    for i, row in enumerate(links):
        for j, path in enumerate(row):
            if path != links[j][i] or (path != "X" if i == j else not _LINK.fullmatch(path)):
                return None
    return links


def _rank(path):
    return (5, int(path[2:])) if path.startswith("NV") else (_ORDER[path], 0)


def _group(links, width):
    """Greedy placement from each seed. Maximize the weakest paths, then break ties by ordinal."""
    n = len(links)
    if width == 1:
        return [0]
    if width == n:
        return list(range(n))
    ranks = [[_rank(p) if i != j else None for j, p in enumerate(row)] for i, row in enumerate(links)]
    groups = set()
    for seed in range(n):
        group = [seed]
        peers = {i: ranks[seed][i] for i in range(n) if i != seed}
        while len(group) < width:
            best = max(peers, key=peers.get)
            group.append(best)
            del peers[best]
            peers = {i: min(score, ranks[best][i]) for i, score in peers.items()}
        groups.add(tuple(sorted(group)))

    def score(group):
        return sorted(ranks[i][j] for i in group for j in group if i < j)

    return list(max(sorted(groups), key=score))


def _plan(devices, links, tp, pp):
    if not links:
        return None, "A complete path matrix is required to choose a local group."
    if any(d["architecture"]["status"] in {"partition", "capacity"} for d in devices):
        return None, "Check partitions and visible capacity before planning full-device placement."
    if not tp:
        return None, "Read the engine’s tensor parallel size to plan a comparison."
    if pp not in (None, 1) or tp > len(devices):
        return None, "This plan covers one host and one pipeline stage. Verify the distributed rank map separately."
    if len({(d["name"], d["totalMemoryMiB"]) for d in devices}) != 1 or not devices[0]["totalMemoryMiB"]:
        return None, "Use matching boards with known memory capacity to isolate the effect of tensor parallelism."
    # Choose the largest proper divisor to narrow the group, or a pair for an initial scale-out test.
    width = next((k for k in range(tp // 2, 0, -1) if tp % k == 0), 2)
    group = _group(links, width)
    paths = [links[i][j] for i in group for j in group if i < j]
    peers = [devices[i]["index"] for i in group]
    weakest = min(paths, key=_rank) if paths else None
    if width == 1:
        change = "Try one GPU to remove tensor parallel transfers if the weights, runtime and KV cache fit."
    elif width < tp:
        change = "Try fewer ranks to reduce collective fan-out. Budget additional memory per rank before launching."
    else:
        change = "Test whether sharding across a pair offsets the extra collective traffic."
    return dict(current=tp, candidate=width, group=peers, weakest=weakest, experiment=change,
                verification="Match prompts, precision, KV policy, warmup and concurrency. Compare P95 and tokens/s at "
                "the same load, retain every pass and check per-GPU throughput and memory. Repeat the sweep."), None


def _trend(points):
    """Compare six matched host-wide TX sums with token latency, with no gap filling."""
    if len(points) < 6:
        return None
    for key, name in (("nvlinkTxGBs", "NVLink"), ("pcieTxGBs", "PCIe")):
        if any(p[key] is None or p["ms"] is None for p in points):
            continue
        tx, ms = ([p[k] for p in points] for k in (key, "ms"))
        x, y = median(tx[:3]), median(ms[:3])
        # Reject tiny changes, a single spike, and signals that alternate across polls.
        if sum(a - x >= max(.1, .25 * x) and b - y >= max(1, .25 * y)
               for a, b in zip(tx[3:], ms[3:], strict=True)) >= 2:
            return dict(link=name, txBefore=x, txAfter=median(tx[3:]), msBefore=y, msAfter=median(ms[3:]))
    return None


@dataclass
class Monitor:
    """A short-lived session cache. Never expose mutable cached matrix rows to callers."""

    inventory: tuple | None = None
    checked: int = 0
    links: list | None = None
    source: tuple | None = None
    points: deque = field(default_factory=lambda: deque(maxlen=6))

    def sample(self, devices, engine, state, at, query):
        devices = sorted(devices, key=lambda d: int(d["index"]))
        ids = [d["index"] for d in devices]
        inventory = tuple((d["index"], d["uuid"], d["driver"], d["name"], d["totalMemoryMiB"],
                           d["architecture"]["status"]) for d in devices)
        if self.inventory != inventory or not 0 <= at - self.checked < 60_000:
            self.links = matrix(query(), ids) if len(ids) > 1 else None
            self.checked, self.inventory = at, inventory
        settings = (engine or {}).get("settings", {})
        tp, pp = settings.get("tensorParallel"), settings.get("pipelineParallel")
        plan, reason = _plan(devices, self.links, tp, pp)
        if not self.links:
            reason = ("At least two visible GPUs are needed." if len(devices) < 2 else
                      "A complete matrix could not be matched. Check nvidia-smi topo -m on the selected host.")
        traffic = []
        for d in devices:
            usable = d["architecture"]["status"] not in {"partition", "capacity"}
            traffic.append(dict(index=d["index"], **{k: d.get(k) if usable else None for k in _TRAFFIC}))
        state = state or {}
        source = (inventory, self.links, tp, pp, state.get("source"))
        if (self.source != source or not tp or tp < 2 or not plan or not state.get("source")
                or state.get("counterReset") or self.points and not 0 < at - self.points[-1]["at"] <= 75_000):
            self.points.clear()
        self.source = source
        point = dict(at=at, ms=(engine or {}).get("metrics", {}).get("tpotP95Ms"))
        for key in ("nvlinkTxGBs", "pcieTxGBs"):
            values = [row[key] for row in traffic]
            point[key] = sum(values) if values and None not in values else None
        self.points.append(point)
        return dict(indices=ids, matrix=[r.copy() for r in self.links] if self.links else None,
                    sampledAt=self.checked, traffic=traffic, trend=_trend(self.points), plan=plan, note=reason)
