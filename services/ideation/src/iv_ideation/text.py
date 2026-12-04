"""Small text comparisons used to spot a renamed copy of an existing product."""

from __future__ import annotations

import re
from difflib import SequenceMatcher

_WORD = re.compile(r"[a-z0-9]+")
_STOPWORD_TEXT = (
    "a an and are as at be by for from in into is it its of on or that the their this to with your you "
    "can will helps help lets app tool platform"
)
_STOPWORDS = frozenset(_STOPWORD_TEXT.split())
# Words that turn "Notion" into "Notion AI" or "Notion App" without making it a different product.
_NAME_FILLER_TEXT = "app apps ai io hq lab labs the inc co pro plus tool tools platform online get try my"
_NAME_FILLER = frozenset(_NAME_FILLER_TEXT.split())


def content_words(text: str) -> set[str]:
    return {word for word in _WORD.findall(text.lower()) if len(word) > 1 and word not in _STOPWORDS}


def name_key(name: str) -> str:
    return "".join(part for part in _WORD.findall(name.lower()) if part not in _NAME_FILLER)


def name_similarity(left: str, right: str) -> float:
    """1.0 for the same name once case, spacing, punctuation and filler words are ignored."""
    a, b = name_key(left), name_key(right)
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a, b).ratio()


def containment(words: set[str], other: set[str]) -> float:
    """Share of `words` that also appear in `other`."""
    return len(words & other) / len(words) if words else 0.0


def title_key(title: str) -> str:
    return "".join(_WORD.findall(title.lower()))


def one_line(text: str, limit: int) -> str:
    flat = " ".join(text.split())
    return flat[:limit]
