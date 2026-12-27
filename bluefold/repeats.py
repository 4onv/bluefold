"""Estimate reliability from independent trials of one configuration, without replaying actions."""

from collections import Counter
from collections.abc import Mapping
from math import comb
from statistics import fmean

from .engine import Problem

STATUSES = ("pass", "fail", "unknown")


def judge(outcome, verdict=None):
    """A failed requirement takes precedence. A missing optional check leaves the answer score intact."""
    if outcome not in STATUSES or verdict is not None and verdict not in STATUSES:
        raise Problem("Use pass, fail or unknown for each check")
    if "fail" in (outcome, verdict):
        return "fail"
    if "unknown" in (outcome, verdict):
        return "unknown"
    return "pass"


def summarize(references, trials, k, require_checks=False, *, cases=None):
    """Average over the same fully scored cases for all three estimates.

    Each case has n trials and c passes. Of the C(n,k) equally likely subsets,
    C(n-c,k) have no pass and C(c,k) have only passes. Never pool trials across
    cases, which would give more weight to cases with more attempts.
    """
    from .traces import answer_capped, check_reference, field, outcome

    if type(k) is not int or not 2 <= k <= 20:
        raise Problem("Choose a whole number of repeats from 2 to 20")
    if type(require_checks) is not bool:
        raise Problem("Choose whether to require external checks")
    if not isinstance(references, Mapping):
        raise Problem("Give one expected answer per case")
    if not isinstance(trials, list) or len(trials) > 5000:
        raise Problem("Give a list of at most 5,000 trials")
    expected = {}
    for name, answer in references.items():
        if field(name, 80, "a case name") != name:
            raise Problem("Remove leading or trailing spaces from the case names")
        expected[name] = field(answer, 16000, "the expected answer", multiline=True)

    # Evidence requirements belong to the case, regardless of trial order.
    checked = {name for name, t in (cases or {}).items() if t.get("verdict") is not None}
    checked.update(t["id"] for t in trials if isinstance(t, dict) and isinstance(t.get("id"), str) and "verdict" in t)
    seen = set()
    counts = {name: Counter() for name in expected}
    total = Counter()
    for index, row in enumerate(trials, 1):
        name = row.get("id") if isinstance(row, dict) else None
        if not isinstance(name, str) or name not in expected:
            raise Problem(f"Trial row {index} needs a case ID from the selected suite")
        if cases is not None:
            check_reference(row, cases[name])
        trial = field(row.get("trial"), 80, f"a trial ID on row {index}")
        if (name, trial) in seen:
            raise Problem(f"Trial row {index} repeats a trial ID for this case")
        seen.add((name, trial))
        actual = field(row.get("response", ""), 16000, f"the answer on row {index}", optional=True, multiline=True)
        if "verdict" in row and row["verdict"] is None:
            raise Problem(f"Use pass, fail or unknown for the verdict on row {index}")
        result = outcome(expected[name], actual, capped=answer_capped(row))
        status = judge(result, row.get("verdict", "unknown" if require_checks or name in checked else None))
        counts[name][status] += 1
        total[status] += 1

    missing = unscored = insufficient = 0
    single, any_pass, all_pass = [], [], []
    for case in counts.values():
        n, c = case.total(), case["pass"]
        if not n:
            missing += 1
        elif case["unknown"]:
            unscored += 1
        elif n < k:
            insufficient += 1
        else:
            subsets = comb(n, k)
            single.append(c / n)
            any_pass.append((subsets - comb(n - c, k)) / subsets)
            all_pass.append(comb(c, k) / subsets)

    return dict(
        k=k, cases=len(expected), eligible=len(single), missing=missing, unscored=unscored, insufficient=insufficient,
        trials=len(trials), passes=total["pass"], failures=total["fail"], unknown=total["unknown"],
        passAt1=fmean(single) if single else None, passAtK=fmean(any_pass) if single else None,
        passAllK=fmean(all_pass) if single else None,
    )
