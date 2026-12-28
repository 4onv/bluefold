"""Opt-in, one-request streaming against a private loopback model endpoint."""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

import pytest

from bluefold import benchmark_transport as transport
from bluefold import model_servers
from bluefold.engine import Problem

KEY = "do-not-repeat-this-secret"
VARIABLE = "BLUEFOLD_GPU_STREAM"
MESSAGES = [dict(role="user", content="private input")]
DONE = b"data: [DONE]\r\n\r\n"


def event(choices, **extra):
    payload = json.dumps(dict(choices=choices, **extra), ensure_ascii=False)
    return f"data: {payload}\r\n\r\n".encode()


def chunk(text=None, finish=None, **values):
    return event([dict(index=0, delta=dict(content=text, **values), finish_reason=finish)])


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def do_POST(self):
        server = self.server
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        server.calls.append((self.path, body, self.headers.get("Authorization"), self.headers.get("Accept")))
        self.send_response(server.status)
        self.send_header("Content-Type", server.mime)
        self.send_header("Transfer-Encoding", "chunked")
        self.send_header("Connection", "close")
        self.end_headers()
        try:
            for delay, data in server.parts:
                if delay:
                    time.sleep(delay)
                self.wfile.write(f"{len(data):x}\r\n".encode() + data + b"\r\n")
            self.wfile.write(b"0\r\n\r\n")
        except OSError:
            pass


@pytest.fixture
def server(place, monkeypatch):
    monkeypatch.setenv(VARIABLE, KEY)
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as host:
        host.calls = []
        host.mime = "text/event-stream; charset=utf-8"
        host.status = 200
        host.address = f"http://127.0.0.1:{host.server_port}/v1"
        profile = model_servers.add("Stream", host.address, "lab/stream", VARIABLE, {})
        host.target = transport.describe(dict(server=profile))
        thread = threading.Thread(target=host.serve_forever, args=(.01,), daemon=True)
        thread.start()
        try:
            yield host
        finally:
            host.shutdown()
            thread.join(2)


def request(server):
    with transport.open_target(server.target) as chat:
        return chat(MESSAGES, 32, 0.1, 5, stream=True)


def test_first_text_timing_precedes_finish_and_excludes_metadata(server):
    intro = b": keep-alive\n\n" + chunk("", role="assistant") + chunk(reasoning_content="hidden")
    content = chunk("Café")
    split = content.index("é".encode()) + 1
    usage = event([], usage=dict(prompt_tokens=12, completion_tokens=4))
    server.parts = [(0, intro), (0, content[:split]), (.08, content[split:]),
                    (.08, chunk(" costs ") + chunk("€2", "stop") + usage + DONE)]
    start = time.monotonic()
    reply = request(server)
    elapsed = (time.monotonic() - start) * 1000
    assert 65 <= reply.pop("ttftMs") <= elapsed - 50
    assert reply == dict(response="Café costs €2", inputTokens=12, outputTokens=4, capped=False)
    assert server.calls == [("/v1/chat/completions", dict(model="lab/stream", messages=MESSAGES, stream=True,
                                                         stream_options={"include_usage": True}, max_tokens=32,
                                                         temperature=.1), "Bearer " + KEY, "text/event-stream")]


def test_length_without_text_cannot_claim_first_token(server):
    server.parts = [(0, chunk("", "length") + DONE)]
    assert request(server) == dict(response="", ttftMs=None, inputTokens=None, outputTokens=None, capped=True)


def test_final_usage_in_finish_event_and_multiline_sse(server):
    part = event([dict(delta=dict(content="answer"), finish_reason="length")],
                 usage=dict(prompt_tokens=0, completion_tokens=1))
    server.parts = [(0, b"event: message\n" + part.replace(b', "usage":', b',\ndata: "usage":') + DONE)]
    reply = request(server)
    assert reply.pop("ttftMs") > 0
    assert reply == dict(response="answer", inputTokens=0, outputTokens=1, capped=True)


@pytest.mark.parametrize("raw", [
    b"", b"data: not-json\n\n", b"data: \xff\n\n", b"event: error\ndata: {}\n\n", b"data: null\n\n",
    DONE, chunk("partial"), chunk("partial", "stop"), chunk("partial") + DONE,
    chunk("text", "stop") + chunk("unexpected", "stop") + DONE,
    chunk("text", "stop") + event([], usage=dict(prompt_tokens=True)) + DONE,
    event([], usage=dict(completion_tokens=1)) + chunk("text", "stop") + DONE,
    chunk("untrusted", "stop", role="user") + DONE,
    chunk("untrusted", "stop", refusal="private") + DONE,
    chunk("untrusted", "stop", tool_calls=[dict(name="private")]) + DONE,
    chunk("untrusted", "function_call") + DONE,
    chunk(["unexpected"], "stop") + DONE,
    event([dict(index=3, delta=dict(content="mix"), finish_reason="stop")]) + DONE,
    event([{}, {}]) + DONE, event([], error=dict(message=KEY)) + DONE,
    chunk(KEY[:8]) + chunk(KEY[8:], "stop") + DONE,
])
def test_bad_stream_is_never_graded_retried_or_echoed(server, raw):
    server.parts = [(0, raw)] if raw else []
    with pytest.raises(Problem) as caught:
        request(server)
    assert caught.value.code == "agent_reply"
    assert KEY not in str(caught.value.as_dict()) and "untrusted" not in str(caught.value.as_dict())
    assert len(server.calls) == 1


def test_stream_cannot_fall_back_or_exceed_total_and_decoded_limits(server, monkeypatch):
    server.parts = [(0, chunk("ok", "stop") + DONE)]
    with transport.open_target(server.target) as chat, pytest.raises(Problem):
        chat(MESSAGES, 5, 0, 10, stream=1)
    assert not server.calls
    server.mime = "application/json"
    with pytest.raises(Problem, match="streaming"):
        request(server)
    server.mime = "text/event-stream"
    monkeypatch.setattr(transport, "_MAX_BODY", 512)
    for data in [b":" + b"x" * 512, b": heartbeat\n\n" * 40]:
        server.parts = [(0, data + chunk("ok", "stop") + DONE)]
        with pytest.raises(Problem, match="streaming"):
            request(server)
    monkeypatch.setattr(transport, "_MAX_ANSWER", 3)
    server.parts = [(0, chunk("€") + chunk("x", "stop") + DONE)]
    with pytest.raises(Problem, match="streaming"):
        request(server)
    server.status = 400
    with pytest.raises(Problem, match="HTTP 400"):
        request(server)
    assert len(server.calls) == 5


def test_first_content_does_not_reset_deadline(server):
    server.parts = [(0, chunk("early"))] + [(.02, b": heartbeat\n\n")] * 40 + [(0, chunk("", "stop") + DONE)]
    start = time.monotonic()
    with pytest.raises(Problem, match="timed out"):
        transport._post(urlsplit(server.address), None, b"{}", None, .15, stream=True)
    assert time.monotonic() - start < .7
    assert len(server.calls) == 1
