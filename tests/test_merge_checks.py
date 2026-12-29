"""Cache hits must be reproducible and dependency installers must stay in the checkout."""

from pathlib import Path

import pytest

from checks import merge_checks as checks


@pytest.fixture
def tools(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    for folder in ("ui", "desktop"):
        root = Path(folder)
        root.mkdir()
        (root / "package.json").write_text("{}")
        (root / "package-lock.json").write_text("{}")
    Path("ui/app.ts").write_text("original")
    calls = []

    def output(args, **kwargs):
        if args[0] == "node":
            return "v22.12.0"
        assert args[:2] == ["git", "ls-files"]
        return b"ui/app.ts\0ui/package.json\0ui/package-lock.json\0"

    def run(*args, cwd=".", env=None):
        calls.append(args)
        if args[:2] in (("npm", "ci"), ("npm", "install")):
            assert args[args.index("--prefix") + 1] == str(Path(cwd).resolve())
            if cwd == ".":
                assert "--no-package-lock" in args and "--no-save" in args
                return
            if cwd == "desktop":
                assert "--ignore-scripts" in args
            tool = Path(cwd, "node_modules", ".bin/vite" if cwd == "ui" else "js-yaml")
            tool.parent.mkdir(parents=True, exist_ok=True)
            tool.touch()
        elif args[:3] == ("npm", "run", "build"):
            assert args[args.index("--outDir") + 1] == str(checks.WINDOW.resolve())
            checks.WINDOW.mkdir(parents=True, exist_ok=True)
            (checks.WINDOW / "index.html").write_text(Path("ui/app.ts").read_text())
        elif args[0].endswith("/playwright"):
            assert env["PLAYWRIGHT_SKIP_BROWSER_GC"] == "1"
        else:
            pytest.fail(f"Unexpected command {args}")

    monkeypatch.setattr(checks.subprocess, "check_output", output)
    monkeypatch.setattr(checks, "run", run)
    return calls


def test_preview_reuses_only_matching_source_dependencies_and_output(tools):
    def build():
        tools.clear()
        index = checks.window(notices=False) / "index.html"
        assert index.read_text() == Path("ui/app.ts").read_text()
        return [call[1] for call in tools]

    assert build() == ["ci", "run"]
    assert build() == []
    Path("ui/app.ts").write_text("updated")
    assert build() == ["run"]
    (checks.WINDOW / "index.html").write_text("corrupt")
    assert build() == ["run"]
    Path("ui/package-lock.json").write_text('{"changed":true}')
    assert build() == ["ci", "run"]
    assert build() == []


def test_installs_are_local_and_browser_cache_is_preserved(tools):
    checks.dependencies("desktop")
    checks.dependencies("desktop")
    checks.browser_tools()
    assert [call[1] for call in tools] == ["ci", "install", "install"]


def test_missing_package_cannot_fall_back_to_parent(tools):
    Path("ui/package.json").unlink()
    with pytest.raises(FileNotFoundError):
        checks.dependencies()
    assert not tools
