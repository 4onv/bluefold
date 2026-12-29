"""Inspect metadata of a local PEFT LoRA checkpoint. No tensor payloads or pickle files."""

import json
import math
import re
import stat
from pathlib import Path

from .engine import Problem
from .engine.api import call
from .session_discovery import _linked
from .training_files import binary

_WIDTH = {"F64": 8, "F32": 4, "F16": 2, "BF16": 2, "I64": 8, "I32": 4, "I16": 2, "I8": 1,
          "U64": 8, "U32": 4, "U16": 2, "U8": 1, "BOOL": 1}
_PAIR = re.compile(r"(.+)\.lora_([AB])\.weight")
_LIMIT = 8 * 2**20


def _unique(items):
    result = dict(items)
    if len(result) != len(items):
        raise ValueError
    return result


def _metadata(folder):
    with binary(folder / "adapter_config.json", {".json"}, 2**20) as (stream, size):
        config = json.loads(stream.read(size), object_pairs_hook=_unique)
        if not isinstance(config, dict) or config.get("peft_type") != "LORA":
            raise Problem("Choose a PEFT LoRA adapter directory.")
        if type(config.get("r")) is not int or not 0 < config["r"] < 2**31:
            raise Problem("The LoRA configuration needs a positive integer rank.")
    with binary(folder / "adapter_model.safetensors", {".safetensors"}) as (stream, size):
        length = int.from_bytes(stream.read(8), "little")
        if not 2 <= length <= min(size - 8, _LIMIT):
            raise Problem("Check the safetensors header length. The maximum is 8 MiB.")
        raw = stream.read(length)
        if not raw.startswith(b"{"):
            raise ValueError
        header = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
        header.pop("__metadata__", None)
        if len(header) > 100_000:
            raise Problem("Choose a checkpoint with at most 100,000 tensors.")
        return config, header, size - 8 - length


def _dimensions(header, total):
    tensors, regions = {}, []
    for name, item in header.items():
        shape, dtype = item["shape"], item["dtype"]
        start, end = item["data_offsets"]
        if (not isinstance(shape, list) or len(shape) > 16
                or any(type(n) is not int or not 0 <= n <= 2**53 for n in shape)
                or type(start) is not int or type(end) is not int or not 0 <= start <= end <= total):
            raise ValueError
        if dtype not in _WIDTH:
            raise Problem("An unsupported tensor dtype prevents a complete byte count check.")
        if end - start != _WIDTH[dtype] * math.prod(shape):
            raise Problem("A tensor shape and dtype disagree with its byte range.")
        regions.append((start, end))
        if match := _PAIR.fullmatch(name):
            tensors.setdefault(match[1], {})[match[2]] = (shape, dtype)
    offset = 0
    for start, end in sorted(regions):
        if start != offset:
            raise Problem("Tensor ranges overlap or leave a gap.")
        offset = end
    if total != offset:
        raise Problem("The byte ranges do not account for the entire tensor payload.")
    if not tensors:
        raise Problem("No standard linear LoRA A/B tensors found. Embedding-only and custom layouts are unsupported.")
    return tensors


@call
def training_adapter(path):
    """Check paired linear matrices and byte ranges. Never open the configured base model."""
    try:
        if not isinstance(path, (str, Path)) or not str(path).strip() or str(path).startswith(("//", "\\\\")):
            raise OSError
        folder = Path(path).expanduser()
        info = folder.lstat()
        if not stat.S_ISDIR(info.st_mode) or _linked(info):
            raise OSError
        config, header, size = _metadata(folder)
        tensors = _dimensions(header, size)
    except (OSError, ValueError, TypeError, RuntimeError, KeyError, OverflowError):
        raise Problem("Check adapter_config.json and adapter_model.safetensors in one local directory. Links and pickle files are unsupported.") from None

    rank, ranks, types = config["r"], set(), set()
    custom = bool(config.get("rank_pattern"))
    pairs = parameters = missing = invalid = mismatched = 0
    for sides in tensors.values():
        if len(sides) != 2:
            missing += 1
            continue
        (a, left), (b, right) = sides["A"], sides["B"]
        if len(a) != 2 or len(b) != 2 or min(*a, *b) == 0 or a[0] != b[1] or left != right or left not in {"F16", "F32", "F64", "BF16"}:
            invalid += 1
            continue
        pairs += 1
        types.add(left)
        parameters += math.prod(a) + math.prod(b)
        ranks.add(a[0])
        if not custom and a[0] != rank:
            mismatched += 1
    base, revision = config.get("base_model_name_or_path"), config.get("revision")
    return dict(rank=rank, custom=custom, pairs=pairs, parameters=parameters, ranks=sorted(ranks),
                dtypes=sorted(types), other=len(header) - sum(map(len, tensors.values())),
                missing=missing, invalid=invalid, mismatched=mismatched,
                base=isinstance(base, str) and bool(base.strip()),
                pinned=isinstance(revision, str) and bool(re.fullmatch("[a-fA-F0-9]{40}", revision)))
