"""Presence checks use local fixtures and a simulated saved host. No external commands run."""

import json
import os
import re
import shlex
import subprocess
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest

from bluefold import agents, api, catalog, computers, platforms
from bluefold.engine import Problem
from bluefold.engine.files import write_json


def forbidden(*args, **kwargs):
    pytest.fail("Unexpected file read, process launch or connection")


@pytest.fixture(autouse=True)
def isolate(monkeypatch):
    for key in ("PATH", "VIRTUAL_ENV", "CONDA_PREFIX"):
        monkeypatch.setenv(key, "")
    monkeypatch.setattr(computers, "ssh", forbidden)
    monkeypatch.setattr(subprocess, "Popen", forbidden)
    monkeypatch.setattr(os, "system", forbidden)


def command(folder, name):
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (name + ".cmd" if platforms.WINDOWS else name)
    path.write_text("echo ran > unexpected.txt\n" if platforms.WINDOWS else "#!/bin/sh\necho ran > unexpected.txt\n")
    path.chmod(0o755)
    return path


def test_static_support_links_to_known_tools_without_scanning(monkeypatch):
    with monkeypatch.context() as guard:
        guard.setattr(os, "get_exec_path", forbidden)
        guard.setattr(os, "scandir", forbidden)
        guard.setattr(Path, "open", forbidden)
        data = api.tool_support()
    extra = {row["id"]: row for row in data["extra"]}
    assert len(extra) == len(data["extra"]) and extra.keys().isdisjoint(catalog.ORDER)
    assert {"deepspeed", "megatron", "nvidia-smi", "pytorch", "nsight-compute", "cuda", "ssh", *agents.AGENTS} <= extra.keys()
    assert extra.keys() <= data["checks"].keys() <= set(catalog.ORDER) | extra.keys()
    assert data["checks"]["trl"] == dict(commands=["trl"], packages=["trl"])
    assert set(data["checks"]["llama.cpp"]["commands"]) == {"llama-cli", "llama-server"}
    for key, tool in extra.items():
        assert tool["name"] and tool["what"] and tool["actions"], key
        assert "installed" not in tool and "version" not in tool
    for check in data["checks"].values():
        assert check["commands"] or check["packages"]
        assert all(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", word) for word in check["commands"] + check["packages"])


@pytest.mark.parametrize("approval", [False, None, 1, "true"])
def test_all_checks_require_explicit_approval(monkeypatch, approval):
    monkeypatch.setattr(os, "get_exec_path", forbidden)
    monkeypatch.setattr(computers, "known", forbidden)
    for options in ({}, {"environment": "missing"}, {"computer": "gpu", "host": "test@gpu"}):
        with pytest.raises(Problem) as error:
            api.tool_inventory(**options, approved=approval)
        assert error.value.code == "needs_permission"


def test_path_scans_named_executables_only_and_never_runs_them(place, monkeypatch):
    folder = place / "private PATH"
    for name in ("vllm", "nvcc", "unknown-tool"):
        command(folder, name)
    (folder / "ncu").mkdir()
    if not platforms.WINDOWS:
        command(folder, "nvidia-smi").chmod(0o600)
    command(place / "relative", "deepspeed")
    command(place, "nsys")
    monkeypatch.setenv("PATH", os.pathsep.join(["", ".", "relative", str(folder), str(folder)]))
    data = api.tool_inventory(approved=True)
    assert data == dict(commands=["nvcc", "vllm"], packages=[], scannedPackages=False, partial=False)
    assert not (place / "unexpected.txt").exists()


def test_selected_venv_excludes_path_and_reads_only_directory_names(place, monkeypatch):
    root = place / "private environment"
    command(root / ("Scripts" if platforms.WINDOWS else "bin"), "deepspeed")
    command(root / ("Scripts" if platforms.WINDOWS else "bin"), "python")
    command(place / "elsewhere", "nvcc")
    monkeypatch.setenv("PATH", str(place / "elsewhere"))
    monkeypatch.setenv("CONDA_PREFIX", str(place / "other"))
    (place / "other/Lib/site-packages/torch-2.8.dist-info").mkdir(parents=True)
    site = root / "lib/python3.13t/site-packages"
    for name in ("Flash_Attn-2.7.1+cu128.dist-info", "trl-1.0.dist-info", "unknown_name-3.dist-info",
                 "vllm-latest.dist-info", "triton-3.3.0.egg-info"):
        (site / name).mkdir(parents=True)
    (site / "megatron_core-1.0.dist-info").touch()
    (site / "trl-1.0.dist-info/METADATA").write_text("private content")
    (site / "cached.pth").write_text("import forbidden\n")
    (root / "lib64/python3.11/site-packages/inspect_ai-0.4.dist-info").mkdir(parents=True)
    (root / "lib/python2.7/site-packages/transformers-5.dist-info").mkdir(parents=True)
    if os.name != "nt":
        (site / "peft-1.dist-info").symlink_to(site / "trl-1.0.dist-info", target_is_directory=True)
    with monkeypatch.context() as guard:
        guard.setattr(Path, "open", forbidden)
        guard.setattr("builtins.open", forbidden)
        result = api.tool_inventory(environment=str(root), approved=True)
    assert result == dict(commands=["deepspeed"], packages=["flash-attn", "inspect-ai", "trl"], scannedPackages=True, partial=False)
    assert "private" not in json.dumps(result)
    assert not (place / "unexpected.txt").exists()


def test_active_environments_and_bounded_path(place, monkeypatch):
    for key, package in (("VIRTUAL_ENV", "triton"), ("CONDA_PREFIX", "vllm")):
        root = place / key
        (root / f"Lib/site-packages/{package}-1.0.dist-info").mkdir(parents=True)
        monkeypatch.setenv(key, str(root))
    command(place / "last", "ncu")
    monkeypatch.setenv("PATH", os.pathsep.join([str(place / "absent")] * 128 + [str(place / "last")]))
    assert api.tool_inventory(approved=True) == dict(commands=[], packages=["triton", "vllm"], scannedPackages=True, partial=True)


def test_windows_script_names_and_environment_layout(place, monkeypatch):
    monkeypatch.setattr(platforms, "WINDOWS", True)
    root = place / "win-env"
    command(root / "Scripts", "torchrun")
    command(root / "bin", "nvcc")
    (root / "Lib/site-packages/megatron_core-0.13.0.dist-info").mkdir(parents=True)
    assert api.tool_inventory(environment=str(root), approved=True) == dict(
        commands=["torchrun"], packages=["megatron-core"], scannedPackages=True, partial=False,
    )


def test_limits_number_of_python_sites(place, monkeypatch):
    root = place / "env"
    for version in range(10, 25):
        (root / f"lib/python3.{version}/site-packages/trl-1.dist-info").mkdir(parents=True)
    scanned = []
    original = os.scandir

    def track(path):
        if Path(path).name == "site-packages":
            scanned.append(path)
        return original(path)

    with monkeypatch.context() as guard:
        guard.setattr(os, "scandir", track)
        result = api.tool_inventory(environment=str(root), approved=True)
    assert 0 < len(scanned) <= 12 and result["partial"]
    assert result["packages"] == ["trl"]


@pytest.mark.parametrize("dirname,limit", [("lib", 512), ("Lib/site-packages", 8192)])
def test_directory_walk_is_bounded_and_reports_partial_results(place, monkeypatch, dirname, limit):
    root = place / "env"
    (root / "Lib/site-packages").mkdir(parents=True)
    (root / "lib").mkdir(exist_ok=True)
    original = os.scandir

    def entries():
        for _ in range(limit + 1):
            yield SimpleNamespace(name="unrelated")
        pytest.fail("Directory entry budget exceeded")

    @contextmanager
    def bounded(path):
        if Path(path) == root / dirname:
            yield entries()
        else:
            with original(path) as files:
                yield files

    with monkeypatch.context() as guard:
        guard.setattr(os, "scandir", bounded)
        result = api.tool_inventory(environment=str(root), approved=True)
    assert result == dict(commands=[], packages=[], scannedPackages=True, partial=True)


def test_environment_requires_a_real_absolute_site_folder(place):
    (place / "env/Lib/site-packages").mkdir(parents=True)
    for path in ("", " ", "env", ".", place.anchor, str(place / "missing"), str(place), "x\0y", "x" * 4097, 3):
        with pytest.raises(Problem):
            api.tool_inventory(environment=path, approved=True)


@pytest.mark.skipif(os.name == "nt", reason="Creating directory symlinks can require elevated privileges")
def test_symlinked_lib_parent_never_counts_external_packages(place):
    root = place / "venv"
    (root / "lib64/python3.11/site-packages/torch-2.7.dist-info").mkdir(parents=True)
    outside = place / "elsewhere"
    (outside / "site-packages/trl-1.0.dist-info").mkdir(parents=True)
    (root / "Lib").symlink_to(outside, target_is_directory=True)
    assert api.tool_inventory(environment=str(root), approved=True)["packages"] == ["torch"]


@pytest.mark.parametrize("blocked", ["lib", "Lib/site-packages"])
def test_unreadable_package_tree_preserves_path_results_without_leaking_paths(place, monkeypatch, blocked):
    root = place / "private-env"
    site = root / ("lib/python3.10/site-packages" if blocked == "lib" else blocked)
    (site / "trl-1.0.dist-info").mkdir(parents=True)
    command(place / "programs", "ncu")
    monkeypatch.setenv("PATH", str(place / "programs"))
    monkeypatch.setenv("VIRTUAL_ENV", str(root))
    original = os.scandir

    def restricted(path):
        if Path(path) == root / blocked:
            raise PermissionError(13, "Permission denied", str(path))
        return original(path)

    with monkeypatch.context() as guard:
        guard.setattr(os, "scandir", restricted)
        result = api.tool_inventory(approved=True)
        with pytest.raises(Problem, match="site-packages") as error:
            api.tool_inventory(environment=str(root), approved=True)
    assert result == dict(commands=["ncu"], packages=[], scannedPackages=False, partial=True)
    assert "private-env" not in str(error.value) and not error.value.detail


@pytest.fixture
def saved_host(monkeypatch):
    monkeypatch.setattr(platforms, "WINDOWS", False)
    write_json(computers.file(), {"lab": {"host": "owner@gpu-box"}})
    return dict(computer="lab", host="owner@gpu-box", approved=True)


def test_ssh_must_match_the_reviewed_saved_destination(saved_host, monkeypatch):
    for other in ({"host": None}, {"computer": None}, {"host": "invalid host"}, {"computer": "missing"}, {"environment": "env"}):
        with pytest.raises(Problem):
            api.tool_inventory(**(saved_host | other))
    write_json(computers.file(), {"lab": {"host": "owner@other-box"}})
    with pytest.raises(Problem, match="changed"):
        api.tool_inventory(**saved_host)
    monkeypatch.setattr(platforms, "WINDOWS", True)
    with pytest.raises(Problem) as error:
        api.tool_inventory(**saved_host)
    assert error.value.code == "not_supported"


def test_ssh_uses_only_the_fixed_command_inventory_and_discards_paths(saved_host, monkeypatch):
    calls = []

    def fake(host, command, given, seconds):
        calls.append((host, command, given.decode(), seconds))
        return b"/private/commands/trl\nunknown\nncu\nncu\ntriton\ncli=nvcc\nvllm\nbluefold-check-complete\n"

    monkeypatch.setattr(computers, "ssh", fake)
    result = api.tool_inventory(**saved_host)
    assert result == dict(commands=["ncu", "vllm"], packages=[], scannedPackages=False, partial=False)
    (host, command, script, seconds), = calls
    assert (host, command, seconds) == ("owner@gpu-box", "sh -s", 20)
    names = sorted({word for item in api.tool_support()["checks"].values() for word in item["commands"]})
    assert shlex.split(script.split("; do", 1)[0]) == ["for", "cmd", "in", *names]
    assert 'command -v "$cmd"' in script and '[ -x "$p" ]' in script and 'printf \'%s\\n\' "$cmd"' in script
    assert host not in script and saved_host["computer"] not in script.split()
    assert "--version" not in script and "pip " not in script


@pytest.mark.parametrize("raw", [b"", b"ncu\n", b"/private/location\n" * 1024 + b"bluefold-check-complete\n"])
def test_incomplete_or_excessive_ssh_response_is_discarded(saved_host, monkeypatch, raw):
    monkeypatch.setattr(computers, "ssh", lambda *a, **kw: raw)
    with pytest.raises(Problem, match="incomplete") as error:
        api.tool_inventory(**saved_host)
    assert "private" not in str(error.value) and not error.value.detail
