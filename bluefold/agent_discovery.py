"""Find likely agent entry points without importing code or starting a provider."""

import ast
import hashlib
import json
import os
import re
import stat
import tomllib
from collections import deque
from pathlib import Path

from . import diagnosis, traces
from .engine import Problem
from .engine.api import call
from .engine.files import digest
from .session_discovery import _directory, _linked, _snapshot

_MAX_FILES = 192
_MAX_BYTES = 6 * 1024 * 1024
_MAX_FILE = 512 * 1024
_MAX_ITEMS = 4096
_MAX_ENTRIES = 24
_IGNORE = {
    "node_modules",
    "venv",
    "env",
    "site-packages",
    "__pycache__",
    "dist",
    "build",
    "vendor",
    "target",
    "coverage",
}
_MANIFESTS = {"requirements.txt", "pyproject.toml", "package.json"}
_LANGUAGE = {
    ".py": "Python",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".mts": "TypeScript",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".mjs": "JavaScript",
    ".cjs": "JavaScript",
}
_FRAMEWORKS = {
    "LangGraph": ("langgraph", "@langchain/langgraph"),
    "LangChain": ("langchain", "langchain-core", "langchain-openai", "@langchain/core", "@langchain/openai"),
    "OpenAI Agents SDK": ("openai-agents", "@openai/agents"),
    "Claude Agent SDK": ("claude-agent-sdk", "@anthropic-ai/claude-agent-sdk"),
    "CrewAI": ("crewai",),
    "Google ADK": ("google-adk", "@google/adk"),
    "LlamaIndex": ("llama-index", "llama-index-core", "llamaindex"),
    "Pydantic AI": ("pydantic-ai", "pydantic-ai-slim"),
}
_TELEMETRY = {
    "OpenTelemetry": ("opentelemetry", "opentelemetry-", "@opentelemetry/"),
    "OpenInference": ("openinference", "openinference-", "@arizeai/openinference-"),
    "Phoenix": ("phoenix", "arize-phoenix", "arize-phoenix-otel", "@arizeai/phoenix-otel"),
    "LangSmith": ("langsmith",),
    "Langfuse": ("langfuse", "@langfuse/"),
}
_ADAPTERS = ("langchain", "openai-agents", "otel", "custom")
_CHANGED = "The project changed. Review the connection again."


def _matches(packages, table):
    return [
        name
        for name, patterns in table.items()
        if any(p.startswith(s) if s.endswith(("-", "/")) else p == s for s in patterns for p in packages)
    ]


def _dependencies(name, text):
    if name == "package.json":
        data = json.loads(text)
        return [
            p
            for key in ("dependencies", "optionalDependencies", "devDependencies", "peerDependencies")
            if isinstance(data.get(key), dict)
            for p in data[key]
        ]
    if name == "pyproject.toml":
        data = tomllib.loads(text)
        lines = data.get("project", {}).get("dependencies", [])
        poetry = data.get("tool", {}).get("poetry", {}).get("dependencies", {})
        lines = [*(lines if isinstance(lines, list) else []), *(poetry if isinstance(poetry, dict) else [])]
    else:
        lines = text.splitlines()
    return [
        m[1].lower().replace("_", "-")
        for line in lines
        if isinstance(line, str) and (m := re.match(r"\s*([a-zA-Z0-9_-]+)(?=\s|\[|[<>=!~;@]|$)", line))
    ]


