"""Start each packaged desktop client with a clean profile and check the rendered UI."""

import json
import os
import platform
import subprocess
import tempfile
from pathlib import Path

DESKTOP = Path(__file__).resolve().parent
OUT = DESKTOP / "out"
VERSION = json.loads((DESKTOP / "package.json").read_text())["version"]
ARCH = "arm64" if platform.machine().lower() in ("arm64", "aarch64") else "x64"


def asset(extension, system):
    matches = list(OUT.glob(f"*.{extension}"))
    if len(matches) != 1:
        raise RuntimeError(f"Expected one {extension} installer, found {matches}")
    file = matches[0]
    name = f"Bluefold-{VERSION}-{system}-{ARCH}.{extension}"
    return file if file.name == name else file.rename(OUT / name)


def launch(exe, work):
    with tempfile.TemporaryDirectory(dir=work, ignore_cleanup_errors=True) as tmp:
        home = Path(tmp)
        env = dict(os.environ, HOME=tmp, USERPROFILE=tmp, BLUEFOLD_HOME=str(home / ".bluefold"),
                   TEMP=tmp, TMP=tmp, TMPDIR=tmp, UV_OFFLINE="1")
        subprocess.run([exe, "--bluefold-smoke"], cwd=home, env=env, timeout=100, check=True)
        (marker,) = home.glob("bluefold-test-*/smoke.json")
        status = json.loads(marker.read_text())
        if not status["isolated"] or status["version"] != VERSION or not status["count"]:
            raise RuntimeError(f"Unexpected UI result: {status}")
        print(exe.name, status, flush=True)


def check(work):
    if platform.system() == "Darwin":
        dmg = asset("dmg", "mac")
        mount = work / "image"
        subprocess.run(["hdiutil", "attach", "-nobrowse", "-readonly", "-mountpoint", mount, dmg], check=True)
        try:
            app = mount / "Bluefold.app"
            subprocess.run(["codesign", "--verify", "--deep", "--strict", app], check=True)
            launch(app / "Contents/MacOS/Bluefold", work)
        finally:
            subprocess.run(["hdiutil", "detach", mount], check=True)
    elif platform.system() == "Windows":
        installer = asset("exe", "win")
        if os.environ.get("GITHUB_ACTIONS") == "true":
            # Exercise NSIS only on the disposable build machine.
            dest = work / "Bluefold"
            subprocess.run([installer, "/S", f"/D={dest}"], check=True, timeout=180)
            launch(dest / "Bluefold.exe", work)
        else:
            launch(OUT / "win-unpacked/Bluefold.exe", work)
    else:
        image, deb = asset("AppImage", "linux"), asset("deb", "linux")
        subprocess.run([image, "--appimage-extract"], cwd=work, stdout=subprocess.DEVNULL, check=True)
        launch(work / "squashfs-root/AppRun", work)
        subprocess.run(["dpkg-deb", "-x", deb, work / "deb"], check=True)
        (binary,) = (work / "deb/opt").glob("*/bluefold-desktop")
        launch(binary, work)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="bluefold-check-", ignore_cleanup_errors=True) as root:
        check(Path(root))
