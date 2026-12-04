"""The analysis itself: clustering, trend slope and labels, monthly series, gaps. No network and no model."""

from __future__ import annotations

from datetime import date

import numpy as np
import pytest
from iv_analyst.cluster import choose_k, cluster, normalise
from iv_analyst.config import AnalystConfig, ConfigError, load_config, parse_config
from iv_analyst.gaps import find_gaps
from iv_analyst.pipeline import analyse
from iv_analyst.terms import distinctive_terms
from iv_analyst.trends import build_series, normalised_slope, shift_month, slope, trend_label, window_launches

from ivcommon.schemas import IdeaCard, Niche

Corpus = tuple[list[IdeaCard], dict[str, list[float]]]


def dump(analysis: object) -> object:
    return (
        [niche.model_dump() for niche in analysis.niches],  # type: ignore[attr-defined]
        {key: [point.model_dump() for point in points] for key, points in analysis.series.items()},  # type: ignore[attr-defined]
        [gap.model_dump() for gap in analysis.gaps],  # type: ignore[attr-defined]
        analysis.assignments,  # type: ignore[attr-defined]
    )


# --------------------------------------------------------------------------- clustering


def test_k_follows_the_corpus_size_inside_the_bounds() -> None:
    assert choose_k(0, 4, 40) == 0
    assert choose_k(3, 4, 40) == 3  # never more clusters than cards
    assert choose_k(100, 4, 40) == 7  # round(sqrt(50))
    assert choose_k(1500, 4, 40) == 27
    assert choose_k(100_000, 4, 40) == 40
    assert choose_k(20, 4, 40) == 4


def test_clustering_is_repeatable(corpus: Corpus, cfg: AnalystConfig) -> None:
    cards, vectors = corpus
    first = analyse(cards, vectors, cfg)
    again = analyse(cards, vectors, cfg)
    shuffled = analyse(list(reversed(cards)), dict(reversed(list(vectors.items()))), cfg)
    assert dump(first) == dump(again) == dump(shuffled)


def test_each_topic_becomes_one_niche_and_complaints_join_the_nearest(corpus: Corpus, cfg: AnalystConfig) -> None:
    cards, vectors = corpus
    analysis = analyse(cards, vectors, cfg)
    assert [niche.size for niche in analysis.niches] == [60, 30, 13]  # largest first, product cards only
    for prefix in ("inv", "fit", "rec"):
        assert len({analysis.assignments[card.id] for card in cards if card.id.startswith(prefix)}) == 1
    assert len(analysis.assignments) == len(cards)
    invoice = next(niche for niche in analysis.niches if "invoice" in niche.top_terms)
    assert analysis.assignments["inv_c_export0"] == invoice.id
    assert invoice.name == " ".join(term.capitalize() for term in invoice.top_terms[:3])


def test_cards_without_a_vector_are_left_out(corpus: Corpus, cfg: AnalystConfig) -> None:
    cards, vectors = corpus
    fewer = {card_id: vector for card_id, vector in vectors.items() if card_id != "fit_p01"}
    analysis = analyse(cards, fewer, cfg)
    assert "fit_p01" not in analysis.assignments
    assert analysis.niches[0].size == 59
    assert analyse(cards, {}, cfg).niches == []


def test_cluster_order_does_not_depend_on_label_numbers() -> None:
    matrix = normalise(np.array([[1.0, 0.0], [0.99, 0.05], [0.0, 1.0], [0.05, 0.99], [0.02, 1.0]]))
    assert cluster(matrix, 2, seed=42, n_init=10) == [[2, 3, 4], [0, 1]]
    assert cluster(matrix, 1, seed=42, n_init=10) == [[0, 1, 2, 3, 4]]


def test_distinctive_terms_prefer_words_that_are_rare_elsewhere() -> None:
    groups = [
        [{"invoice", "saas", "billing"}, {"invoice", "saas"}, {"invoice", "billing", "saas"}, {"invoice", "saas"}],
        [{"recipe", "saas"}, {"recipe", "saas", "meal"}, {"recipe", "saas"}, {"meal", "saas"}],
    ]
    assert distinctive_terms(groups, 2) == [["invoice", "billing"], ["recipe", "meal"]]  # "saas" is everywhere


# --------------------------------------------------------------------------- trend


def test_least_squares_slope() -> None:
    assert slope([1, 2, 3, 4]) == pytest.approx(1.0)
    assert slope([5, 5, 5]) == 0.0
    assert slope([4, 2]) == pytest.approx(-2.0)
    assert slope([7]) == 0.0
    assert normalised_slope([1, 2, 3]) == pytest.approx(0.5)  # slope 1 over mean 2
    assert normalised_slope([0, 0, 0]) == 0.0


@pytest.mark.parametrize(
    ("series", "size", "expected"),
    [
        ([0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5], 30, "rising"),
        ([8, 8, 7, 7, 6, 6, 5, 4, 3, 3, 2, 1], 60, "saturated"),  # large and shrinking
        ([5] * 12, 60, "saturated"),  # large and no longer growing
        ([1] * 12, 12, "flat"),  # small and steady
        ([8, 8, 7, 7, 6, 6, 5, 4, 3, 3, 2, 1], 20, "flat"),  # shrinking but not large
        ([0] * 10 + [1, 2], 3, "flat"),  # steep, but three launches are not a trend
        ([3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5, 6], 200, "rising"),  # large and still growing is rising, not saturated
    ],
)
def test_label_on_synthetic_series(series: list[int], size: int, expected: str) -> None:
    cfg = load_config()
    assert trend_label(normalised_slope(series), sum(series), size, mean_size=34.0, cfg=cfg) == expected


