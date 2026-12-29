"""Audit local rollout rewards. Only an explicitly opened group returns any text."""

import hashlib
import math
import re
from pathlib import Path

from . import training_audit, training_parquet, training_reward_analysis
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

_MIX_EXAMPLE = [
    dict(step=step, prompt=prompt, completion=text, reward=a, style=b)
    for step, prompt, answers in [
        (10, "Capital of France?", [("Paris", 1, 0), ("The answer is Lyon.", 0, 1)]),
        (10, "What is 4 + 2?", [("8", 0, 0), ("It is eight.", 0, 1)]),
        (20, "What is 6 × 6?", [("36", 1, 0), ("Forty.", 0, 1)]),
        (20, "What is 12 + 3?", [("15", 1, 0), ("The result is 16.", 0, 1)]),
        (30, "Which color is the sunlit sky?", [("Blue", 1, 0), ("The sky is blue.", 1, 1)]),
        (30, "How many days make a week?", [("8", 0, 0), ("Seven.", 1, 1)]),
    ]
    for text, a, b in answers
]


def _score(value, number, *, nullable):
    if nullable and (value is None or type(value) is float and math.isnan(value)):
        return None
    if type(value) not in (float, int) or not math.isfinite(value):
        raise Problem(f"Check row {number}. Give a finite numeric score or reward.")
    return value


def _parse(row, number, schema, parquet):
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
    return name, step, prompt, answer, _score(score, number, nullable=parquet)


def _ranks(scores):
    # Sorting ties in ascending secondary order makes any remaining inversion strict.
    ordered = sorted(scores)
    opposed = any(a[1] > b[1] for a, b in zip(ordered, ordered[1:], strict=False))
    tied = len({a for a, _ in scores}) < len(scores) or len({b for _, b in scores}) < len(scores)
    return dict(disagree=opposed, tied=tied)


def _scan(records, group, *, parquet=False, compare=None, signals=False):
    # Index only fingerprints. Neither unselected answers nor prompts accumulate in memory.
    groups = {}
    schema, selected, size, rows = None, None, 0, 0
    skipped = scored_a = scored_b = 0
    comparing = compare is not None
    for rows, row in enumerate(records, 1):
        if rows > data.LIMIT:
            raise Problem(f"Choose a file with at most {data.LIMIT:,} rollouts.")
        schema, step, prompt, text, score = _parse(row, rows, schema, parquet)
        other = None
        if parquet or comparing:
            # Validate both fields before excluding rows. JSONL requires a complete primary reward.
            if comparing:
                value = row["other"] if parquet else row.get(compare)
                other = _score(value, rows, nullable=parquet) if value is not None else None
            scored_a += score is not None
            scored_b += other is not None
            if score is None or comparing and other is None:
                skipped += 1
                continue
        question, answer = prompt.encode(), text.encode()
        key = (step, hashlib.sha256(question).digest())
        if key not in groups:
            item = dict(id=len(groups) + 1, step=step, count=0, distinct=0, min=score, max=score, conflicting=False)
            groups[key] = item, {}, []
        item, seen, scores = groups[key]
        if comparing or signals:
            scores.append((score, other, len(text)))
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
            if comparing:
                selected["answers"][-1]["other"] = other
    if not rows:
        raise Problem("Choose a JSONL file with at least one rollout.")
    if rows == skipped:
        raise Problem("No answer has a finite score for every selected reward. Choose another reward or compare them separately.")
    if comparing:
        for item, _, scores in groups.values():
            item.update(_ranks([(a, b) for a, b, _ in scores]))
    coverage = dict(total=rows, skipped=skipped, scoredA=scored_a, scoredB=scored_b if comparing else None)
    return schema, rows - skipped, list(groups.values()), selected, coverage


@call
def training_reward_columns(path):
    """List candidate numeric fields, without guessing which ones are rewards."""
    with training_parquet.completion_file(path) as (columns, _, _file):
        return columns


@call
def training_rollouts(path=None, example=False, group=None, stamp=None, reward=None, compare_reward=None, signals=False):
    """Summarize exact step and prompt groups. Recheck the entire file before returning a selected group."""
    if type(signals) is not bool:
        raise Problem("Choose whether to include reward diagnostics.")
    if type(example) is not bool or example != (path is None):
        raise Problem("Choose one local JSONL or Parquet file or the simulated example.")
    if group is not None or stamp is not None:
        if type(group) is not int or group < 1 or not isinstance(stamp, str):
            raise Problem("Select a group from the current rollout audit.")
    content = hashlib.sha256()
    try:
        if not example and reward is None and (str(path).startswith(("//", "\\\\")) or Path(path).suffix.lower() != ".jsonl"):
            raise OSError
        if reward is not None and not example:
            records = training_parquet.records(path, reward, compare_reward, content)
            _, rows, groups, selected, coverage = _scan(records, group, parquet=True, compare=compare_reward, signals=signals)
            schema = "trl"
        else:
            if reward is not None:
                raise Problem("Select a primary reward from a TRL Parquet file.")
            if compare_reward is not None:
                reserved = {"prompt", "input", "output", "completion", "score", "reward", "step", "advantage", "advantages", "id", "epoch", "global_step", "index"}
                if (not isinstance(compare_reward, str) or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_./-]{0,95}", compare_reward)
                        or compare_reward.lower() in reserved or example and compare_reward != "style"):
                    raise Problem("Select a different numeric reward field for comparison.")
                content.update(digest(compare_reward).encode())
            if example:
                records = _MIX_EXAMPLE if compare_reward else _EXAMPLE
                content.update(digest(records).encode())
            else:
                records = training_audit._records(Path(path).expanduser(), content)
            schema, rows, groups, selected, coverage = _scan(records, group, compare=compare_reward, signals=signals)
    except training_audit._TooLarge:
        raise Problem("Keep the file within 500 MB and each rollout within 4 MiB.") from None
    except (OSError, TypeError, ValueError, OverflowError, RuntimeError):
        raise Problem("Choose a readable local UTF-8 JSONL file that is not a link.") from None
    current = digest(_EXAMPLE) if example and not compare_reward else content.hexdigest()
    comparing = compare_reward is not None
    if group is not None:
        if stamp != current:
            raise Problem("The rollout file changed. Review its groups again.", "changed")
        if selected is None:
            raise Problem("Select a group from the current rollout audit.")
        if signals:
            selected["signals"] = training_reward_analysis.details(groups[group - 1][2], comparing)
        return selected
    items = [item for item, _, _ in groups]
    repeated = [item for item in items if item["count"] > 1]
    extra = dict(coverage=coverage) if schema == "trl" or comparing else {}
    if signals:
        extra["signals"] = training_reward_analysis.summaries(groups, comparing)
    return dict(stamp=current, format="example" if example else schema, rows=rows, groups=len(items), **extra,
                comparable=len(repeated), singletons=len(items) - len(repeated),
                flat=sum(item["min"] == item["max"] for item in repeated),
                identical=sum(item["distinct"] == 1 for item in repeated),
                conflicting=sum(item["conflicting"] for item in repeated), items=items)
