"""Exercise the offline example through both its model boundary and workflow stdin."""

import json
import os
import sys
from pathlib import Path

import pytest

from bluefold import workflow_runner
from bluefold.engine import Problem
from examples.harness_workflow import agent

TASK = "Status reads: timeout, shipped"


def request(op, value, task=TASK):
    return dict(task=task, instruction="Description only.", patch=dict(schema=1, op=op, value=value))


def test_only_successful_reads_are_reused_within_one_request():
    assert agent.run(dict(task=TASK, instruction="")) == dict(response="shipped", toolErrors=1, toolCalls=3)
    req = request("reuse_read_only", True)
    assert agent.run(req) == dict(response="shipped", toolCalls=2, toolErrors=1, appliedPatch=req["patch"])
    assert agent.run(dict(req, task="Status reads: pending"))["response"] == "pending"
    with pytest.raises(Problem):
        agent.run(request("reuse_read_only", 1))


@pytest.mark.parametrize(("sequence", "limit", "status", "calls", "errors"), [
    ("timeout, shipped", 0, "unknown", 1, 1),
    ("timeout, timeout, pending", 2, "pending", 4, 2),
    ("timeout", 3, "unknown", 4, 4),
    ("denied", 3, "unknown", 1, 1),
])
def test_only_transient_errors_are_retried(sequence, limit, status, calls, errors):
    req = request("limit_retries", limit, "Status reads: " + sequence)
    assert agent.run(req) == dict(response=status, toolCalls=calls, toolErrors=errors, appliedPatch=req["patch"])


def test_context_and_review_policies_only_limit_optional_work():
    def inspect(messages, reviews):
        return messages, reviews

    messages, reviews = agent.run(request("limit_history", 1), model=inspect)["response"]
    assert messages == [("system", agent.BASE), ("history", agent.HISTORY[-1]), ("user", TASK),
                        ("tool_call", "shipment_status"), ("tool_result", "shipped")]
    assert reviews == dict(evidence=True, delivery=True, context=False)
    messages, reviews = agent.run(request("limit_delegations", 0), model=inspect)["response"]
    assert reviews == {"evidence": True}
    assert [text for role, text in messages if role == "history"] == list(agent.HISTORY)


def test_instruction_is_appended_once_even_if_description_repeats_it():
    req = dict(request("append_instruction", "Use uppercase."), instruction="Use uppercase.")
    assert agent.run(req, model=lambda messages, _: messages[0][1])["response"] == agent.BASE + "\nUse uppercase."
    assert agent.run(req)["response"] == "SHIPPED"


@pytest.mark.skipif(os.name == "nt", reason="Local workflows use WSL 2")
def test_configured_adapter_returns_an_exact_receipt(place):
    entry = dict(name="Offline shipment", command=[sys.executable, str(Path(agent.__file__).resolve())], harness=True)
    (place / "home/workflows.json").write_text(json.dumps({"shipment": entry}))
    result = workflow_runner.configured("shipment").run(**request("reuse_read_only", True))
    assert result["response"] == "shipped" and result["toolCalls"] == 2 and result["toolErrors"] == 1
    assert result.get("costUsd") is result.get("inputTokens") is result.get("outputTokens") is None
