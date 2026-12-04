"""What the four scorers share: one run's context, retrieval from kb, calls to the analyst and the
scoring model, and the blend of model judgment with computed features.

For each dimension a scorer does the same four things:
  1. retrieve its own evidence from kb (`POST kb/search`, traced as a tool_call),
  2. compute its features in code,
  3. ask M10 for the model judgment (`POST scorer/score`),
  4. blend the two with the rubric's weights and round to the nearest 0.5.
A score always cites evidence ids from this scorer's own retrieval. With none, it abstains.

A model call refused for the run's budget (HTTP 409 from the tool layer, or from the scoring model
passing it on) is not an abstention: `BudgetRefused` is raised and the route answers 409, so the
orchestrator stops the run and asks the user.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote

from prometheus_client import Counter
from pydantic import ValidationError

from ivcommon.clients import ServiceError, get, post
from ivcommon.schemas import (
    DimensionScore,
    EvidenceItem,
    Gap,
    IdeaCard,
    Niche,
    RubricScoreRequest,
    ScoreRequest,
    SearchFilters,
    SearchRequest,
    SearchResponse,
)
from ivcommon.settings import settings
from ivcommon.trace import Tracer

from .rubrics import blend, feature_score, load_rubric, rubric_id

tracer = Tracer("validators")
ABSTAINED = Counter("iv_validators_abstained_total", "Dimension scores returned as abstained", ["dimension", "why"])
SCORES = Counter("iv_validators_scores_total", "Dimension scores returned with a value", ["dimension"])


class BudgetRefused(RuntimeError):
    """A model call was refused because the run has reached a budget cap."""

    def __init__(self, exceeded: list[str]) -> None:
        super().__init__("budget_exceeded: " + (", ".join(exceeded) or "limit reached"))
        self.exceeded = exceeded


def budget_refusal(error: ServiceError) -> BudgetRefused | None:
    """The refusal behind a 409 `{"detail": "budget_exceeded", "exceeded": [...]}`, or None for any other failure."""
    if error.status != 409 or "budget_exceeded" not in error.detail:
        return None
    try:
        named = json.loads(error.detail).get("exceeded")
    except (ValueError, AttributeError):
        named = None
    return BudgetRefused([str(name) for name in named] if isinstance(named, list) else [])


def _short(error: Exception) -> str:
    return " ".join(str(error).split())[:300]


def unique(items: list[EvidenceItem]) -> list[EvidenceItem]:
    """Evidence items without repeats, in the order they were found."""
    seen: dict[str, EvidenceItem] = {}
    for item in items:
        seen.setdefault(item.evidence_id, item)
    return list(seen.values())


def n_cards(items: list[EvidenceItem]) -> int:
    return len({item.card_id for item in items})


def pick(items: list[EvidenceItem], limit: int) -> list[EvidenceItem]:
    """At most `limit` items for the scoring model: one per card first, then further chunks."""
    items = unique(items)
    first: dict[str, EvidenceItem] = {}
    for item in items:
        first.setdefault(item.card_id, item)
    chosen = list(first.values())
    chosen_ids = {item.evidence_id for item in chosen}
    chosen += [item for item in items if item.evidence_id not in chosen_ids]
    return chosen[:limit]


def interleave(a: list[EvidenceItem], b: list[EvidenceItem]) -> list[EvidenceItem]:
    mixed: list[EvidenceItem] = []
    for index in range(max(len(a), len(b))):
        mixed += a[index : index + 1] + b[index : index + 1]
    return mixed


def evidence_factor(cards: int, config: dict[str, Any]) -> float:
    """Multiplier on the model's confidence: 1 with enough distinct cards, lower when evidence is thin."""
    full, lowest = max(1, int(config["full_cards"])), float(config["min_factor"])
    return min(1.0, max(lowest, cards / full))


