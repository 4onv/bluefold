"""Read small, local training recipes as hints. Never import scripts or load model files."""

import ast
import json
import math
import os
import re
import stat
from collections import defaultdict
from pathlib import Path

import yaml

from .session_discovery import _directory, _linked, _snapshot

_MAX_FILE = 256 * 1024
_MAX_TOTAL = 1024 * 1024
_MAX_FILES = 16
_MAX_ITEMS = 2048
_INCOMPLETE = (
    "Some recipe files were skipped or could not be read. Settings may be incomplete."
)
_CONFLICT = "Conflicting recipe hints were omitted. Select a single training recipe to narrow the search."
_METHODS = {
    item.lower(): item
    for item in ("SFT", "DPO", "GRPO", "PPO", "ORPO", "IPO", "KTO", "RLOO", "CPO", "RM")
}
_TUNING = {"lora": "LoRA", "qlora": "QLoRA", "full": "Full", "freeze": "Freeze"}
_FIELDS = {
    "learning_rate": "learningRate",
    "seed": "seed",
    "per_device_train_batch_size": "batch",
    "micro_batch_size": "batch",
    "max_steps": "maxSteps",
    "num_train_epochs": "epochs",
    "num_epochs": "epochs",
    "lora_r": "loraR",
    "lora_rank": "loraR",
    "lora_alpha": "loraAlpha",
    "max_length": "maxLength",
    "max_seq_length": "maxLength",
    "sequence_len": "maxLength",
    "cutoff_len": "maxLength",
    "eval_steps": "evalEvery",
}
_RECIPE = re.compile(
    r"(?:run_)?(?:train(?:ing)?|finetune|fine_tune|sft|dpo|grpo|orpo|ppo|kto|trl|llamafactory|axolotl)(?:[-_][\w-]+)?\.(?:py|ya?ml)"
    r"|(?:[\w-]+[-_])?(?:q?lora|sft|dpo|grpo|orpo|ppo|kto)\.ya?ml"
    r"|(?:config|training_args|training_config|trainer_config|adapter_config|args|recipe|train_config|train_args)\.(?:json|ya?ml)"
    r"|trainer_state\.json",
    re.I,
)


def _unique(pairs):
    mapping = {}
    for key, value in pairs:
        if not isinstance(key, str) or key in mapping:
            raise ValueError
        mapping[key] = value
    return mapping


class _RecipeLoader(yaml.BaseLoader):
    """Read scalar strings only. Do not expand aliases or construct tagged objects."""

    remaining = 8192
    depth = 0

    def compose_node(self, parent, index):
        self.remaining -= 1
        if (
            self.remaining < 0
            or self.depth > 32
            or self.check_event(yaml.AliasEvent)
            or getattr(self.peek_event(), "tag", None)
        ):
            raise ValueError
        self.depth += 1
        result = super().compose_node(parent, index)
        self.depth -= 1
        return result

    def construct_mapping(self, node, deep=False):
        return _unique(self.construct_pairs(node, deep=deep))


def _word(value):
    return value.strip().lower() if isinstance(value, str) else ""


def _number(value, key):
    if isinstance(value, str) and len(value) <= 32:
        try:
            value = float(value)
        except ValueError:
            return None
    if key == "seed":
        return (
            int(value)
            if type(value) in (int, float)
            and 0 <= value < 2**31
            and int(value) == value
            else None
        )
    if (
        type(value) not in (int, float)
        or not 0 < value <= 2**53 - 1
        or not math.isfinite(value)
    ):
        return None
    if key in ("learningRate", "epochs"):
        return value
    return int(value) if int(value) == value else None


def _settings(facts, obj):
    for key, label in _FIELDS.items():
        value = _number(obj.get(key), label)
        if value is not None:
            facts[label].add(value)


