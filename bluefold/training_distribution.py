"""Bounded local distribution checks. Raw answers and character shingles never leave the scanner."""

from bisect import bisect_left
from statistics import median

_EDGES = (64, 256, 1024, 4096)
_MAX_PAIR = 4096
_MAX_CHARS = 4_000_000


def _lengths(items):
    if not items:
        return None
    bands = [0] * (len(_EDGES) + 1)
    for n in items:
        bands[bisect_left(_EDGES, n)] += 1
    return dict(count=len(items), median=median(items), p95=sorted(items)[-1 - len(items) // 20],
                longest=max(items), bands=bands)


def _grams(answer):
    s = " ".join(answer.casefold().split())
    return {s[i:i + 3] for i in range(max(1, len(s) - 2))}


class Preferences:
    def __init__(self):
        self.rejected = []
        self.longer = self.equal = self.near = self.checked = self.chars = 0
        self.rows = []

    def observe(self, chosen, rejected, number):
        chosen, rejected = chosen.strip(), rejected.strip()
        self.rejected.append(len(rejected))
        self.longer += len(chosen) > len(rejected)
        self.equal += len(chosen) == len(rejected)
        # Bound the lexical comparison, even for a 500 MB input. Report the denominator.
        length = len(chosen) + len(rejected)
        if max(len(chosen), len(rejected)) > _MAX_PAIR or self.chars + length > _MAX_CHARS:
            return
        self.chars += length
        self.checked += 1
        a, b = _grams(chosen), _grams(rejected)
        if 10 * len(a & b) >= 9 * len(a | b):
            self.near += 1
            if len(self.rows) < 5:
                self.rows.append(number)

    def summary(self, prompts, answers):
        result = dict(prompt=_lengths(prompts), answer=_lengths(answers))
        if self.rejected:
            result.update(rejected=_lengths(self.rejected), preference=dict(
                longer=self.longer, equal=self.equal, shorter=len(self.rejected) - self.longer - self.equal,
                checked=self.checked, similar=self.near, rows=self.rows))
        return result


def compare(profiles):
    # Total variation distance on fixed character bands, independent of split sizes.
    gaps = {}
    for key in ("prompt", "answer", "rejected"):
        a, b = profiles["train"].get(key), profiles["practice"].get(key)
        if a and b:
            gaps[key] = sum(abs(x * b["count"] - y * a["count"])
                            for x, y in zip(a["bands"], b["bands"], strict=True)) / (2 * a["count"] * b["count"])
    return dict(**profiles, gaps=gaps, edges=list(_EDGES))
