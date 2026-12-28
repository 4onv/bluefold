"""Deterministic observations about one normalized trace. Never score from events."""

from .repeats import judge


def _reply(trace, event):
    # The built-in example labels only replies as messages. Workflows run
    # on those same inputs still need an explicit role for each message.
    sample = trace.get("source") == "bluefold" and trace.get("example") and not trace.get("workflowSteps")
    return event["kind"] == "message" and event["status"] == "ok" and (event.get("label") == "Agent reply" or sample)


def _after_error(trace, failed, last_tool):
    """Find a related step without crossing turns or assuming parallel spans ran in sequence."""
    events = trace["events"]
    error = events[failed]
    for index in range(failed + 1, len(events)):
        event = events[index]
        if event.get("label") in ("User input", "Turn", "Turn end", "Run result", "Session start"):
            break
        if event.get("parent") != error.get("parent") or event["status"] != "ok":
            continue
        if trace.get("source") == "otlp" or error.get("startMs") is not None:
            start, duration, next_start = error.get("startMs"), error.get("durationMs"), event.get("startMs")
            if None in (start, duration, next_start) or start + duration > next_start:
                continue
        if event["kind"] == "tool" or failed == last_tool and _reply(trace, event):
            return index


def findings(trace: dict) -> list[dict]:
    """Use only structured metadata and return zero-based links into the original event list."""
    results = []

    def add(code, title, detail, next_check, kind, steps):
        results.append(dict(code=code, title=title, detail=detail, nextCheck=next_check, kind=kind, steps=steps[-5:]))

    events = trace.get("events", [])
    status = trace.get("status", "unknown")
    if trace.get("capped"):
        add("truncated_answer", "Response cut short", "The recorded response ended before completion.",
            "Check the output limit and score a new response on the same input.", "workflow", [])
    elif judge(trace.get("outcome", "unknown"), trace.get("verdict")) == "fail":
        message = next((i for i in reversed(range(len(events))) if events[i]["kind"] == "message"), None)
        steps = [message] if message is not None and _reply(trace, events[message]) else []
        detail = ("An external check failed." if trace.get("verdict") == "fail"
                  else "The observed answer differs from the expected answer.")
        check = "Review the failed requirement and test a clearer instruction on this case."
        if status == "ok" and not trace.get("answerOnly"):
            add("task_mismatch", "Task failed despite runtime success", detail, check, "prompt", steps)
        else:
            add("failed_task", "Task check failed", detail, check, "prompt", steps)
    if trace.get("answerOnly"):
        return results

    steps = [i for i, e in enumerate(events) if e["status"] == "error" and e["kind"] != "tool"]
    if status == "error":
        add("runtime_error", "Runtime error", "The run ended with an error.",
            "Inspect the last completed action and the runtime log.", "workflow", steps)
    elif steps:
        # A successful parent span can contain a failed retrieval or model request.
        retrieval = [i for i in steps if events[i]["kind"] == "retrieval"]
        other = [i for i in steps if events[i]["kind"] != "retrieval"]
        if retrieval:
            add("retrieval_error", "Retrieval error", "A retrieval step reported an error.",
                "Check which context reached the model after the failed lookup.", "context", retrieval)
        if other:
            add("step_error", "Step error", "A step reported an error during the run.",
                "Check whether later steps recovered the missing information.", "workflow", other)

    tools = [i for i, e in enumerate(events) if e["kind"] == "tool"]
    errors = [i for i in tools if events[i]["status"] == "error"]
    if errors:
        failed = errors[-1]
        following = _after_error(trace, failed, tools[-1])
        if following is not None:
            if events[following]["kind"] == "message":
                add("reply_after_error", "Reply after a tool error", "The last tool call failed before an agent reply.",
                    "Check whether the reply relies on a missing result or uses a valid fallback.", "workflow", [failed, following])
            else:
                add("tool_recovery", "Tool success after an error", "A later tool call succeeded. Recovery is unconfirmed.",
                    "Check whether the successful call supplied the missing result.", "tools", [failed, following])
        if len(errors) > 1:
            add("repeated_errors", "Multiple tool errors", f"{len(errors)} of {len(tools)} tool calls failed.",
                "Compare the failed calls and check the retry limit.", "tools", errors)
        elif following is None:
            add("tool_error", "Tool error", "One tool call failed.",
                "Check the tool inputs, permissions and error in the original log.", "tools", errors)

    unknown = [i for i in tools if events[i]["status"] == "unknown"]
    if status == "unknown" or unknown:
        detail = ("Some tool results have unknown status." if unknown else "The final runtime status is unknown.")
        add("incomplete", "Incomplete runtime evidence", detail,
            "Check for missing results or a final event in the original log.", "workflow", unknown)

    total = trace.get("durationMs")
    if total is not None and total >= 1000:
        slow = [i for i in tools if total / 2 <= (events[i].get("durationMs") or 0) <= total]
        if slow:
            add("slow_tool", "Long tool call", "A tool call spans at least half the recorded run.",
                "Check for overlapping work before changing the tool or its timeout.", "tools", slow)
    return results