def _python(text):
    """Only fixed facts go to the optional assistant. Never return AST source segments."""
    tree = ast.parse(text)
    modules, calls = set(), set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(item.name for item in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            modules.add(node.module)
            if node.module == "google":
                modules.update("google." + item.name for item in node.names)
        elif isinstance(node, ast.Call):
            calls.add(getattr(node.func, "id", None) or getattr(node.func, "attr", None))
    names = {"agents": "openai-agents", "llama_index": "llama-index"}
    packages = {names.get(m.split(".")[0], m.split(".")[0].replace("_", "-")) for m in modules}
    if any(m == "google.adk" or m.startswith("google.adk.") for m in modules):
        packages.add("google-adk")
    main = any(
        isinstance(n, ast.If)
        and isinstance(n.test, ast.Compare)
        and isinstance(n.test.left, ast.Name)
        and n.test.left.id == "__name__"
        and len(n.test.ops) == 1
        and isinstance(n.test.ops[0], ast.Eq)
        and isinstance(n.test.comparators[0], ast.Constant)
        and n.test.comparators[0].value == "__main__"
        for n in tree.body
    )
    direct = any(isinstance(n, ast.Expr) and isinstance(n.value, ast.Call) for n in tree.body)
    starts = bool(calls & {"invoke", "ainvoke", "stream", "astream", "run", "run_sync", "run_streamed", "main"})
    graph = "langgraph" in packages and {"StateGraph", "compile"} <= calls
    tracing = bool(packages & {"opentelemetry", "openinference", "phoenix"}) and bool(
        calls & {"instrument", "register", "OTLPSpanExporter", "set_tracer_provider", "add_span_processor"}
    )
    return packages, dict(main=main, graph=graph, starts=starts, tracing=tracing, direct=direct)


def _adapter(frameworks, telemetry, tracing=False):
    if tracing:
        return "otel"
    if "LangChain" in frameworks or "LangGraph" in frameworks:
        return "langchain"
    if "OpenAI Agents SDK" in frameworks:
        return "openai-agents"
    if "OpenTelemetry" in telemetry or "OpenInference" in telemetry:
        return "otel"
    return "custom"


def _selection(path):
    if not isinstance(path, (str, Path)) or not str(path) or not str(path).isprintable():
        raise Problem("Choose a local source folder or Python script.")
    try:
        selected = Path(path).expanduser()
        if not selected.is_absolute() or ".." in selected.parts or str(selected).startswith(("//", "\\\\")):
            raise Problem("Use the full path of a local folder or Python script.")
        info = selected.lstat()
        if _linked(info):
            raise Problem("Choose the original folder or script instead of a link.")
        if stat.S_ISDIR(info.st_mode):
            return selected.resolve(strict=True), None
        if stat.S_ISREG(info.st_mode) and selected.suffix == ".py" and not selected.name.startswith("."):
            return selected.parent.resolve(strict=True), selected.name
    except (OSError, ValueError, RuntimeError):
        pass
    raise Problem("Choose an accessible local source folder or Python script.")


def _files(root, single):
    """Walk breadth first, preferring the source directory over deeper dependencies."""
    pending = deque([()])
    found, truncated, seen = [], False, 0
    if single:
        return [((single,), (root / single).lstat())], False
    while pending and seen < _MAX_ITEMS:
        parts = pending.popleft()
        children = []
        try:
            with _directory(root, parts) as folder, os.scandir(folder) as entries:
                for entry in entries:
                    seen += 1
                    if seen > _MAX_ITEMS:
                        truncated = True
                        break
                    name = entry.name
                    if name.startswith(".") or name in _IGNORE or not name.isprintable():
                        continue
                    try:
                        info = Path(entry.path).lstat() if os.name == "nt" else entry.stat(follow_symlinks=False)
                    except OSError:
                        truncated = True
                        continue
                    if _linked(info):
                        continue
                    if stat.S_ISDIR(info.st_mode):
                        if len(parts) < 6:
                            children.append((*parts, name))
                        else:
                            truncated = True
                    elif stat.S_ISREG(info.st_mode) and (name in _MANIFESTS or Path(name).suffix in _LANGUAGE):
                        found.append(((*parts, name), info))
        except OSError:
            if not parts:
                raise Problem("Cannot read the selected source folder.") from None
            truncated = True
        pending.extend(sorted(children, key=lambda p: (p[-1] != "src", p)))
    found.sort(key=lambda pair: (len(pair[0]), pair[0][-1] not in _MANIFESTS, pair[0][0] != "src", pair[0]))
    return found, truncated or bool(pending)


def _inspect(path):
    root, single = _selection(path)
    files, truncated = _files(root, single)
    candidates, snapshots = [], []
    packages, python_packages, languages = set(), set(), set()
    total = 0
    for parts, info in files:
        if len(snapshots) >= _MAX_FILES:
            truncated = True
            break
        if info.st_size == 0:
            continue
        if info.st_size > _MAX_FILE or total + info.st_size > _MAX_BYTES:
            truncated = True
            continue
        try:
            with _snapshot(root, parts, info) as stream:
                data = stream.read(info.st_size)
            total += len(data)
            name = parts[-1]
            relative = "/".join(parts)
            snapshots.append((relative, hashlib.sha256(data).hexdigest()))
            text = data.decode("utf-8-sig")
            if name in _MANIFESTS:
                declared = _dependencies(name, text)
                packages.update(declared)
                if name != "package.json":
                    python_packages.update(declared)
                languages.add("Node.js" if name == "package.json" else "Python")
                continue
            language = _LANGUAGE[Path(name).suffix]
            languages.add(language)
            if language != "Python":
                imports = re.findall(
                    r"""(?m)^[ \t]*(?:import[ \t]++(?:[^'"\n;]+\bfrom\s*)?|(?:const|let|var)[ \t]++[^\n;=]+=\s*require\(\s*)["']([@\w/-]+)""",
                    text,
                )
                packages.update("/".join(p.split("/")[:2]) if p.startswith("@") else p.split("/")[0] for p in imports)
                continue
            if not single and (
                name.startswith("test_") or name.endswith("_test.py") or "tests" in parts[:-1] or name == "setup.py"
            ):
                continue
            imports, flags = _python(text)
            packages.update(imports)
            python_packages.update(imports)
            local = _matches(imports, _FRAMEWORKS)
            telemetry = _matches(imports, _TELEMETRY)
            conventional = name in {"__main__.py", "main.py", "app.py", "agent.py", "run.py"}
            if not single and name == "__init__.py":
                continue
            starter = flags["direct"] and (len(parts) == 1 or parts[:-1] == ("src",))
            if single or conventional or local or flags["main"] or flags["starts"] or starter:
                # A script invoking a compiled graph is a better launch target than the module defining it.
                rank = (
                    12 * flags["main"]
                    + 6 * flags["starts"]
                    + 3 * flags["graph"]
                    + 2 * bool(local)
                    + conventional
                    + flags["direct"]
                )
                candidates.append((-rank, len(parts), relative, dict(frameworks=local, telemetry=telemetry, **flags)))
        except (OSError, SyntaxError, RecursionError, ValueError, OverflowError, AttributeError):
            truncated = True
    if single and not candidates:
        raise Problem("Choose a readable Python script with valid syntax, up to 512 KiB.")
    frameworks, telemetry = _matches(packages, _FRAMEWORKS), _matches(packages, _TELEMETRY)
    candidates.sort()
    details = [dict(index=i, **c[-1]) for i, c in enumerate(candidates[:_MAX_ENTRIES], 1)]
    py_frameworks, py_telemetry = _matches(python_packages, _FRAMEWORKS), _matches(python_packages, _TELEMETRY)
    adapters = [_adapter(entry["frameworks"] or py_frameworks, py_telemetry, entry["tracing"]) for entry in details]
    report = dict(
        root=str(root),
        frameworks=frameworks,
        telemetry=telemetry,
        languages=sorted(languages),
        detected=adapters[0] if adapters else _adapter(frameworks, telemetry),
        entryAdapters=adapters,
        entries=[c[2] for c in candidates[:_MAX_ENTRIES]],
        scanned=len(snapshots),
        truncated=truncated or len(candidates) > _MAX_ENTRIES,
    )
    return dict(**report, stamp=digest([report, snapshots])), details


@call
def inspect_agent_project(path):
    """Inspect a selected source tree or one Python entry without importing the project."""
    return _inspect(path)[0]


_INSTRUCTION = """Recommend one tracing adapter for a local test from the listed choices. Prefer existing
tracing when present. Dependencies and static call sites are hints. For each numbered Python entry,
main indicates a main guard, direct a top-level call, starts a possible invocation, graph a compiled
graph and tracing a possible instrumentor. Choose an entry or 0 if none looks appropriate. Explain your selection and one check to verify the connection in up
to 800 characters. Never claim the application ran. Do not request credentials, edits or commands."""


def _preview(path):
    project, details = _inspect(path)
    facts = {key: project[key] for key in ("languages", "frameworks", "telemetry", "truncated")}
    prompt = _INSTRUCTION + "\n\n" + json.dumps(dict(**facts, entries=details, adapters=_ADAPTERS))
    return project, dict(prompt=prompt, stamp=digest([project["stamp"], prompt]))


@call
def setup_preview(path):
    """Preview a summary with numbered candidates and no source, filenames or paths."""
    return _preview(path)[1]


@call
def suggest_setup(path, stamp, agent, model=None, effort=None, approved=False):
    """Suggest only. A recommendation never starts a script or modifies a project."""
    if approved is not True:
        raise Problem("Review and approve the connection request before sending it.")
    project, packet = _preview(path)
    schema = diagnosis._object(
        adapter=dict(type="string", enum=list(_ADAPTERS)), entry=dict(type="integer"), reason=diagnosis.TEXT
    )
    answer = diagnosis._request(
        Path(project["root"]),
        dict(message=packet["prompt"], stamp=packet["stamp"]),
        stamp,
        packet["prompt"],
        agent,
        model,
        effort,
        schema,
        "analysis",
    )
    index = answer["entry"]
    if answer["adapter"] not in _ADAPTERS or type(index) is not int or not 0 <= index <= len(project["entries"]):
        raise Problem("The assistant must choose a listed adapter and entry number.", "agent_reply")
    try:
        reason = traces.field(answer["reason"], 800, "a short explanation", multiline=True)
    except Problem as error:
        raise Problem(f"The assistant returned an invalid explanation. {error}", "agent_reply") from None
    if _preview(path)[1] != packet:
        raise Problem(_CHANGED, "not_ready")
    return dict(adapter=answer["adapter"], entry=project["entries"][index - 1] if index else None, reason=reason)