def _config(facts, obj):
    if not isinstance(obj, dict):
        raise ValueError
    if "log_history" in obj:
        if isinstance(obj["log_history"], list):
            facts["signals"].add("Trainer state")
            _settings(facts, {k: obj.get(k) for k in ("max_steps", "num_train_epochs")})
        return
    if "model_type" in obj and "architectures" in obj:
        return  # A model's generation max_length is not its training context.
    if "finetuning_type" in obj or ("stage" in obj and "cutoff_len" in obj):
        facts["framework"].add("LlamaFactory")
    elif "base_model" in obj and any(
        k in obj for k in ("micro_batch_size", "sequence_len", "adapter", "rl")
    ):
        facts["framework"].add("Axolotl")
    elif "rlhf_type" in obj or "tuner_type" in obj:
        facts["framework"].add("ms-swift")
    elif "dataset_train_split" in obj and "use_peft" in obj:
        facts["framework"].add("TRL")
    elif "per_device_train_batch_size" in obj:
        facts["framework"].add("Transformers")

    for label in ("TRL", "Transformers", "LlamaFactory", "Axolotl", "ms-swift"):
        if _word(obj.get("framework")) == label.lower():
            facts["framework"].add(label)
    for key in ("stage", "method", "rl", "rlhf_type"):
        if method := _METHODS.get(_word(obj.get(key))):
            facts["method"].add(method)
    for key in ("adapter", "finetuning_type", "tuner_type"):
        if tuning := _TUNING.get(_word(obj.get(key))):
            facts["tuning"].add(tuning)
    if _word(obj.get("peft_type")) == "lora":
        facts["signals"].add("Adapter configuration")
        _settings(facts, {"lora_r": obj.get("r")})
    if (
        obj.get("use_peft") is True or _word(obj.get("use_peft")) == "true"
    ) and "lora_r" in obj:
        facts["tuning"].add("LoRA")
    for section in ("training", "training_args"):
        if isinstance(obj.get(section), dict):
            _settings(facts, obj[section])
    _settings(facts, obj)
    if facts:
        facts["signals"].add("Training configuration")


def _script(facts, text):
    # Follow simple import aliases. Nothing is evaluated, including variable references.
    tree = ast.parse(text)
    names = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and not node.level:
            for item in node.names:
                names[item.asname or item.name] = (node.module.split(".")[0], item.name)
        if isinstance(node, ast.Import):
            for item in node.names:
                module = item.name.split(".")[0]
                names[item.asname or module] = (module, None)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        if isinstance(node.func, ast.Name):
            module, name = names.get(node.func.id, (None, None))
        elif isinstance(node.func, ast.Attribute) and isinstance(
            node.func.value, ast.Name
        ):
            module, _ = names.get(node.func.value.id, (None, None))
            name = node.func.attr
        else:
            continue
        args = {
            k.arg: k.value.value
            for k in node.keywords
            if isinstance(k.value, ast.Constant)
        }
        if module == "peft" and name == "LoraConfig":
            facts["signals"].add("Adapter configuration")
            _settings(
                facts, {"lora_r": args.get("r"), "lora_alpha": args.get("lora_alpha")}
            )
            continue
        if module == "trl" and (
            match := re.fullmatch(r"([A-Z]+|Reward)(Trainer|Config)", name or "")
        ):
            method = _METHODS.get(match[1].lower()) if match[1] != "Reward" else "RM"
            if not method:
                continue
            facts["framework"].add("TRL")
            facts["method"].add(method)
        elif module == "transformers" and name in (
            "Trainer",
            "TrainingArguments",
            "Seq2SeqTrainer",
            "Seq2SeqTrainingArguments",
        ):
            facts["framework"].add("Transformers")
        else:
            continue
        facts["signals"].add(
            "Trainer call" if name.endswith("Trainer") else "Training arguments"
        )
        _settings(facts, args)


def recipe_file(path):
    return path.suffix.lower() in (".py", ".yaml", ".yml") or (
        path.suffix.lower() == ".json" and _RECIPE.fullmatch(path.name) is not None and path.name != "trainer_state.json"
    )


