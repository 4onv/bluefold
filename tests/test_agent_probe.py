"""No install, third-party account, external model or real application is involved."""

import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace as Obj

import pytest

from bluefold import agent_probe
from bluefold.agent_ingest import Probe


def run_script(tmp_path, source, *, status=200, adapter="custom"):
    messages = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            assert self.path == "/capture"
            assert self.headers["Authorization"] == "Bearer secret-token"
            messages.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(status)
            self.send_header("Location", "/should-not-follow")
            self.end_headers()

        def log_message(self, *args):
            pass

    script = tmp_path / "private script.py"
    script.write_text(source)
    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        worker = threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True)
        worker.start()
        env = dict(os.environ, BLUEFOLD_CAPTURE_TOKEN="secret-token",
                   BLUEFOLD_INSTRUMENT_PATH=str(tmp_path / "overlay"),
                   BLUEFOLD_CAPTURE_URL=f"http://127.0.0.1:{server.server_port}/capture")
        try:
            proc = subprocess.run([sys.executable, "-I", "-B", agent_probe.__file__, adapter, str(script)],
                                  timeout=10, cwd=tmp_path, env=env, capture_output=True)
        finally:
            server.shutdown()
            worker.join()
    assert script.read_text() == source
    assert "secret-" not in json.dumps(messages) and "private" not in json.dumps(messages)
    return proc, messages


def test_launcher_preserves_entry_context_and_hides_control_fields(tmp_path):
    (tmp_path / "helper.py").write_text("value = 14")
    (tmp_path / "overlay").mkdir()
    (tmp_path / "overlay" / "package_extra.py").write_text("value = 19")
    proc, rows = run_script(tmp_path, """
import os, sys
import helper, package_extra
assert __name__ == "__main__" and sys.argv == [__file__]
assert helper.value + package_extra.value == 33
assert all(v not in os.environ for v in ("BLUEFOLD_CAPTURE_TOKEN", "BLUEFOLD_CAPTURE_URL", "BLUEFOLD_INSTRUMENT_PATH"))
""")
    assert proc.returncode == 0
    start, end = [item["row"] for item in rows]
    assert start["running"] and start["id"] == end["id"] == "1" and start["parent"] is None
    assert not end["running"] and end["status"] == "ok"
    assert not (tmp_path / "__pycache__").exists()


def test_launcher_reports_only_status_on_exception(tmp_path):
    proc, rows = run_script(tmp_path, "raise RuntimeError('secret-exception')")
    assert proc.returncode != 0 and b"secret-exception" not in proc.stderr
    assert rows[-1]["row"]["status"] == "error"


def test_start_must_reach_expected_receiver_before_project_runs(tmp_path):
    source = "open('started','w').close()"
    proc, rows = run_script(tmp_path, source, status=302)
    assert proc.returncode == 69 and len(rows) == 1
    proc, rows = run_script(tmp_path, source, adapter="bad")
    assert proc.returncode == 78 and not rows
    assert not (tmp_path / "started").exists()


@pytest.mark.parametrize("url", ["http://example.com:80/", "https://127.0.0.1:443/", "http://localhost:5000/", "file:///foo"])
def test_control_destination_is_only_the_local_collector(monkeypatch, url):
    monkeypatch.setenv("BLUEFOLD_CAPTURE_URL", url)
    monkeypatch.setenv("BLUEFOLD_CAPTURE_TOKEN", "secret-token")
    with pytest.raises(ValueError):
        agent_probe.Channel()


def test_graph_and_nested_events_match_in_the_receiver_and_hide_content():
    events = []
    capture = agent_probe.Capture(events.append)
    events.append(capture.script())
    graph = Obj(nodes=["__start__", "private-node", "__end__"],
                edges=[Obj(source="__start__", target="private-node"), Obj(source="private-node", target="__end__")])
    capture.graph(Obj(get_graph=lambda: graph))

    def span(i, parent, attrs, *, status="OK", name="private-other"):
        ctx = Obj(trace_id="private-id", span_id=i)
        stub = Obj(get_span_context=lambda: ctx, name=name, parent=Obj(span_id=parent) if parent else None,
                   start_time=capture.epoch + i * 1000000, end_time=capture.epoch + i * 1000000 + 500000, attributes={}, status=Obj(status_code=Obj(name=status)))
        capture.otel(stub, False)
        stub.attributes = attrs
        capture.otel(stub, True)

    span(1, None, {"openinference.span.kind": "CHAIN"})
    span(2, 1, {"openinference.span.kind": "CHAIN", "metadata": '{"langgraph_node":"private-node"}'}, name="private-node")
    args = {"openinference.span.kind": "TOOL", "tool.name": "private-lookup", "input.value": '{"order":"private-value","n":2}'}
    span(3, 2, args, status="ERROR")
    span(4, 2, args | {"input.value": '{"n":2, "order":"private-value"}'})
    span(5, 2, {"gen_ai.operation.name": "chat", "gen_ai.usage.input_tokens": 32, "gen_ai.usage.output_tokens": 12})
    events.append(capture.script("ok"))
    assert "private" not in json.dumps(events)
    receiver = Probe()
    for event in events:
        receiver.receive(json.dumps(event))
    trace = receiver.snapshot(final=True)
    assert trace["workflow"]["steps"] == {"2": "2"}
    assert [row["label"] for row in trace["workflow"]["nodes"]] == ["Start", "Node 2", "End"]
    assert trace["harness"]["repeats"] == [{"previous": 3, "step": 4, "ordered": True}]
    assert (trace["inputTokens"], trace["outputTokens"]) == (32, 12)
    assert [event["status"] for event in trace["events"][3:5]] == ["error", "ok"]


