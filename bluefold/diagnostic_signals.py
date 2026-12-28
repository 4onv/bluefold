"""Rank one case's evidence without sending text anywhere or inferring its grade from steps."""

from .local_checks import findings
from .repeats import judge

# In priority order. These are observable symptoms, including on successful tasks.
_PATTERNS = {
    "runtime_error": "ended with a runtime error",
    "reply_after_error": "replied after a tool error",
    "retrieval_error": "had a retrieval error",
    "tool_recovery": "had a successful tool call after an error",
    "repeated_errors": "had multiple tool errors",
    "tool_error": "had a tool error",
    "step_error": "had a failed step",
}


def _runtime(trace, checks, signal):
    if not signal:
        return [], []
    finding = checks[signal]
    if signal == "runtime_error" and not finding["steps"]:
        errors = [i for i, e in enumerate(trace.get("events", [])) if e["status"] == "error"]
        return [finding["detail"]], errors[-5:]
    if signal == "reply_after_error":
        # Two errors alone do not establish a retry. Require the reader's
        # ordered match for this particular failed call before the reply.
        failed, reply = finding["steps"]
        for pair in trace.get("harness", {}).get("repeats", []):
            previous = pair["previous"]
            if pair["step"] == failed and pair["ordered"] and trace["events"][previous]["status"] == "error":
                return ["The agent replied after the same tool call failed twice with identical arguments."], [previous, failed, reply]
    return [finding["detail"]], finding["steps"]


def _observations(trace, kind, source):
    if trace.get("capped"):
        facts = ["The reply was cut short."]
    else:
        replies = {"pass": "The reply matched the reference.", "fail": "The reply differed from the reference."}
        facts = [replies.get(trace.get("outcome"), "The reply is unscored.")]
    if trace.get("verdict") is not None:
        label = {"state": "state", "reply": "reply"}.get(kind, "external")
        verdict = {"pass": "passed", "fail": "failed", "unknown": "has no verdict"}[trace["verdict"]]
        facts.append(f"The {label} check {verdict}.")
        if kind == "state" and source != "live":
            sources = {"replay": "The check used replayed state.", "simulation": "The check used simulated state."}
            facts.append(sources.get(source, "No state observation was supplied."))
    return facts


def classify(trace: dict) -> dict:
    """Return a local hypothesis and one editable test. Never include labels or user content."""
    grade = judge(trace.get("outcome", "unknown"), trace.get("verdict"))
    kind = trace.get("check", {}).get("kind", trace.get("checkKind"))
    source = trace.get("state", {}).get("source", trace.get("stateSource"))
    checks = {f["code"]: f for f in findings(trace)}
    signals = [code for code in _PATTERNS if code in checks]
    signal = signals[0] if signals else None
    # A failing call followed by a recovery is still a useful counterexample.
    if any(code in checks for code in ("reply_after_error", "tool_recovery", "repeated_errors")):
        signals.append("tool_error")
    details, links = _runtime(trace, checks, signal)
    facts = _observations(trace, kind, source)

    def result(code, title, hypothesis, next_check, change=None, note=None, *, pattern=None, steps=None):
        proposal = None
        if change:
            proposal = dict(kind=change, metric="correctness", note=note,
                            target="Pass this case and preserve all previous passes on the same inputs and checks.")
        return dict(code=code, title=title, observations=facts, hypothesis=hypothesis, nextCheck=next_check,
                    steps=links if steps is None else steps, proposal=proposal, signals=signals,
                    pattern=pattern, patternLabel=_PATTERNS.get(pattern))

    if kind == "state" and source != "live":
        code, title = {
            "pass": ("passed", "Checks passed without live state"),
            "unknown": ("unverified", "Task outcome unknown"),
            "fail": ("state_check", "State check failed") if trace.get("verdict") == "fail"
                    else ("unconfirmed_state", "Live state unavailable"),
        }[grade]
        return result(code, title, None,
                      "Repeat in isolation and check fresh live state with a separate read before changing the agent.", steps=[])
    if grade == "pass":
        facts.extend(details)
        return result("passed", "Task checks passed", None,
                      "Keep this case as a control when testing changes.")
    if grade == "unknown":
        facts.extend(details)
        check = ("Collect the missing check verdict on this run." if trace.get("verdict") == "unknown"
                 else "Record the expected and observed replies to score this case.")
        return result("unverified", "Task outcome unknown", None, check)

    # A failed independent requirement can coexist with a matching answer.
    if trace.get("verdict") == "fail":
        if kind == "state":
            return result("state_check", "State check failed",
                          "The agent may have replied before confirming the final state.",
                          "Repeat the task in isolation and read the final state independently.",
                          "workflow", "Check the final state independently before reporting completion.", steps=[])
        return result("external_check", "External check failed",
                      "The check may enforce a requirement beyond the reference text.",
                      "Inspect the failed rule and confirm it applies to this input.",
                      "prompt" if kind == "reply" else "workflow",
                      "Make the failed requirement explicit and keep the evaluator fixed.", steps=[])
    if trace.get("capped"):
        return result("truncated", "Incomplete reply",
                      "The output limit may have stopped generation early.",
                      "Check the stop reason and output budget before grading another reply.",
                      "workflow", "Increase only the output limit and repeat the case.", steps=[])

    facts.extend(details)
    if signal == "runtime_error":
        return result(signal, "Run ended in error",
                      "Execution may have stopped before a required step completed.",
                      "Inspect the runtime log at the last completed action.",
                      "workflow", "Require confirmation of each required step before completing the task.", pattern=signal)
    if signal == "reply_after_error":
        return result(signal, "Reply after a tool error",
                      "The fallback may have treated a missing tool result as a confirmed answer.",
                      "Check what evidence the agent used for its reply after the error.",
                      "workflow", "When a required tool fails, use the defined fallback unless another source confirms the result.",
                      pattern=signal)
    if signal == "retrieval_error":
        return result(signal, "Retrieval failed",
                      "The model may have lacked context needed to answer.",
                      "Inspect which sources reached the model after retrieval failed.",
                      "context", "Provide the missing verified context and keep the prompt and model fixed.", pattern=signal)
    if signal in ("tool_error", "repeated_errors", "tool_recovery"):
        return result("tool_failure", "Tool error during the task",
                      "The task may still have lacked a required tool result.",
                      "Check whether any later result supplied the missing information.",
                      "tools", "Require a valid result from the failing tool before using its output.", pattern=signal)
    if signal == "step_error":
        return result(signal, "Failed step during the task",
                      "A later step may have used incomplete information.",
                      "Trace the failed step's output to its next consumer.",
                      "workflow", "Guard the dependent step until its required input is available.", pattern=signal)

    # Exact match alone cannot distinguish a faulty label, prompt or implementation.
    if trace.get("answerOnly"):
        facts.append("No execution steps were recorded.")
    elif trace.get("workflowId") and not trace.get("workflowSteps"):
        facts.append("No individual workflow steps were recorded.")
    task = checks.get("task_mismatch") or checks["failed_task"]
    return result("answer_mismatch", "Reply did not match", None,
                  "Check the reference and compare the decision with a passing case.",
                  "prompt", "Clarify one decision rule in the prompt without including the case answer.", steps=task["steps"])
