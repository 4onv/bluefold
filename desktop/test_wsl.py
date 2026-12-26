"""On Linux, run python desktop/test_wsl.py desktop/linux-runtime.tar.gz.

Exercise the real installer script, archive and sidecar. Only the WSL kernel
identity and Windows path conversion are simulated. No Windows host is needed.
"""

import argparse
import hashlib
import http.client
import json
import re
import select
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
WINDOWS_PATH = r"C:\Program Files\Bluefold\resources\linux-runtime.tar.gz"


def mock(path, body):
    path.write_text("#!/bin/sh\nset -eu\n" + body + "\n", encoding="utf-8")
    path.chmod(0o700)


def launch(command, env, home):
    with subprocess.Popen(command, cwd=home, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
        try:
            if not select.select([proc.stdout], [], [], 90)[0]:
                raise TimeoutError("No desktop handshake")
            line = proc.stdout.readline()
            if not line:
                raise RuntimeError("The sidecar stopped before its handshake")
            reply = json.loads(line)
            assert reply["version"] == json.loads((HERE / "package.json").read_text(encoding="utf-8"))["version"]
            assert reply["owned"] is True
            assert re.fullmatch(r"http://127\.0\.0\.1:\d{1,5}/\?key=[\w-]{32,64}", reply["url"])
            url = urlsplit(reply["url"])
            client = http.client.HTTPConnection("127.0.0.1", url.port, timeout=10)
            try:
                client.request("GET", "/?" + url.query)
                login = client.getresponse()
                assert login.status == 303 and login.getheader("Location") == "/"
                cookie = login.getheader("Set-Cookie").split(";", 1)[0]
                login.read()
                client.request("GET", "/", headers={"Cookie": cookie})
                page = client.getresponse()
                assert page.status == 200 and b"<title>Bluefold</title>" in page.read()
            finally:
                client.close()
        finally:
            proc.stdin.close()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                raise
        assert proc.returncode == 0


def exercise(archive, home):
    with archive.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    mock(home / "uname", """case "$1" in
  -r) echo 6.6.0-microsoft-standard-WSL2 ;;
  -m) echo x86_64 ;;
  *) exec /usr/bin/uname "$@" ;;
esac""")
    mock(home / "wslpath", """[ "$#" = 2 ] && [ "$1" = "-u" ] && [ "$2" = "$WINDOWS_ARCHIVE" ] || exit 1
echo "$ARCHIVE" """)
    env = dict(HOME=str(home), PATH=f"{home}:/usr/bin:/bin", UV_OFFLINE="1",
               ARCHIVE=str(archive), WINDOWS_ARCHIVE=WINDOWS_PATH)
    script = (HERE / "wsl.sh").read_text(encoding="utf-8")
    command = ["/bin/sh", "-c", script, "bluefold", WINDOWS_PATH]
    # A corrupted download may not leave an executable or a partial install.
    failed = subprocess.run([*command, "0" * 64], env=env, cwd=home, input=b"", capture_output=True, timeout=60)
    base = home / ".local/share/bluefold"
    assert failed.returncode != 0 and not list(base.iterdir())
    launch([*command, digest], env, home)
    assert (base / f"runtime-{digest}" / "bin/python3").is_file()
    # With a warm cache the archive need not be read a second time.
    launch([*command, digest], {**env, "ARCHIVE": str(home / "missing")}, home)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    if sys.platform != "linux":
        parser.error("Run on Linux with an archive built for this CPU")
    with tempfile.TemporaryDirectory(prefix="Bluefold WSL ") as folder:
        exercise(args.archive.resolve(strict=True), Path(folder))
    print("Verified checksum rejection, cold and cached starts, handshake, UI and shutdown.")