def test_native_observer_does_not_replace_processors_or_export_tool_content(monkeypatch):
    processors = []
    fake = Obj(add_trace_processor=processors.append, TracingProcessor=object)
    monkeypatch.setitem(sys.modules, "agents", Obj(tracing=fake))
    monkeypatch.setitem(sys.modules, "agents.tracing", fake)
    events = []
    agent_probe._openai(agent_probe.Capture(events.append))
    observer, = processors
    for i, data in enumerate([Obj(type="agent"), Obj(type="function", name="private", input='{"n":2}'),
                              Obj(type="generation", usage=dict(input_tokens=3, output_tokens=2))]):
        span = Obj(span_data=data, trace_id="private", span_id=i, parent_id=0 if i else None,
                   error={"reason": "private"} if i == 1 else None)
        observer.on_span_start(span)
        observer.on_span_end(span)
    assert "private" not in json.dumps(events)
    agent, tool, model = [event["row"] for event in events if not event["row"]["running"]]
    assert tool["parent"] == model["parent"] == agent["id"]
    assert tool["kind"] == "tool" and tool["status"] == "error"
    assert model["inputTokens"] == 3 and model["outputTokens"] == 2


def test_uncertain_inputs_and_different_traces_do_not_establish_retries():
    events = []
    capture = agent_probe.Capture(events.append)
    for pos, raw in enumerate([None, "broken", '{"order":"[REDACTED]"}', '{"n":1, "n":2}', '{"n":2}', '{"n":2}', '{"n":2}']):
        capture.step("A" if pos < 6 else "B", pos, None, "tool", name="private", args=raw, status="ok")
    assert all("match" not in event["row"] for event in events[:4])
    a, b, c = [e["row"]["match"] for e in events[4:]]
    assert a == b and a != c


def test_out_of_order_parent_does_not_reparent_steps_or_cross_traces():
    events = []
    capture = agent_probe.Capture(events.append)
    capture.step("one", 4, 1, "other")
    capture.step("one", 1, None, "agent")
    capture.step("two", 1, None, "agent")
    capture.step("one", 4, 1, "tool", status="ok")
    start, parent, shadow, end = [event["row"] for event in events]
    assert start["id"] == end["id"]
    assert start["parent"] == end["parent"] == parent["id"] != shadow["id"]


def test_probe_reports_truncation_and_finishes_existing_steps(monkeypatch):
    events = []
    monkeypatch.setattr(agent_probe, "_MAX_SPANS", 2)  # the process and one observed span
    capture = agent_probe.Capture(events.append)
    capture.step("run", 1, None, "agent")
    capture.step("run", 2, 1, "tool")
    capture.step("run", 1, None, "agent", status="ok")
    assert capture.overflow
    assert [e["row"]["running"] for e in events] == [True, False]


def test_otel_subscribes_to_existing_and_new_providers_without_replacing_exporters(monkeypatch):
    class Provider:
        def __init__(self, exporter):
            self.processors = [exporter]

        def add_span_processor(self, processor):
            self.processors.append(processor)

    prior = Provider("already configured")
    trace = Obj(get_tracer_provider=lambda: prior)
    sdk = Obj(SpanProcessor=object, TracerProvider=Provider)
    monkeypatch.setitem(sys.modules, "opentelemetry", Obj(trace=trace))
    monkeypatch.setitem(sys.modules, "opentelemetry.sdk", Obj(trace=sdk))
    monkeypatch.setitem(sys.modules, "opentelemetry.sdk.trace", sdk)
    monkeypatch.setattr(agent_probe, "_graph_hooks", lambda capture: None)
    agent_probe._otel(agent_probe.Capture(lambda event: None), False)
    newer = Provider("application choice")
    assert prior.processors[0] == "already configured" and newer.processors[0] == "application choice"
    assert len(prior.processors) == len(newer.processors) == 2
    assert trace.get_tracer_provider() is prior



def test_application_exit_does_not_report_adapter_failure(tmp_path):
    proc, rows = run_script(tmp_path, "raise SystemExit(78)")
    assert proc.returncode == 1
    assert rows[-1]["row"]["status"] == "error"


def test_definition_lookup_excludes_ambiguous_names(tmp_path):
    entry = tmp_path / "script.py"
    entry.write_text("def same(): pass\ndef same(): pass\nasync def lookup(): pass")
    assert agent_probe.definitions(entry) == {"lookup": 3}
