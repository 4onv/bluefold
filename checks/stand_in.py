"""A small stand-in for the Hugging Face server. It hands out one model folder of this computer, to this computer only.

python checks/stand_in.py MODEL_SNAPSHOT [--port 0] [--name org/model] [--slow BYTES_PER_SECOND] [--cut BYTES] [--wrong FILE] [--gated] [--restart] [--silent BYTES]

Then: export HF_ENDPOINT=http://127.0.0.1:PORT
--cut ends every connection after so many bytes. --wrong changes one byte of that file. --gated asks for a login.
--restart cannot carry on a file: every try begins at its first byte. --silent sends nothing more after so many bytes.
Files come from a second port, as they come from a second host in reality. That port refuses any login it is sent.
"""

import argparse
import hashlib
import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit


class StandIn:
    def __init__(self, folder, name="some/model", port=0, slow=None, cut=None, wrong=None, gated=False, ranges=True, silent=None, login="good"):
        self.login = login
        self.folder, self.name, self.slow, self.cut, self.wrong, self.gated, self.ranges, self.silent = Path(folder), name, slow, cut, wrong, gated, ranges, silent
        self.revision, self.log, self.leaked = self.folder.resolve().name if re.fullmatch(r"[0-9a-f]{40}", self.folder.resolve().name) else "b" * 40, [], False
        self.files = ThreadingHTTPServer(("127.0.0.1", 0), self.handler(self.file))
        self.front = ThreadingHTTPServer(("127.0.0.1", port), self.handler(self.page))
        for server in (self.files, self.front):
            server.daemon_threads = True
            threading.Thread(target=server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.front.server_port}"

    def close(self):
        for server in (self.files, self.front):
            server.shutdown()
            server.server_close()

    def handler(self, answer):
        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_GET(self):
                answer(self)

            def log_message(self, *a):
                pass

        return Handler

    def send(self, h, code, body=b"", **headers):
        h.send_response(code)
        for k, v in {"Content-Length": len(body), **headers}.items():
            h.send_header(k.replace("_", "-"), str(v))
        h.end_headers()
        h.wfile.write(body)

    def page(self, h):
        path = unquote(urlsplit(h.path).path)
        if self.gated and h.headers.get("Authorization") != f"Bearer {self.login}":
            return self.send(h, 401, X_Error_Code="GatedRepo")
        if re.fullmatch(rf"/api/models/{re.escape(self.name)}/revision/(main|{self.revision})", path):
            files = []
            for f in sorted(self.folder.iterdir()):
                data = f.read_bytes()
                row = dict(rfilename=f.name, size=len(data), blobId=hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest())
                if f.suffix == ".safetensors":
                    row["lfs"] = dict(size=len(data), sha256=hashlib.sha256(data).hexdigest(), pointerSize=134)
                files.append(row)
            files.append(dict(rfilename="pytorch_model.bin", size=9, blobId="c" * 40))  # must never be asked for
            body = json.dumps(dict(id=self.name, sha=self.revision, gated="auto" if self.gated else False, cardData=dict(license="apache-2.0"), siblings=files))
            return self.send(h, 200, body.encode(), Content_Type="application/json")
        if path.startswith(f"/{self.name}/resolve/{self.revision}/"):
            return self.send(h, 302, Location=f"http://127.0.0.1:{self.files.server_port}/{path.rsplit('/', 1)[1]}")
        if path.startswith(f"/api/models/{self.name}/"):
            return self.send(h, 404, X_Error_Code="RevisionNotFound")
        # As the real server answers someone without a login, seen on 2026-12-23. It gives no code.
        self.send(h, 401, b'{"error":"Invalid username or password."}', X_Error_Message="Invalid username or password.")

    def file(self, h):
        self.leaked |= "Authorization" in h.headers
        name = Path(unquote(h.path)).name
        data = (self.folder / name).read_bytes()
        if name == self.wrong:
            data = data[:-1] + bytes([data[-1] ^ 1])
        start = int(m[1]) if self.ranges and (m := re.match(r"bytes=(\d+)-", h.headers.get("Range", ""))) else 0
        self.log.append((name, start))
        if self.silent == "at once":
            time.sleep(120)
        h.send_response(206 if start else 200)
        h.send_header("Content-Length", str(len(data) - start))
        if start:
            h.send_header("Content-Range", f"bytes {start}-{len(data) - 1}/{len(data)}")
        h.end_headers()
        sent, size = 0, max(1, self.slow // 20) if self.slow else 1 << 20
        try:
            for at in range(start, len(data), size):
                part = data[at : at + size]
                if self.silent and self.silent != "at once" and sent >= self.silent:
                    time.sleep(120)
                if self.cut and sent + len(part) > self.cut:
                    h.wfile.write(part[: self.cut - sent])
                    h.close_connection = True
                    h.connection.close()
                    return
                h.wfile.write(part)
                sent += len(part)
                if self.slow:
                    time.sleep(0.05)
        except OSError:
            h.close_connection = True


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("folder", type=Path)
    p.add_argument("--port", type=int, default=0)
    p.add_argument("--name", default="some/model")
    p.add_argument("--slow", type=int)
    p.add_argument("--cut", type=int)
    p.add_argument("--wrong")
    p.add_argument("--gated", action="store_true")
    p.add_argument("--restart", action="store_true")
    p.add_argument("--silent", type=int)
    a = p.parse_args()
    server = StandIn(a.folder, a.name, a.port, a.slow, a.cut, a.wrong, a.gated, not a.restart, a.silent)
    print(f"export HF_ENDPOINT={server.url}   # {a.name} at {server.revision}", flush=True)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        server.close()
