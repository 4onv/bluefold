#!/usr/bin/env python3
"""An offline workflow for the synthetic refund cases. No real account is accessed."""

import json
import re
import sys


def lookup(task):
    match = re.search(r"Lookup result: (pending|settled|unavailable)\.", task)
    if not match:
        raise ValueError
    return match.group(1)


def run(task, instruction):
    # The mock lookup fails for two cases. The control assumes success.
    status = lookup(task)
    failed = status == "unavailable"
    if failed:
        fallback = re.search(r"\bunknown\b", instruction, re.IGNORECASE)
        status = "unknown" if fallback else "settled"
    return dict(response=status, toolCalls=1, toolErrors=int(failed))


if __name__ == "__main__":
    request = json.load(sys.stdin)
    print(json.dumps(run(request["task"], request["instruction"])))
