"""The analysis itself: clustering, term-based names, monthly series, trend labels and gaps.

Pure and deterministic. The same cards and vectors always give the same result, whatever order
the knowledge base returned them in. Model-written names are added afterwards by the service.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from ivcommon.schemas import Gap, IdeaCard, Niche, NichePoint

from .cluster import Matrix, centroids, choose_k, cluster, normalise
from .config import AnalystConfig
from .gaps import find_gaps
from .terms import card_tokens, distinctive_terms, name_from_terms
from .trends import build_series, month_key, normalised_slope, shift_month, trend_label, window_launches

SAMPLE_NAMES = 6


@dataclass
class Analysis:
    niches: list[Niche] = field(default_factory=list)
    series: dict[str, list[NichePoint]] = field(default_factory=dict)
    gaps: list[Gap] = field(default_factory=list)
    assignments: dict[str, str] = field(default_factory=dict)  # card id -> niche id
    samples: dict[str, list[str]] = field(default_factory=dict)  # niche id -> typical card names, for naming


def _matrix(cards: list[IdeaCard], vectors: dict[str, list[float]]) -> Matrix:
    return normalise(np.asarray([vectors[card.id] for card in cards], dtype=np.float64))


def _usable(cards: list[IdeaCard], vectors: dict[str, list[float]], kind: str, dim: int) -> list[IdeaCard]:
    unique = {card.id: card for card in cards if card.kind == kind and len(vectors.get(card.id, ())) == dim}
    return [unique[card_id] for card_id in sorted(unique)]


def analyse(cards: list[IdeaCard], vectors: dict[str, list[float]], cfg: AnalystConfig) -> Analysis:
    product_dims = sorted({len(vectors[card.id]) for card in cards if card.kind == "product" and vectors.get(card.id)})
    if not product_dims:
        return Analysis()
    dim = product_dims[-1]
    products = _usable(cards, vectors, "product", dim)
    complaints = _usable(cards, vectors, "complaint", dim)

    product_matrix = _matrix(products, vectors)
    groups = cluster(product_matrix, choose_k(len(products), cfg.k_min, cfg.k_max), cfg.seed, cfg.n_init)
    centres = centroids(product_matrix, groups)

    # Each complaint card goes to the niche whose centre it is closest to.
    complaint_rows: list[list[int]] = [[] for _ in groups]
    complaint_matrix = _matrix(complaints, vectors) if complaints else np.zeros((0, dim))
    if complaints:
        for row, niche_index in enumerate((complaint_matrix @ centres.T).argmax(axis=1).tolist()):
            complaint_rows[niche_index].append(row)

    terms = distinctive_terms([[card_tokens(products[row]) for row in rows] for rows in groups], cfg.top_terms)
    dated = [card.published_at for card in (*products, *complaints) if card.published_at]
    end_month = month_key(max(dated)) if dated else ""
    slope_end = shift_month(end_month, -1) if end_month and cfg.skip_partial_month else end_month
    mean_size = len(products) / len(groups)

    result = Analysis()
    for index, rows in enumerate(groups):
        niche_id = f"n{index + 1:02d}"
        members = [products[row] for row in rows]
        mentions = [complaints[row] for row in complaint_rows[index]]
        series = build_series(
            (card.published_at for card in members if card.published_at),
            (card.published_at for card in mentions if card.published_at),
            end_month,
        )
        window = window_launches(series, slope_end, cfg.window_months) if slope_end else []
        trend = round(normalised_slope(window), 4)
        niche = Niche(
            id=niche_id,
            name=name_from_terms(terms[index], cfg.name_terms),
            size=len(members),
            trend_slope=trend,
            trend_label=trend_label(trend, sum(window), len(members), mean_size, cfg),
            top_terms=terms[index],
        )
        result.niches.append(niche)
        result.series[niche_id] = series
        for card in (*members, *mentions):
            result.assignments[card.id] = niche_id

        closeness = (product_matrix[rows] @ centres[index]).tolist()
        typical = sorted(range(len(rows)), key=lambda i: (-round(closeness[i], 6), members[i].id))
        result.samples[niche_id] = [members[i].name for i in typical[:SAMPLE_NAMES]]

        result.gaps.extend(
            find_gaps(niche, product_matrix[rows], mentions, complaint_matrix[complaint_rows[index]], cfg)
        )
    result.gaps.sort(key=lambda gap: (-gap.score, gap.id))
    return result