@dataclass
class Run:
    """One scorer handling one request. `step` is the scorer's own decision step in the trace."""

    request: ScoreRequest
    scorer: str
    settings: dict[str, Any]
    step: int | None = None
    evidence: dict[str, EvidenceItem] = field(default_factory=dict)  # everything this scorer retrieved

    @property
    def agent(self) -> str:
        return f"validators.{self.scorer}"

    @property
    def run_id(self) -> str:
        return self.request.run_id

    @property
    def idea_text(self) -> str:
        idea = self.request.idea
        return f"{idea.title.strip()}. {idea.text.strip()}".strip(" .") or "idea"

    # ------------------------------------------------------------------ kb
    async def search(self, query: str, *, kinds: list[str] | None = None, top_k: int | None = None) -> list[EvidenceItem]:
        """One kb search. A failed or empty search gives an empty list: the scorer then abstains."""
        config = self.settings["retrieval"]
        body = SearchRequest(
            query=query[: int(config["max_query_chars"])].strip() or "idea",
            top_k=top_k or int(config["top_k"]),
            filters=SearchFilters(kinds=kinds),
            run_id=self.run_id,
        )
        async with tracer.step(
            self.run_id, self.agent, "tool_call", tool="kb.search",
            input={"query": body.query, "kinds": kinds, "top_k": body.top_k}, parent_step=self.step,
        ) as span:
            try:
                raw = await post(f"{settings.kb_url}/search", body, timeout=float(config["timeout_s"]), retries=1)
                response = SearchResponse.model_validate(raw or {})
            except (ServiceError, ValidationError) as exc:
                span.set(error=f"kb search failed: {_short(exc)}", output={"items": 0})
                return []
            floor = config.get("min_rank_score")
            items = [
                item for item in unique(response.items)
                if item.evidence_id and (floor is None or item.rank_score is None or item.rank_score >= float(floor))
            ]
            span.set(output={"items": len(items), "cards": n_cards(items)}, cache_hit=response.cache_hit)
        for item in items:
            self.evidence.setdefault(item.evidence_id, item)
        return items

    async def card(self, card_id: str) -> IdeaCard | None:
        """The full card (stage, funding, signals, customer), or None when kb cannot give it."""
        async with tracer.step(
            self.run_id, self.agent, "tool_call", tool="kb.card", input={"card_id": card_id}, parent_step=self.step
        ) as span:
            try:
                raw = await get(f"{settings.kb_url}/cards/{quote(card_id, safe='')}", timeout=10.0, retries=0)
                return IdeaCard.model_validate(raw)
            except (ServiceError, ValidationError) as exc:
                span.set(error=f"card lookup failed: {_short(exc)}")
                return None

    # ------------------------------------------------------------------ analyst
    async def match_niches(self) -> list[Niche] | None:
        """Niches closest to the idea, best first. None when the analyst did not answer."""
        config = self.settings["analyst"]
        body = {
            "text": self.idea_text[: int(self.settings["retrieval"]["max_query_chars"])],
            # No interests: the niche wanted here is the idea's own, not the one the student likes.
            "interests": [],
            "top_k": int(config["top_k"]),
            "run_id": self.run_id,
            "parent_step": self.step,
        }
        async with tracer.step(
            self.run_id, self.agent, "tool_call", tool="analyst.niches_match", input={"top_k": body["top_k"]},
            parent_step=self.step,
        ) as span:
            try:
                raw = await post(f"{settings.analyst_url}/niches/match", body, timeout=float(config["timeout_s"]), retries=1)
                niches = [Niche.model_validate(item) for item in raw or []]
            except (ServiceError, ValidationError, TypeError) as exc:
                span.set(error=f"niche match failed: {_short(exc)}")
                return None
            span.set(output={"niches": [niche.id for niche in niches]})
            return niches

    async def gaps(self, niche_ids: list[str]) -> list[Gap] | None:
        """Gaps of the given niches. None when the analyst did not answer."""
        if not niche_ids:
            return []
        config = self.settings["analyst"]
        async with tracer.step(
            self.run_id, self.agent, "tool_call", tool="analyst.gaps", input={"niche_ids": niche_ids},
            parent_step=self.step,
        ) as span:
            try:
                raw = await get(
                    f"{settings.analyst_url}/gaps", params={"niche_ids": ",".join(niche_ids), "limit": int(config["gaps_limit"])},
                    timeout=float(config["timeout_s"]), retries=1,
                )
                found = [Gap.model_validate(item) for item in raw or []]
            except (ServiceError, ValidationError, TypeError) as exc:
                span.set(error=f"gaps failed: {_short(exc)}")
                return None
            span.set(output={"gaps": len(found)})
            return found

    # ------------------------------------------------------------------ scoring
    def _abstain(self, dimension: str, features: dict[str, Any], version: str, why: str, reason: str) -> DimensionScore:
        ABSTAINED.labels(dimension, why).inc()
        return DimensionScore(
            dimension=dimension, score=None, confidence=0.0, evidence_ids=[], features=features,  # type: ignore[arg-type]
            reason=f"abstained: {reason}", rubric_version=version, model="", abstained=True,
        )

    async def judge(self, dimension: str, evidence: list[EvidenceItem], features: dict[str, Any]) -> DimensionScore:
        """One dimension score: the model's judgment blended with the feature-derived score."""
        rubric = load_rubric(dimension)
        version = rubric_id(rubric)
        from_features = feature_score(rubric, features)
        features = {**features, "feature_score": from_features, "evidence_cards": n_cards(evidence)}
        supplied = pick(evidence, int(self.settings["evidence"]["per_score"]))
        if not supplied:
            return self._abstain(dimension, features, version, "no_evidence", "the knowledge base returned no evidence to cite")

        body = RubricScoreRequest(
            run_id=self.run_id, dimension=dimension, idea_text=self.idea_text, evidence=supplied,  # type: ignore[arg-type]
            # Only the features the rubric names go to the model, so no retrieved text rides along.
            features={name: features[name] for name in rubric["features"] if features.get(name) is not None},
            profile=self.request.profile, parent_step=self.step,
        )
        judged: DimensionScore | None = None
        async with tracer.step(
            self.run_id, self.agent, "tool_call", tool="scorer.score",
            input={"dimension": dimension, "rubric": version, "evidence": [item.evidence_id for item in supplied]},
            parent_step=self.step,
        ) as span:
            try:
                raw = await post(
                    f"{settings.scorer_url}/score", body, timeout=float(self.settings["scorer"]["timeout_s"]), retries=0
                )
                judged = DimensionScore.model_validate(raw)
                span.set(
                    model=judged.model or None,
                    output={"score": judged.score, "confidence": judged.confidence, "abstained": judged.abstained},
                )
            except ServiceError as exc:
                span.set(error=f"scoring model failed: {_short(exc)}")
                refused = budget_refusal(exc)
                if refused is not None:
                    raise refused from exc
            except ValidationError as exc:
                span.set(error=f"scoring model failed: {_short(exc)}")
        if judged is None:
            return self._abstain(dimension, features, version, "scorer_unavailable", "the scoring model could not be reached")
        if judged.abstained or judged.score is None:
            return self._abstain(dimension, features, version, "model_abstained", "the scoring model gave no valid judgment")
        own = {item.evidence_id for item in supplied}
        cited = [evidence_id for evidence_id in dict.fromkeys(judged.evidence_ids) if evidence_id in own]
        if not cited:
            return self._abstain(dimension, features, version, "no_citation", "the judgment cited no retrieved evidence")

        factor = evidence_factor(n_cards(evidence), self.settings["confidence"])
        SCORES.labels(dimension).inc()
        return DimensionScore(
            dimension=dimension,  # type: ignore[arg-type]
            score=blend(rubric, judged.score, from_features),
            confidence=round(judged.confidence * factor, 3),
            evidence_ids=cited,
            features={**features, "model_score": judged.score, "model_confidence": judged.confidence},
            reason=judged.reason,
            rubric_version=version,
            model=judged.model,
        )
