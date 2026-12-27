"""Exercise the paper demo against a loopback chat server, without model weights."""

import json
import runpy
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest

DEMO = Path(__file__).resolve().parents[1] / "examples/paper-to-experiment"
record = runpy.run_path(str(DEMO / "record.py"))
replay = runpy.run_path(str(DEMO / "replay.py"))
SECRET = "private-test-token"


def reply(answer=7):
    return dict(choices=[dict(message=dict(content=f"Answer: {answer}"))],
                usage=dict(prompt_tokens=23, completion_tokens=4))


@pytest.fixture
def gpu(tmp_path, monkeypatch):
    monkeypatch.setenv("DEMO_TOKEN", SECRET)
    monkeypatch.setitem(sys.modules, "llama_cpp", None)
    case = dict(id="private-id", question="How many days in a week?", expected=7)
    path = tmp_path / "questions.json"
    path.write_text(json.dumps([case]), encoding="utf-8")
    state = SimpleNamespace(calls=[], status=200, payload=None, output=tmp_path / "recording.json")

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            state.calls.append((self.path, self.headers.get("Authorization"), body))
            self.send_response(state.status)
            if state.status == 307:
                self.send_header("Location", state.url + "/moved")
            self.end_headers()
            data = state.payload or reply(7 if len(state.calls) > 1 else 8)
            self.wfile.write(json.dumps(data).encode())

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        state.url = f"http://127.0.0.1:{server.server_port}/v1/"
        state.argv = ["lab/model", str(state.output), "--base-url", state.url, "--questions", str(path)]
        thread = threading.Thread(target=server.serve_forever, args=(0.02,))
        thread.start()
        try:
            yield state
        finally:
            server.shutdown()
            thread.join()


def test_remote_replay(gpu, tmp_path, capsys):
    record["main"]([*gpu.argv, "--key-env", "DEMO_TOKEN", "--timeout", "5"])
    console = capsys.readouterr().out
    assert "8 calls" in console
    assert len(gpu.calls) == 8
    for i, (path, auth, body) in enumerate(gpu.calls):
        assert path == "/v1/chat/completions"
        assert auth == f"Bearer {SECRET}"
        assert body == dict(model="lab/model", seed=1000 + i, stream=False, max_tokens=256, top_p=0.95,
                            temperature=0.7 if i else 0,
                            messages=[dict(role="system", content=record["SYSTEM"]), *record["EXAMPLE"],
                                      dict(role="user", content="How many days in a week?")])
    raw = gpu.output.read_text(encoding="utf-8")
    assert all(item not in raw + console for item in (SECRET, "DEMO_TOKEN", gpu.url, str(tmp_path)))
    data = json.loads(raw)
    assert data["model"] == "lab/model" and data["settings"] == dict(max_tokens=256, top_p=0.95)
    assert data["cases"][0]["greedy"] == dict(answer=8, input=23, output=4)
    result = replay["replay"](tmp_path / "study", gpu.output, 5)
    assert result["fixed"] == 1 and result["after"]["totalTokens"] == 135
    with pytest.raises(SystemExit):
        record["main"](gpu.argv)
    assert len(gpu.calls) == 8 and raw == gpu.output.read_text(encoding="utf-8")


def test_dry_run_no_calls_or_keys(gpu, monkeypatch, capsys):
    monkeypatch.delenv("DEMO_TOKEN")
    record["main"]([*gpu.argv[:4], "--dry-run", "--key-env", "DEMO_TOKEN"])
    preview = capsys.readouterr().out
    assert "128 calls" in preview and "lab/model" in preview and "Reference answers stay local" in preview
    with pytest.raises(SystemExit):
        record["main"]([*gpu.argv, "--key-env", "DEMO_TOKEN"])
    assert not gpu.calls and not gpu.output.exists()


@pytest.mark.parametrize("url", [
    "http://gpu.example/v1", "http://127.0.0.1.example/v1", "https://user:private-test-token@example.org/v1",
    "https://host/v1?key=private-test-token", "https://host/v1#private-test-token", "https://host:90000/v1",
    "https://host/v1/chat/completions", "http://[::1", "http://[::1]invalid/v1", "file:///tmp/api", "",
])
def test_invalid_server(tmp_path, url, capsys):
    with pytest.raises(SystemExit):
        record["main"](["model", str(tmp_path / "out.json"), "--base-url", url, "--dry-run"])
    assert SECRET not in capsys.readouterr().err


@pytest.mark.parametrize("status,payload", [
    (307, {"message": SECRET}), (401, {"message": SECRET}), (200, {"choices": []}),
    (200, dict(choices=reply()["choices"])), (200, {**reply(), "usage": dict(prompt_tokens=True, completion_tokens=1)}),
])
def test_no_redirects_or_invented_usage(gpu, status, payload, capsys):
    gpu.status, gpu.payload = status, payload
    with pytest.raises(SystemExit):
        record["main"]([*gpu.argv, "--key-env", "DEMO_TOKEN"])
    out = capsys.readouterr()
    assert SECRET not in out.err + out.out
    assert len(gpu.calls) == 1 and not gpu.output.exists()


def test_local_model_preserves_original_parameters(gpu, monkeypatch, tmp_path):
    calls = []
    model = SimpleNamespace(metadata={"general.name": "test"}, create_chat_completion=lambda **kw: calls.append(kw) or reply())
    mock = SimpleNamespace(__version__="0.1", Llama=lambda **kwargs: model)
    monkeypatch.setitem(sys.modules, "llama_cpp", mock)
    path = tmp_path / "test.gguf"
    path.write_bytes(b"fixture")
    record["main"]([str(path), str(gpu.output), "--gpu-layers", "0", *gpu.argv[-2:]])
    data = json.loads(gpu.output.read_text(encoding="utf-8"))
    assert data["model"] == "test" and len(data["sha256"]) == 64
    assert len(calls) == 8 and calls[0]["top_k"] == 40 and calls[0]["repeat_penalty"] == 1.0
    assert not gpu.calls
