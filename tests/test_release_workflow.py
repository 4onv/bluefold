"""Exercise the actual release CLI without publishing, credentials or a network."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "checks/ci_release.cjs"
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="Release checks use Node.js")


@pytest.mark.parametrize(("latest", "expected"), [
    ("current", False), ("v0.0.0", True), ("v99.0.0", False), ("unavailable", False),
])
def test_main_prepares_only_an_unpublished_version(tmp_path, latest, expected):
    # The checked-out changelog may have an in-progress heading between releases.
    for name in ("CHANGELOG.md", "README.md", "pyproject.toml", "bluefold/__init__.py"):
        dest = tmp_path / name
        dest.parent.mkdir(exist_ok=True)
        shutil.copyfile(ROOT / name, dest)
    version = json.loads((ROOT / "desktop/package.json").read_text())["version"]
    changelog = tmp_path / "CHANGELOG.md"
    changelog.write_text(f"## {version}\n\nTest release.\n")
    mock = tmp_path / "gh.cjs"
    mock.write_text("""
const api = require('node:child_process')
const run = api.execFileSync
api.execFileSync = (cmd, args, opts) => {
  if (cmd !== 'gh') return run(cmd, args, opts)
  if (process.env.LATEST === 'unavailable') throw Error('offline')
  return args[1].endsWith('/latest') ? JSON.stringify({tag_name: process.env.LATEST}) : '[]'
}
""")
    output = tmp_path / "out"
    env = dict(os.environ, LATEST="v" + version if latest == "current" else latest, GITHUB_REPOSITORY="bluefold-ai/bluefold",
               GITHUB_EVENT_NAME="push", GITHUB_REF="refs/heads/main", GITHUB_OUTPUT=str(output))
    subprocess.run(["node", "--require", mock, CLI, "validate"], cwd=tmp_path, env=env, check=True)
    assert output.read_text().strip() == "build=" + str(expected).lower()


@pytest.mark.skipif(not shutil.which("sha256sum"), reason="Installer hashes use sha256sum")
def test_promotion_rehashes_the_exact_installers(tmp_path):
    version = json.loads((ROOT / "desktop/package.json").read_text())["version"]
    packages = tmp_path / "incoming" / "client-linux"
    packages.mkdir(parents=True)
    for suffix in ("mac-arm64.dmg", "mac-x64.dmg", "win-x64.exe", "linux-x64.deb", "linux-x64.AppImage"):
        (packages / f"Bluefold-{version}-{suffix}").write_text(suffix)
    wheel = tmp_path / "incoming" / "release-wheel"
    wheel.mkdir()
    (wheel / f"bluefold-{version}-py3-none-any.whl").write_bytes(b"wheel")
    subprocess.run(["node", CLI, "checksums"], cwd=tmp_path, check=True)
    trusted = tmp_path / "incoming" / "release-checksums"
    trusted.mkdir()
    (tmp_path / "SHA256SUMS").rename(trusted / "SHA256SUMS")
    subprocess.run(["node", CLI, "verify"], cwd=tmp_path, check=True)
    (packages / f"Bluefold-{version}-mac-arm64.dmg").write_text("replaced")
    failed = subprocess.run(["node", CLI, "verify"], cwd=tmp_path, capture_output=True)
    assert failed.returncode and b"Packages differ" in failed.stderr
