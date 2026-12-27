"""Read-only, project-local diagnostics for a filtered Monitor snapshot."""

from collections import defaultdict
from statistics import median

from . import agent_metrics, harness, traces
from .engine import Problem
from .local_checks import findings

_LIMIT = 100
_PRIORITY = (
    "task_mismatch", "failed_task", "runtime_error", "retrieval_error", "step_error", "repeated_errors", "reply_after_error", "tool_error",
    "token_outlier", "duration_outlier", "slow_tool", "incomplete", "tool_recovery",
)


def _selected(db, selection):
    if selection is None:
        if db:
            for key, in db.execute("SELECT id FROM traces ORDER BY rowid DESC LIMIT ?", (_LIMIT,)):
                yield traces.read(db, key)
        return
    if not isinstance(selection, list) or len(selection) > _LIMIT:
        raise Problem("Select at most 100 traces")
    seen = set()
    for ref in selection:
        if not isinstance(ref, dict) or not isinstance(ref.get("id"), str) or type(ref.get("revision")) is not int:
            raise Problem("Select traces by id and revision")
        key = ref["id"]
        if key in seen:
            raise Problem("Select each trace only once")
        seen.add(key)
        yield traces.read(db, key, ref["revision"])


def _outliers(records):
    # Compare like with like. A missing measurement never enters the reference sample.
    peers = defaultdict(list)
    for t in records:
        cohort = (t["source"], t["version"], t["example"], bool(t.get("answerOnly")))
        peers[cohort].append(t)
    for cohort in peers.values():
        for field, code, title, unit, check in (
            ("tokens", "token_outlier", "High token use", "tokens", "Compare the input and output counts with similar tasks."),
            ("durationMs", "duration_outlier", "Long runtime", "ms", "Compare the timeline with similar tasks and look for waiting time."),
        ):
            measured = [t[field] for t in cohort if t.get(field) is not None]
            if len(measured) < 5:
                continue
            typical = median(measured)
            if typical <= 0:
                continue
            for t in cohort:
                value = t.get(field)
                if value is not None and value >= max(1000, 3 * typical):
                    detail = f"{value:,} {unit} vs. a median of {typical:,} {unit} across {len(measured)} comparable records."
                    yield t["id"], dict(code=code, title=title, detail=detail, nextCheck=check, steps=[])


def report(project, selection=None):
    """Return finite measurements and evidence references, never user text or event bodies."""
    groups = {}
    patterns = {}
    records = []
    unknown_tools = 0

    def include(key, item):
        group = groups.setdefault(item["code"], dict(code=item["code"], title=item["title"], cases=[]))
        group["cases"].append(dict(id=key, detail=item["detail"], nextCheck=item["nextCheck"], steps=item["steps"]))

    with traces.store(project) as db:
        for trace in _selected(db, selection):
            # Discard each event list before loading the next large trace.
            record = traces.summary(trace)
            if record.get("inputTokens") is not None and record.get("outputTokens") is not None:
                record["tokens"] = record["inputTokens"] + record["outputTokens"]
            records.append(record)
            unknown_tools += sum(e["kind"] == "tool" and e["status"] == "unknown" for e in trace["events"])
            for item in findings(trace):
                include(trace["id"], item)
            if trace.get("harness"):
                for item in harness.diagnose(trace)["findings"]:
                    group = patterns.setdefault(item["code"], dict(code=item["code"], title=item["title"], cases=[]))
                    group["cases"].append(dict(id=trace["id"], detail=item["detail"]))

    for key, item in _outliers(records):
        include(key, item)

    metrics = agent_metrics.measurements(records)
    metrics.update(
        toolCalls=sum(t["toolCalls"] for t in records), toolErrors=sum(t["toolErrors"] for t in records),
        unknownTools=unknown_tools, answerOnly=sum(bool(t.get("answerOnly")) for t in records),
        runtimeErrors=sum(t["status"] == "error" and not t.get("answerOnly") for t in records),
    )
    priority = {code: index for index, code in enumerate(_PRIORITY)}
    return dict(count=len(records), metrics=metrics, harness=sorted(patterns.values(), key=lambda p: -len(p["cases"])),
                findings=sorted(groups.values(), key=lambda group: priority.get(group["code"], len(priority))))
