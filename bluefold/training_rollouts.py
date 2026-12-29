"""Audit local rollout rewards. Only an explicitly opened group returns any text."""

import hashlib
import math
from pathlib import Path

from . import training_audit
from .engine import Problem, data
from .engine.api import call
from .engine.files import digest

_FIELDS = {"verl": ("input", "output", "score"), "normalized": ("prompt", "completion", "reward")}
_PREVIEW_BYTES = 4 * 1024 * 1024
_EXAMPLE = [
    dict(step=42, prompt=prompt, completion=answer, reward=score)
    for prompt, answers in (
        ("What is 7 + 8?", [("14", 0), ("16", 0)]),
        ("What is 3 × 4?", [("7", 0), ("12", 1)]),
        ("What is 20 − 6?", [("14", 1), ("14", 1)]),
        ("What is 9 ÷ 3?", [("3", 1), ("3", 0)]),
    )
    for answer, score in answers
]


def _parse(row, number, schema):
    if not isinstance(row, dict):
        raise Problem(f"Check row {number}. Use one JSON object per rollout.")
    matches = [name for name, fields in _FIELDS.items() if all(key in row for key in fields)]
    if len(matches) != 1 or (schema is not None and matches[0] != schema):
        raise Problem(f"Check row {number}. Use one format throughout the file, either verl or normalized rollouts.")
    name = matches[0]
    prompt, answer, score = (row[key] for key in _FIELDS[name])
    step = row.get("step")
    # An empty generation is useful evidence. Preserve whitespace in both fields.
    if not isinstance(prompt, str) or not prompt.strip() or not isinstance(answer, str):
        raise Problem(f"Check row {number}. Give a nonempty prompt and a text answer.")
    if type(step) is not int or not 0 <= step < 2**53:
        raise Problem(f"Check row {number}. Give a nonnegative integer step.")
    if type(score) not in (float, int) or not math.isfinite(score):
        raise Problem(f"Check row {number}. Give a finite numeric score or reward.")
    return name, step, prompt, answer, score


def _scan(records, group):
    # Index only fingerprints. Neither unselected answers nor prompts accumulate in memory.
    groups = {}
    schema, selected, size, rows = None, None, 0, 0
    for rows, row in enumerate(records, 1):
        if rows > data.LIMIT:
            raise Problem(f"Choose a file with at most {data.LIMIT:,} rollouts.")
        schema, step, prompt, text, score = _parse(row, rows, schema)
        question, answer = prompt.encode(), text.encode()
        key = (step, hashlib.sha256(question).digest())
        if key not in groups:
            item = dict(id=len(groups) + 1, step=step, count=0, distinct=0, min=score, max=score, conflicting=False)
            groups[key] = item, {}
        item, seen = groups[key]
        item["count"] += 1
        item["min"] = min(item["min"], score)
        item["max"] = max(item["max"], score)
        if seen.setdefault(hashlib.sha256(answer).digest(), score) != score:
            item["conflicting"] = True
        item["distinct"] = len(seen)
        if group == item["id"]:
            if selected is None:
                selected = dict(prompt=prompt, answers=[])
                size = len(question)
            size += len(answer)
            if size > _PREVIEW_BYTES:
                raise Problem("Choose a group with at most 4 MiB of prompt and answer text.")
            selected["answers"].append(dict(text=text, score=score))
    if not rows:
        raise Problem("Choose a JSONL file with at least one rollout.")
    return schema, rows, [item for item, _ in groups.values()], selected


@call
def training_rollouts(path=None, example=False, group=None, stamp=None):
    """Summarize exact step and prompt groups. Recheck the entire file before returning a selected group."""
    if type(example) is not bool or example != (path is None):
        raise Problem("Choose one local JSONL file or the simulated example.")
    if group is not None or stamp is not None:
        if type(group) is not int or group < 1 or not isinstance(stamp, str):
            raise Problem("Select a group from the current rollout audit.")
    content = hashlib.sha256()
    try:
        if not example and (str(path).startswith(("//", "\\\\")) or Path(path).suffix.lower() != ".jsonl"):
            raise OSError
        records = _EXAMPLE if example else training_audit._records(Path(path).expanduser(), content)
        schema, rows, items, selected = _scan(records, group)
    except training_audit._TooLarge:
        raise Problem("Keep the file within 500 MB and each rollout within 4 MiB.") from None
    except (OSError, TypeError, ValueError, OverflowError, RuntimeError):
        raise Problem("Choose a readable local UTF-8 JSONL file that is not a link.") from None
    current = digest(_EXAMPLE) if example else content.hexdigest()
    if group is not None:
        if stamp != current:
            raise Problem("The rollout file changed. Review its groups again.", "changed")
        if selected is None:
            raise Problem("Select a group from the current rollout audit.")
        return selected
    repeated = [item for item in items if item["count"] > 1]
    return dict(stamp=current, format="example" if example else schema, rows=rows, groups=len(items),
                comparable=len(repeated), singletons=len(items) - len(repeated),
                flat=sum(item["min"] == item["max"] for item in repeated),
                identical=sum(item["distinct"] == 1 for item in repeated),
                conflicting=sum(item["conflicting"] for item in repeated), items=items)