def test_labels_and_slopes_in_the_synthetic_corpus(corpus: Corpus, cfg: AnalystConfig) -> None:
    cards, vectors = corpus
    by_term = {niche.top_terms[0]: niche for niche in analyse(cards, vectors, cfg).niches}
    assert {niche.trend_label for niche in by_term.values()} == {"rising", "flat", "saturated"}
    invoice = next(niche for niche in by_term.values() if "invoice" in niche.top_terms)
    fitness = next(niche for niche in by_term.values() if "fitness" in niche.top_terms)
    recipes = next(niche for niche in by_term.values() if "recipe" in niche.top_terms)
    assert (invoice.trend_label, fitness.trend_label, recipes.trend_label) == ("rising", "saturated", "flat")
    assert invoice.trend_slope == pytest.approx(normalised_slope([0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5]), abs=1e-4)
    assert fitness.trend_slope < 0
    assert recipes.trend_slope == 0.0  # the half-filled newest month is not part of the slope


def test_monthly_series_counts_launches_and_mentions() -> None:
    launches = [date(2026, 1, 3), date(2026, 1, 28), date(2026, 3, 9)]
    mentions = [date(2025, 12, 31), date(2026, 3, 1)]
    series = build_series(launches, mentions, end_month="2026-04")
    assert [(point.month, point.launches, point.mentions) for point in series] == [
        ("2025-12", 0, 1), ("2026-01", 2, 0), ("2026-02", 0, 0), ("2026-03", 1, 1), ("2026-04", 0, 0),
    ]
    assert window_launches(series, "2026-03", 4) == [0, 2, 0, 1]
    assert window_launches(series, "2026-03", 6) == [0, 0, 0, 2, 0, 1]  # months before the series count as zero
    assert shift_month("2026-01", -1) == "2025-12" and shift_month("2025-12", 1) == "2026-01"
    assert build_series([], [], "2026-04") == []


def test_series_in_the_synthetic_corpus(corpus: Corpus, cfg: AnalystConfig) -> None:
    cards, vectors = corpus
    analysis = analyse(cards, vectors, cfg)
    invoice = next(niche for niche in analysis.niches if "invoice" in niche.top_terms)
    series = analysis.series[invoice.id]
    assert series[-1].month == "2026-11"  # every series runs to the newest month in the corpus
    assert sum(point.launches for point in series) == 30
    assert sum(point.mentions for point in series) == 8
    assert [point.month for point in series] == sorted(point.month for point in series)


# --------------------------------------------------------------------------- gaps


def test_gaps_carry_evidence_ids(corpus: Corpus, cfg: AnalystConfig) -> None:
    cards, vectors = corpus
    analysis = analyse(cards, vectors, cfg)
    invoice = next(niche for niche in analysis.niches if "invoice" in niche.top_terms)
    complaint_ids = {f"{card.id}#c0" for card in cards if card.kind == "complaint"}
    assert len(analysis.gaps) == 2  # two complaint themes in the invoice niche, none elsewhere
    for gap in analysis.gaps:
        assert gap.niche_id == invoice.id and gap.niche_name == invoice.name
        assert gap.evidence_ids and set(gap.evidence_ids) <= complaint_ids
        assert gap.complaint_count == len(gap.evidence_ids) == 4
        assert gap.score == pytest.approx(gap.complaint_count / (1 + gap.supply_count), abs=1e-3)
        assert gap.description.startswith("4 complaints about ")
    themes = [{evidence_id.split("#")[0].rstrip("0123") for evidence_id in gap.evidence_ids} for gap in analysis.gaps]
    assert sorted(map(sorted, themes)) == [["inv_c_export"], ["inv_c_late"]]  # complaints are grouped by theme
    assert [gap.id for gap in analysis.gaps] == [f"{invoice.id}-g1", f"{invoice.id}-g2"]
    assert analysis.gaps[0].score >= analysis.gaps[1].score


def _complaint(card_id: str, text: str) -> IdeaCard:
    return IdeaCard(id=card_id, name=text, problem=text, source="hackernews", url=f"https://example.org/{card_id}", kind="complaint")


def test_the_group_with_many_complaints_and_little_supply_ranks_first() -> None:
    cfg = load_config()
    niche = Niche(id="n01", name="Invoicing")
    complaints = [_complaint(f"c{i}", "export to spreadsheet is missing") for i in range(5)] + [
        _complaint(f"d{i}", "reminders arrive late") for i in range(5)
    ]
    complaint_matrix = normalise(np.array([[1.0, 0.05 * i, 0.0] for i in range(5)] + [[0.0, 0.05 * i, 1.0] for i in range(5)]))
    # Six products sit next to the "reminders" complaints, one far from both, none next to "export".
    product_matrix = normalise(np.array([[0.0, 0.1, 1.0]] * 6 + [[0.3, 1.0, 0.3]]))
    gaps = find_gaps(niche, product_matrix, complaints, complaint_matrix, cfg)
    assert [(gap.id, gap.complaint_count, gap.supply_count, gap.score) for gap in gaps] == [
        ("n01-g1", 5, 0, 5.0), ("n01-g2", 5, 6, 0.714),
    ]
    assert gaps[0].evidence_ids == ["c2#c0", "c1#c0", "c3#c0", "c4#c0", "c0#c0"]  # most typical complaint first
    assert "export" in gaps[0].description and "reminders" in gaps[1].description


def test_too_few_complaints_make_no_gap() -> None:
    cfg = load_config()
    lone = [_complaint("c0", "ads everywhere")]
    assert find_gaps(Niche(id="n01", name="x"), normalise(np.ones((3, 2))), lone, normalise(np.ones((1, 2))), cfg) == []


# --------------------------------------------------------------------------- settings


def test_settings_file_is_checked() -> None:
    assert load_config().seed == 42
    with pytest.raises(ConfigError, match="missing"):
        parse_config({"analyst_version": "a1"})
