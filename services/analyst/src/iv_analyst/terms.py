"""Words: tokens, distinctive terms per niche, and the light stemming used for matching."""

from __future__ import annotations

import math
import re
from collections import Counter

from ivcommon.schemas import IdeaCard

_STOPWORD_TEXT = """
    a about above after again against all also am an and any are as at be because been before being below between
    both but by can could did do does doing down during each few for from further had has have having he her here
    hers him his how i if in into is it its just like made make many may me might more most much must my need new
    no nor not now of off on once one only or other our out over own per same she should so some such than that
    the their them then there these they this those through to too under until up us use used using very via want
    was we were what when where which while who why will with without would you your yours
    app apps application built build building get help helps lets let based tool tools platform product products
    way ways thing things user users people make makes easy easily simple better best
    cannot never don doesn isn won didn wasn aren really still even ever
"""
STOPWORDS = frozenset(_STOPWORD_TEXT.split())
_TOKEN = re.compile(r"[a-z][a-z0-9+#]*")


def tokens(text: str) -> list[str]:
    """Lower-case content words, in order. Stop words and one-letter tokens are left out."""
    return [word for word in _TOKEN.findall(text.lower()) if len(word) > 1 and word not in STOPWORDS]


def card_tokens(card: IdeaCard) -> set[str]:
    return set(tokens(" ".join([card.name, card.summary, card.problem, " ".join(card.niche_tags)])))


def stem(word: str) -> str:
    """Enough to match "invoices" with "invoice". Not a real stemmer."""
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def stems(text: str) -> set[str]:
    return {stem(word) for word in tokens(text)}


def distinctive_terms(groups: list[list[set[str]]], top_n: int) -> list[list[str]]:
    """For each group of documents, the terms that are common inside it and rare outside it.

    The score is p_in * log(p_in / p_all): how often the term appears in the group, weighted by
    how much more often than in the whole corpus. Ties are broken by frequency, then alphabetically,
    so the result does not depend on set ordering.
    """
    total_docs = sum(len(group) for group in groups)
    overall: Counter[str] = Counter()
    for group in groups:
        for doc in group:
            overall.update(doc)
    result: list[list[str]] = []
    for group in groups:
        inside: Counter[str] = Counter()
        for doc in group:
            inside.update(doc)
        min_docs = 2 if len(group) >= 4 else 1
        scored: list[tuple[float, int, str]] = []
        for term, count in inside.items():
            if count < min_docs:
                continue
            p_in = count / len(group)
            p_all = overall[term] / total_docs
            scored.append((p_in * math.log(p_in / p_all), count, term))
        scored.sort(key=lambda row: (-round(row[0], 9), -row[1], row[2]))
        result.append([term for _, _, term in scored[:top_n]])
    return result


def common_terms(docs: list[set[str]], top_n: int) -> list[str]:
    """The most frequent terms across a few documents (used to describe a gap)."""
    counts: Counter[str] = Counter()
    for doc in docs:
        counts.update(doc)
    min_docs = 2 if len(docs) >= 2 else 1
    ranked = sorted(((count, term) for term, count in counts.items() if count >= min_docs), key=lambda row: (-row[0], row[1]))
    return [term for _, term in ranked[:top_n]]


def name_from_terms(terms: list[str], n: int) -> str:
    return " ".join(term.capitalize() for term in terms[:n]) or "Unnamed niche"
