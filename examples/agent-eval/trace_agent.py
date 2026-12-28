"""Toy refund service. Delays, usage and outputs are simulated. No tracing code."""

from time import sleep
from typing import TypedDict

from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage
from langchain_core.tools import tool
from langgraph.graph import END, START, StateGraph


class State(TypedDict, total=False):
    order: str
    found: bool
    answer: str


def build(case):
    attempts = 0

    @tool
    def find_receipt(order: str, region: str) -> str:
        """Return the simulated receipt for a test order."""
        nonlocal attempts
        attempts += 1
        if case == "outage" or (case == "retry" and attempts == 1):
            sleep(0.86)
            raise TimeoutError("Fixture timeout")
        sleep(0.48)
        return "receipt exists"

    model = FakeMessagesListChatModel(
        responses=[
            AIMessage(
                content="settled",
                usage_metadata={
                    "input_tokens": 30,
                    "output_tokens": 5,
                    "total_tokens": 35,
                },
            )
        ]
    )

    def lookup(state):
        sleep(0.25)
        for attempt in range(2):
            if attempt:
                sleep(0.38)
            try:
                receipt = find_receipt.invoke(
                    {"order": state["order"], "region": "test"}
                )
                return {"found": bool(receipt)}
            except TimeoutError:
                continue
        return {"found": False}

    def compose(state):
        sleep(0.21)
        return {"answer": model.invoke("receipt exists").content}

    def review(state):
        sleep(0.60)
        return {"answer": "unknown"}

    graph = StateGraph(State)
    graph.add_node("lookup", lookup)
    graph.add_node("compose", compose)
    graph.add_node("review", review)
    graph.add_edge(START, "lookup")
    graph.add_conditional_edges(
        "lookup",
        lambda s: "yes" if s["found"] else "no",
        {"yes": "compose", "no": "review"},
    )
    graph.add_edge("compose", END)
    graph.add_edge("review", END)
    return graph.compile()


if __name__ == "__main__":
    result = build("retry").invoke({"order": "TEST-01"})
    assert result["answer"] == "settled"
