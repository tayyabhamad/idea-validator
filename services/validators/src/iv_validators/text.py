"""Small text helpers used to compute features in code: word sets, similarity, keyword matching."""

from __future__ import annotations

import math
import re
from collections.abc import Iterable
from difflib import SequenceMatcher

_WORD = re.compile(r"[a-z0-9]+")
_MARKERS = re.compile(r"<{3,}|>{3,}")
_SUFFIXES = ("ing", "ers", "er", "ed", "es", "s")
# Words that say nothing about what an idea or a product is.
_COMMON = """
a about after all also an and any are as at be because been but by can could do does for from had has have
how i if in into is it its just like more most my new no not of on one only or other our out over so some
than that the their them then there these they this to too up use used using very was we were what when
which who will with would you your app tool platform product service based helps help lets let users user
people make makes get gets via per
"""
STOPWORDS = frozenset(_COMMON.split())


def stem(word: str) -> str:
    """A crude stem, enough to match 'planner' with 'planning' and 'issues' with 'issue'."""
    for suffix in _SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            word = word[: -len(suffix)]
            break
    if len(word) > 4 and word.endswith("e"):
        word = word[:-1]
    if len(word) > 3 and word[-1] == word[-2]:
        word = word[:-1]
    return word


def tokens(text: str) -> frozenset[str]:
    """Stemmed content words of a text."""
    return frozenset(stem(word) for word in _WORD.findall(text.lower()) if len(word) > 1 and word not in STOPWORDS)


def similarity(a: Iterable[str], b: Iterable[str]) -> float:
    """Shared words over the geometric mean of the two set sizes (0 to 1)."""
    left, right = set(a), set(b)
    if not left or not right:
        return 0.0
    return round(len(left & right) / math.sqrt(len(left) * len(right)), 3)


def name_ratio(a: str, b: str) -> float:
    """Character similarity of two names, ignoring case, spaces and punctuation (0 to 1).
    A name of ten or more characters that sits whole inside the other counts as the same name."""
    left, right = "".join(_WORD.findall(a.lower())), "".join(_WORD.findall(b.lower()))
    if len(left) < 4 or len(right) < 4:
        return 0.0
    if min(len(left), len(right)) >= 10 and (left in right or right in left):
        return 1.0
    return round(SequenceMatcher(None, left, right).ratio(), 3)


def keyword_pattern(keyword: str) -> re.Pattern[str]:
    """Whole-word match with an optional plural. A trailing * matches any word ending."""
    body = keyword.strip().lower()
    if body.endswith("*"):
        return re.compile(r"\b" + re.escape(body[:-1]) + r"\w*")
    return re.compile(r"\b" + re.escape(body) + r"(?:s|es)?\b")


def clean(text: str, limit: int) -> str:
    """One line of bounded length that cannot contain a look-alike of a data block marker."""
    flat = _MARKERS.sub(" ", " ".join(str(text).split()))
    return " ".join(flat.split())[:limit].rstrip()
