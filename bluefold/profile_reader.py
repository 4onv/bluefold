"""Reviewed local conversions of existing reports using installed profiler tools."""

import csv
import io
import os
import shutil
import tempfile
from pathlib import Path

from . import programs
from .engine import Problem
from .engine.api import call
from .engine.files import digest
from .training_files import binary

_MAX_IN = 2 * 1024**3
_MAX_OUT = 16 * 1024**2
_TOOLS = {".nsys-rep": ("nsys",), ".ncu-rep": ("ncu",),
          ".pftrace": ("trace_processor_shell", "trace_processor"),
          ".perfetto-trace": ("trace_processor_shell", "trace_processor")}
_SQL = """SELECT hex(substr(name,1,160)) AS symbol, count(*) AS calls,
sum(dur) AS total_ns, max(dur) AS max_ns FROM slice
WHERE dur >= 0 AND name IS NOT NULL AND name != ''
GROUP BY name ORDER BY total_ns DESC LIMIT 128"""


def _plan(path):
    if not isinstance(path, str) or not path.strip() or path.startswith(("//", "\\\\")) or "\x00" in path or len(path) > 4096:
        raise Problem("Choose one local profiler report.")
    try:
        file = Path(path).expanduser()
    except (RuntimeError, OSError):
        raise Problem("Choose an absolute file path.") from None
    suffix = file.suffix.lower()
    if suffix not in _TOOLS or not file.is_absolute() or file.is_symlink() or not file.is_file():
        raise Problem("Choose an existing local .nsys-rep, .ncu-rep, .pftrace or .perfetto-trace file.")
    info = file.stat()
    if not 0 < info.st_size <= _MAX_IN:
        raise Problem("Choose a nonempty capture of at most 2 GiB.")
    for program in _TOOLS[suffix]:
        binary = shutil.which(program, path=os.pathsep.join(p for p in os.get_exec_path() if os.path.isabs(p)))
        if binary:
            break
    else:
        raise Problem("Install " + " or ".join(_TOOLS[suffix]) + " on this computer or open a converted report instead.", "not_installed")
    name = "capture" + suffix
    args = {
        "nsys": ["stats", "--report", "cuda_gpu_kern_sum", "--format", "csv", "--output", "-", name],
        "ncu": ["--import", name, "--page", "raw", "--csv", "--print-units", "base"],
        "trace_processor_shell": ["-Q", _SQL, name],
        "trace_processor": ["query", "--format", "csv", name, _SQL],
    }[program]
    tool = Path(binary).stat()
    scope = dict(binary=binary, program=program, arguments=args, size=info.st_size,
                 source=str(file), kind="perfetto" if program.startswith("trace_processor") else "nsight")
    scope["stamp"] = digest([scope, info.st_ino, info.st_dev, info.st_mtime_ns, tool.st_ino, tool.st_size, tool.st_mtime_ns])
    return scope


@call
def profile_reader_preview(path):
    """Resolve a fixed reader and the selected file without running a process."""
    return _plan(path)


def _slices(text):
    try:
        reader = csv.DictReader(io.StringIO(text), strict=True)
        rows = []
        for row in reader:
            code = row["symbol"]
            if len(code) > 1280 or len(rows) >= 128:
                raise ValueError
            name = bytes.fromhex(code).decode("utf-8")
            calls, total, longest = (int(row[key]) for key in ("calls", "total_ns", "max_ns"))
            if not name or not 0 < calls < 2**53 or not 0 <= longest <= total < 2**53:
                raise ValueError
            rows.append(dict(name=name, calls=calls, totalNs=total, longestNs=longest))
        if not rows:
            raise ValueError
        return rows
    except (csv.Error, ValueError, KeyError, TypeError):
        raise Problem("No usable Perfetto slice totals. Check the trace and processor version.") from None


@call
def read_profile(path, stamp, approved=False):
    """Convert only a private copy. Never pass a user-controlled flag or query."""
    if approved is not True:
        raise Problem("Approve the report reader first.", "needs_permission")
    scope = _plan(path)
    if scope["stamp"] != stamp:
        raise Problem("The report or reader changed. Review the command again.")
    with tempfile.TemporaryDirectory(prefix="bluefold-profile-") as folder, tempfile.TemporaryFile() as output:
        target = Path(folder) / ("capture" + Path(path).suffix.lower())
        try:
            with binary(scope["source"], _TOOLS, _MAX_IN) as (source, size), target.open("xb") as copy:
                if size != scope["size"]:
                    raise Problem("The report changed. Review the command again.")
                for _ in range((size + 1048575) // 1048576):
                    copy.write(source.read(1048576))
        except OSError:
            raise Problem("Unable to copy the report. Check local storage and file permissions.") from None
        if target.stat().st_size != scope["size"] or _plan(path)["stamp"] != stamp:
            raise Problem("The report or reader changed. Review the command again.")
        try:
            code, _, _ = programs.run([scope["binary"], *scope["arguments"]], out=output, seconds=90, cwd=folder)
        except OSError:
            raise Problem("Could not launch the reviewed reader. Check the installation.") from None
        if code is None:
            raise Problem("The report reader timed out after 90 seconds. Choose a shorter trace.")
        if code:
            raise Problem("The installed reader could not open this capture. Check the tool version and file format.")
        output.seek(0)
        data = output.read(_MAX_OUT + 1)
    if len(data) > _MAX_OUT:
        raise Problem("The exported table exceeds 16 MiB. Choose a smaller capture.")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeError:
        raise Problem("The reader did not return UTF-8 text.") from None
    if scope["kind"] == "perfetto":
        return dict(kind="perfetto", slices=_slices(text))
    # Some versions of nsys print progress before the CSV header.
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if ("Kernel Name" in line and scope["program"] == "ncu" or
                "Total Time (" in line and "Instances" in line and scope["program"] == "nsys"):
            return dict(kind="nsight", csv="\n".join(lines[index:]))
    raise Problem("No kernel table found. Export raw Compute metrics or the Systems CUDA kernel summary.")