def _location(path, run):
    path = Path(path).expanduser()
    if (
        not path.is_absolute()
        or ".." in path.parts
        or str(path).startswith(("//", "\\\\"))
    ):
        raise ValueError
    info = path.lstat()
    if _linked(info):
        raise ValueError
    if stat.S_ISREG(info.st_mode):
        # A direct recipe selection must not pull in a second recipe beside it.
        if path.name.startswith(".") or path.suffix.lower() in (
            ".db",
            ".sqlite",
            ".sqlite3",
        ):
            raise ValueError
        single = recipe_file(path)
        return path.parent, (), path.name if single else None
    if not stat.S_ISDIR(info.st_mode):
        raise ValueError
    # The log reader names a run with its relative folder, or the root basename
    # for a run in the folder itself. A display label is never a parent path.
    parts = () if run in (None, path.name) else tuple(run.split("/"))
    if len(parts) > 12 or any(
        not p or p.startswith(".") or ":" in p or "\\" in p for p in parts
    ):
        raise ValueError
    return path, parts, None


def _candidates(root, parts, single, notes):
    if single:
        info = (root / single).lstat()
        if info.st_size > _MAX_FILE:
            raise ValueError
        return [(single, info)]
    with _directory(root, parts) as folder, os.scandir(folder) as entries:
        found = []
        for index, entry in enumerate(entries):
            if index >= _MAX_ITEMS:
                notes.add(_INCOMPLETE)
                break
            if not _RECIPE.fullmatch(entry.name):
                continue
            info = (
                Path(entry.path).lstat()
                if os.name == "nt"
                else entry.stat(follow_symlinks=False)
            )
            if (
                _linked(info)
                or not stat.S_ISREG(info.st_mode)
                or not 0 < info.st_size <= _MAX_FILE
            ):
                notes.add(_INCOMPLETE)
                continue
            found.append((entry.name, info))
        if len(found) > _MAX_FILES:
            notes.add(_INCOMPLETE)
        return sorted(found)[:_MAX_FILES]


def inspect_recipe(path, run=None):
    """Summarize local declarations separately from observed training metrics."""
    facts, notes = defaultdict(set), set()
    try:
        if run is not None and not isinstance(run, str):
            raise ValueError
        root, parts, single = _location(path, run)
        budget = _MAX_TOTAL
        for name, info in _candidates(root, parts, single, notes):
            budget -= info.st_size
            if budget < 0:
                notes.add(_INCOMPLETE)
                break
            try:
                with _snapshot(root, (*parts, name), info) as source:
                    text = source.read(info.st_size).decode("utf-8-sig")
                current = defaultdict(set)
                suffix = Path(name).suffix.lower()
                if suffix == ".py":
                    _script(current, text)
                else:
                    obj = (
                        json.loads(text, object_pairs_hook=_unique)
                        if suffix == ".json"
                        else yaml.load(text, Loader=_RecipeLoader)
                    )
                    _config(current, obj)
                for key, values in current.items():
                    facts[key].update(values)
            except (
                OSError,
                ValueError,
                SyntaxError,
                RecursionError,
                OverflowError,
                yaml.YAMLError,
            ):
                notes.add(_INCOMPLETE)
    except (OSError, TypeError, ValueError, RuntimeError):
        notes.add(_INCOMPLETE)

    # TRL and other tools can share Transformers' TrainingArguments.
    if len(facts["framework"]) > 1:
        facts["framework"].discard("Transformers")
    signals = sorted(facts.pop("signals", ()))
    # A QLoRA run can also contain a PEFT adapter_config.json declaring LoRA.
    if "Adapter configuration" in signals and "QLoRA" not in facts["tuning"]:
        facts["tuning"].add("LoRA")
    if any(len(options) > 1 for options in facts.values()):
        notes.add(_CONFLICT)
    unique = {k: next(iter(v)) for k, v in facts.items() if len(v) == 1}
    summary = {key: unique.pop(key, None) for key in ("framework", "method", "tuning")}
    ambiguous = any(len(facts[key]) > 1 for key in summary)
    return dict(
        **summary,
        settings={} if ambiguous else unique,
        signals=signals,
        notes=sorted(notes),
    )
