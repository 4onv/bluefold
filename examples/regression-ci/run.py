"""Run one version of the support router and emit measured replies as JSON Lines."""

import argparse
import json
import re

CASES = [
    ("T-01", "Can I get a refund?", "refund"),
    ("T-02", "When will my order ship?", "ship"),
    ("T-03", "Please renew my membership", "support"),
    ("T-04", "Please CANCEL my subscription", "cancel"),
    ("T-05", "Send my invoice by email", "invoice"),
    ("T-06", "I need a refund for the blue mug", "refund"),
    ("T-07", "Can you ship to Spain", "ship"),
    ("T-08", "My account is locked", "support"),
    ("T-09", "Cancel the duplicate order", "cancel"),
    ("T-10", "Where is invoice 104", "invoice"),
]
TOOLS = ("refund", "ship", "cancel", "invoice")


def route(message, version):
    text = message.casefold()
    if version == "baseline":
        words = text.split()
    elif version == "candidate":
        words = text  # Substring matching also finds "ship" inside "membership".
    else:
        words = re.findall(r"[a-z]+", text)
    return next((tool for tool in TOOLS if tool in words), "support")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version", choices=["baseline", "candidate", "fixed"])
    version = parser.parse_args().version
    for task, prompt, expected in CASES:
        response = route(prompt, version)
        # Check the router's output contract separately from the expected destination.
        valid = response in (*TOOLS, "support")
        print(json.dumps({
            "id": task, "prompt": prompt, "expected": expected, "response": response,
            "verdict": "pass" if valid else "fail",
            "check": {"id": "router-output@1", "kind": "reply", "fingerprint": "one-of-refund-ship-cancel-invoice-support"},
        }))


if __name__ == "__main__":
    main()
