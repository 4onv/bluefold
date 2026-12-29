"""Exercise the merge helper against real repositories. Git can only use file transport."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from checks import integrate

WEB = Path("bluefold/web")
SOURCE = Path("ui/src/app.ts")
NOTICES = Path("THIRD_PARTY_NOTICES.md")


def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()


def commit(message):
    git("add", "-A")
    git("commit", "-q", "-m", message)
    return git("rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path, monkeypatch):
    for key in list(os.environ):
        if key.startswith("GIT_"):
            monkeypatch.delenv(key)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_ALLOW_PROTOCOL", "file")
    work = tmp_path / "checkout"
    work.mkdir()
    monkeypatch.chdir(work)
    git("init", "-q", "-b", "main")
    git("config", "user.name", "Tester")
    git("config", "user.email", "tests@example.invalid")
    WEB.mkdir(parents=True)
    SOURCE.parent.mkdir(parents=True)
    SOURCE.write_text("original")
    NOTICES.write_text("notices")
    (WEB / "index.html").write_text("initial")
    (WEB / "old.js").write_text("old asset")
    commit("base")
    git("switch", "-qc", "feature")

    def window():
        output = tmp_path / "window"
        output.mkdir(exist_ok=True)
        (output / "index.html").write_text("built " + SOURCE.read_text())
        (output / "new.js").write_text("new asset")
        return output

    checks = []
    monkeypatch.setattr(integrate.merge_checks, "check", checks.append)
    monkeypatch.setattr(integrate.merge_checks, "window", window)

    def run(*args):
        monkeypatch.setattr(sys, "argv", ["integrate.py", *args])
        integrate.main()
        return checks

    return run


def test_source_only_branch_builds_before_commit(repo):
    SOURCE.write_text("changed")
    feature = commit("update UI")
    git("switch", "-q", "main")
    base = git("rev-parse", "HEAD")
    assert repo("merge", "feature", "--local") == [[SOURCE.as_posix()]]
    assert git("log", "-1", "--format=%P") == f"{base} {feature}"
    assert git("show", "HEAD:bluefold/web/index.html") == "built changed"
    assert git("show", "HEAD:bluefold/web/new.js") == "new asset"
    assert not (WEB / "old.js").exists()
    assert git("status", "--porcelain") == ""
    head = git("rev-parse", "HEAD")
    assert repo("merge", "feature", "--local") == [[SOURCE.as_posix()]]
    assert git("rev-parse", "HEAD") == head


@pytest.mark.parametrize("sync", [False, True])
def test_generated_rename_conflicts_use_main_for_sync_and_fresh_build_for_merge(repo, sync):
    SOURCE.write_text("feature")
    (WEB / "old.js").rename(WEB / "feature.js")
    (WEB / "index.html").write_text("feature")
    feature = commit("feature with compiled files")
    git("switch", "-q", "main")
    (WEB / "old.js").rename(WEB / "main.js")
    (WEB / "index.html").write_text("main")
    base = commit("different compiled files")
    if sync:
        git("switch", "-q", "feature")
        assert repo("sync", "--local") == []
        assert git("log", "-1", "--format=%P") == f"{feature} {base}"
        assert not git("diff", "main", "--", WEB)
    else:
        assert repo("merge", "feature", "--local") == [[SOURCE.as_posix()]]
        assert (WEB / "index.html").read_text() == "built feature"
        assert sorted(p.name for p in WEB.iterdir()) == ["index.html", "new.js"]
    assert SOURCE.read_text() == "feature"
    assert not git("status", "--porcelain")


def test_source_conflict_waits_for_explicit_resolution(repo):
    SOURCE.write_text("feature")
    feature = commit("feature")
    git("switch", "-q", "main")
    SOURCE.write_text("main")
    base = commit("main")
    with pytest.raises(SystemExit, match=SOURCE.as_posix()):
        repo("merge", "feature", "--local")
    assert git("diff", "--name-only", "--diff-filter=U") == SOURCE.as_posix()
    assert git("rev-parse", "HEAD") == base
    assert git("rev-parse", "MERGE_HEAD") == feature
    SOURCE.write_text("resolved")
    git("add", SOURCE)
    assert repo("continue") == [[SOURCE.as_posix()]]
    assert (WEB / "index.html").read_text() == "built resolved"
    assert git("log", "-1", "--format=%P") == f"{base} {feature}"


def test_notices_conflict_is_manual_and_abortable(repo):
    NOTICES.write_text("feature")
    commit("notices")
    git("switch", "-q", "main")
    NOTICES.write_text("main")
    base = commit("different notices")
    with pytest.raises(SystemExit, match=NOTICES.name):
        repo("merge", "feature", "--local")
    git("merge", "--abort")
    assert git("rev-parse", "HEAD") == base
    assert NOTICES.read_text() == "main"
    assert not git("status", "--porcelain")


def test_dirty_checkout_left_untouched(repo):
    SOURCE.write_text("work in progress")
    with pytest.raises(SystemExit):
        repo("sync", "--local")
    assert SOURCE.read_text() == "work in progress"
    assert git("branch", "--show-current") == "feature"
    git("switch", "-q", "main")
    git("restore", SOURCE)
    Path("untracked").touch()
    with pytest.raises(SystemExit):
        repo("merge", "feature", "--local")
    assert git("status", "--porcelain") == "?? untracked"


def test_watch_skips_dirty_checkout_resumes_then_stops_on_branch_change(repo, monkeypatch):
    base = git("rev-parse", "HEAD")
    git("switch", "-q", "main")
    Path("new.txt").touch()
    main = commit("main advanced")
    git("switch", "-q", "feature")
    SOURCE.write_text("work in progress")
    visits = []

    def wait(seconds):
        visits.append(seconds)
        if len(visits) == 1:
            assert git("rev-parse", "HEAD") == base
            assert SOURCE.read_text() == "work in progress"
            git("restore", SOURCE)
        else:
            assert len(visits) == 2
            assert git("rev-parse", "HEAD") == main
            git("switch", "-q", "main")

    monkeypatch.setattr(integrate.time, "sleep", wait)
    with pytest.raises(SystemExit, match="Branch changed"):
        repo("sync", "--local", "--watch", "2")
    assert visits == [120, 120]


@pytest.mark.parametrize("after_abort", [False, True])
def test_continue_does_not_take_over_a_manual_merge(repo, monkeypatch, after_abort):
    (WEB / "index.html").write_text("manual")
    feature = commit("manual update")
    git("switch", "-q", "main")
    if after_abort:
        with monkeypatch.context() as patch:
            patch.setattr(integrate.merge_checks, "check", lambda _changes: sys.exit("failed checks"))
            with pytest.raises(SystemExit, match="failed checks"):
                repo("merge", "feature", "--local")
        git("merge", "--abort")
    git("merge", "--no-ff", "--no-commit", "feature")
    before = git("write-tree")
    with pytest.raises(SystemExit, match="No matching"):
        repo("continue")
    assert git("rev-parse", "MERGE_HEAD") == feature
    assert git("write-tree") == before
    assert (WEB / "index.html").read_text() == "manual"


@pytest.fixture
def remote(repo, tmp_path):
    bare = tmp_path / "remote.git"
    git("init", "-q", "--bare", "-b", "main", bare)
    git("remote", "add", "origin", bare)
    git("push", "-q", "origin", "main")
    SOURCE.write_text("change")
    commit("feature")
    git("tag", "-a", "v1", "-m", "never push automatically")
    git("config", "push.followTags", "true")
    git("switch", "-q", "main")

    def remote_head():
        assert not git("-C", bare, "tag")
        return git("-C", bare, "rev-parse", "main")

    return remote_head


@pytest.mark.parametrize("push", [False, True])
def test_push_is_explicit_and_excludes_tags(repo, remote, push):
    base = remote()
    repo("merge", "feature", *(["--push"] if push else []))
    head = git("rev-parse", "HEAD")
    assert head != base
    assert remote() == (head if push else base)


def test_failed_check_leaves_uncommitted_merge_and_unchanged_remote(repo, remote, monkeypatch):
    base = remote()

    def fail(_changes):
        raise subprocess.CalledProcessError(1, "test")

    monkeypatch.setattr(integrate.merge_checks, "check", fail)
    with pytest.raises(subprocess.CalledProcessError):
        repo("merge", "feature", "--push")
    assert remote() == git("rev-parse", "HEAD") == base
    assert git("rev-parse", "MERGE_HEAD") == git("rev-parse", "feature")
    git("merge", "--abort")
    assert not git("status", "--porcelain")


def test_push_cannot_overwrite_newer_remote(repo, remote, monkeypatch):
    git("switch", "-qc", "concurrent")
    Path("another.txt").touch()
    concurrent = commit("other maintainer")
    git("switch", "-q", "main")

    def advance_remote(_changes):
        git("-c", "push.followTags=false", "push", "-q", "origin", "concurrent:main")

    monkeypatch.setattr(integrate.merge_checks, "check", advance_remote)
    with pytest.raises((subprocess.CalledProcessError, SystemExit)):
        repo("merge", "feature", "--push")
    assert remote() == concurrent


def test_edited_index_during_checks_blocks_publication(repo, remote, monkeypatch):
    base = remote()

    def extra_change(_changes):
        Path("unrelated.txt").write_text("new work")
        git("add", "unrelated.txt")

    monkeypatch.setattr(integrate.merge_checks, "check", extra_change)
    with pytest.raises(SystemExit, match="changed during verification"):
        repo("merge", "feature", "--push")
    assert git("rev-parse", "HEAD") == remote() == base
    assert Path("unrelated.txt").read_text() == "new work"


def test_untracked_input_cannot_be_bundled_by_continue(repo, remote, monkeypatch):
    base = remote()
    with monkeypatch.context() as patch:
        patch.setattr(integrate.merge_checks, "check", lambda changes: sys.exit("test failure"))
        with pytest.raises(SystemExit, match="test failure"):
            repo("merge", "feature", "--push")
    new = SOURCE.with_name("missing.ts")
    new.write_text("new input")
    with pytest.raises(SystemExit, match="Untracked files"):
        repo("continue", "--push")
    assert git("rev-parse", "HEAD") == remote() == base
    assert new.read_text() == "new input"
