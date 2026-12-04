"""Gaps: groups of complaints inside a niche that few products address."""

from __future__ import annotations

from ivcommon.schemas import Gap, IdeaCard, Niche

from .cluster import Matrix, centroids, cluster
from .config import AnalystConfig
from .terms import card_tokens, common_terms

MAX_QUOTE_CHARS = 160


def evidence_id(card_id: str) -> str:
    """The first chunk of a card. Every generated idea has to cite ids like this one."""
    return f"{card_id}#c0"


def _one_line(text: str, limit: int = MAX_QUOTE_CHARS) -> str:
    flat = " ".join(text.split())
    return flat if len(flat) <= limit else flat[: limit - 3].rstrip() + "..."


def describe(members: list[IdeaCard]) -> str:
    """A short description from the complaint texts: the shared words, then the most typical complaint."""
    terms = common_terms([card_tokens(card) for card in members], 3)
    typical = members[0]
    quote = _one_line(typical.problem or typical.summary or typical.name or typical.text)
    head = f"{len(members)} complaints about {', '.join(terms)}" if terms else f"{len(members)} complaints"
    return f"{head}: {quote}"


def find_gaps(
    niche: Niche,
    product_matrix: Matrix,
    complaints: list[IdeaCard],
    complaint_matrix: Matrix,
    cfg: AnalystConfig,
) -> list[Gap]:
    """Group the niche's complaints, count the products closest to each group, and rank by complaints over supply.

    `complaints` must be sorted by card id and line up with the rows of `complaint_matrix`.
    Both matrices hold unit-length rows.
    """
    if len(complaints) < cfg.gap_min_complaints:
        return []
    n_groups = max(1, min(cfg.gap_max_groups, round(len(complaints) / cfg.gap_group_size)))
    groups = cluster(complaint_matrix, n_groups, cfg.seed, cfg.n_init)
    centres = centroids(complaint_matrix, groups)

    # A product counts as supply for the complaint group it is closest to, if it is close enough.
    supply = [0] * len(groups)
    if product_matrix.shape[0]:
        similarity = product_matrix @ centres.T
        nearest = similarity.argmax(axis=1).tolist()
        best = similarity.max(axis=1).tolist()
        for group_index, value in zip(nearest, best, strict=True):
            if value >= cfg.gap_supply_min_similarity:
                supply[group_index] += 1

    found: list[Gap] = []
    for index, rows in enumerate(groups):
        if len(rows) < cfg.gap_min_complaints:
            continue
        score = round(len(rows) / (1 + supply[index]), 3)
        if score < cfg.gap_min_score:
            continue
        closeness = (complaint_matrix[rows] @ centres[index]).tolist()
        order = sorted(range(len(rows)), key=lambda i: (-round(closeness[i], 6), complaints[rows[i]].id))
        members = [complaints[rows[i]] for i in order]
        found.append(
            Gap(
                id="",
                niche_id=niche.id,
                niche_name=niche.name,
                description=describe(members),
                evidence_ids=[evidence_id(card.id) for card in members[: cfg.gap_max_evidence_ids]],
                complaint_count=len(rows),
                supply_count=supply[index],
                score=score,
            )
        )
    found.sort(key=lambda gap: (-gap.score, -gap.complaint_count, gap.evidence_ids))
    kept = found[: cfg.gap_max_per_niche]
    for rank, gap in enumerate(kept, start=1):
        gap.id = f"{niche.id}-g{rank}"
    return kept
