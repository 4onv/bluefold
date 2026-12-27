"""Which new entries are close to the library: TF-IDF over titles, abstracts and topics, as in arxiv-sanity-lite. Nothing leaves this computer."""

import functools
import math
import re
from collections import Counter

_WORD = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*")
_ENDING = re.compile(r"(?:ations?|ating|ators?|ated?|ates|ions?|ings?|ers?|ed|es|e|s)$")
# Words of every abstract. Others that many entries share count little anyway.
_COMMON = frozenset(
    "about above across after again all also although among and any are around because been before being below between both but can could did does during each either "
    "etc few first for from further had has have having hence here how however into its itself just many may might more most much must new not now only onto other our "
    "ours out over own per propose proposed present paper papers same several she should show shows since some such than that the their them then there these they this those "
    "through thus too two under until upon use used uses using very via was well were what when where whether which while who whose why will with within without work would you your "
    "approach based demonstrate existing find introduce method methods novel recent result results study we".split()
)
LEAST = .1  # read off real lists of about 400 entries: below it, the subject is usually another one


@functools.lru_cache(20_000)
def _stem(word):
    """Train, training and trained count as one word."""
    short = _ENDING.sub("", word)
    return short if len(short) > 3 else word


def _terms(title, text, topics):
    """How often each word and each pair of words occurs. The title and the topics say most, so they count three times."""
    counts = Counter({("topic", topic): 3 for topic in topics})
    for part, weight in ((title, 3), (text, 1)):
        words = [_stem(word) for word in _WORD.findall(part.lower()) if len(word) > 2 and word not in _COMMON]
        for term in [*words, *zip(words, words[1:], strict=False)]:
            counts[term] += weight
    return counts


def closest(library, entries):
    """For each entry the saved title it is closest to and a score up to 1, or None when nothing is close. Both sides are lists of title, text and topics."""
    counted = [_terms(*entry) for entry in [*library, *entries]]
    # What is saved is often still among the new entries. It counts once.
    different = {entry[0]: counts for entry, counts in zip([*library, *entries], counted, strict=True)}
    seen = Counter(term for counts in different.values() for term in counts)
    vectors = []
    for counts in counted:
        # A term of one entry only cannot match anything. It would just make every score small.
        vector = {term: (1 + math.log(n)) * math.log(len(different) / seen[term]) for term, n in counts.items() if seen[term] > 1}
        length = math.sqrt(sum(value * value for value in vector.values())) or 1
        vectors.append({term: value / length for term, value in vector.items()})
    saved = {}
    for i, vector in enumerate(vectors[:len(library)]):
        for term, value in vector.items():
            saved.setdefault(term, []).append((i, value))
    found = []
    for vector in vectors[len(library):]:
        scores = [0] * len(library)
        for term, value in vector.items():
            for i, other in saved.get(term, ()):
                scores[i] += value * other
        best = max(scores, default=0)
        found.append(dict(title=library[scores.index(best)][0], score=round(best, 4)) if best >= LEAST else None)
    return found
