// `RunStatus.result` is an open dictionary in the schema. These readers turn it into typed
// values and fill in defaults, so a missing optional field never crashes a page.

import type {
  ChallengedClaim,
  ChallengeResult,
  DimensionScore,
  DiscoverIdea,
  EvidenceItem,
  Sensitivity,
  Verdict,
  VerdictResult,
} from './types';

type Dict = Record<string, unknown>;

function isDict(value: unknown): value is Dict {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function str(value: unknown, fallback = ''): string {
  return typeof value === 'string' ? value : fallback;
}

function num(value: unknown): number | null {
  return typeof value === 'number' && Number.isFinite(value) ? value : null;
}

function list(value: unknown): unknown[] {
  return Array.isArray(value) ? value : [];
}

function dict<T>(value: unknown): Record<string, T> {
  return isDict(value) ? (value as Record<string, T>) : {};
}

function normalizeScore(raw: unknown): DimensionScore | null {
  if (!isDict(raw) || typeof raw.dimension !== 'string') return null;
  return {
    dimension: raw.dimension as DimensionScore['dimension'],
    score: num(raw.score),
    confidence: num(raw.confidence) ?? 0,
    evidence_ids: list(raw.evidence_ids).filter((id): id is string => typeof id === 'string'),
    features: dict<unknown>(raw.features),
    reason: str(raw.reason),
    rubric_version: str(raw.rubric_version),
    model: str(raw.model),
    abstained: raw.abstained === true,
  };
}

function normalizeSensitivity(raw: unknown): Sensitivity {
  if (!isDict(raw)) return { runs: 0, flipped: 0, flips: [] };
  return {
    runs: num(raw.runs) ?? 0,
    flipped: num(raw.flipped) ?? 0,
    flips: list(raw.flips)
      .filter(isDict)
      .map((flip) => ({ change: str(flip.change), score: num(flip.score) ?? 0, verdict: str(flip.verdict) })),
  };
}

/** Accept anything shaped like the `Verdict` model and return it with every field present. */
export function normalizeVerdict(raw: unknown): Verdict | null {
  if (!isDict(raw) || typeof raw.verdict !== 'string') return null;
  return {
    idea_id: str(raw.idea_id),
    version: num(raw.version) ?? 1,
    run_id: str(raw.run_id),
    verdict: raw.verdict as Verdict['verdict'],
    stability: raw.stability === 'BORDERLINE' ? 'BORDERLINE' : 'STABLE',
    score: num(raw.score),
    confidence: num(raw.confidence),
    gates: dict<string>(raw.gates),
    gate_details: dict<string>(raw.gate_details),
    weights: dict<number>(raw.weights),
    thresholds: dict<number>(raw.thresholds),
    scores: list(raw.scores)
      .map(normalizeScore)
      .filter((score): score is DimensionScore => score !== null),
    weakest_dimension: typeof raw.weakest_dimension === 'string' ? raw.weakest_dimension : null,
    what_would_make_go: list(raw.what_would_make_go)
      .filter(isDict)
      .map((option) => ({
        change: str(option.change),
        kind: str(option.kind, 'score') as Verdict['what_would_make_go'][number]['kind'],
        dimension: typeof option.dimension === 'string' ? option.dimension : null,
        from_score: num(option.from_score),
        to_score: num(option.to_score),
        new_score: num(option.new_score),
        new_verdict: str(option.new_verdict, 'GO'),
        new_stability: str(option.new_stability, 'STABLE'),
      })),
    sensitivity: normalizeSensitivity(raw.sensitivity),
    versions: dict<string>(raw.versions),
    reasons: list(raw.reasons).filter((item): item is string => typeof item === 'string'),
    missing: list(raw.missing).filter((item): item is string => typeof item === 'string'),
  };
}

export function normalizeEvidence(raw: unknown): EvidenceItem[] {
  return list(raw)
    .filter(isDict)
    .filter((item) => typeof item.evidence_id === 'string')
    .map((item) => ({
      evidence_id: str(item.evidence_id),
      card_id: str(item.card_id),
      quote: str(item.quote),
      source: str(item.source),
      url: str(item.url),
      retrieved_at: typeof item.retrieved_at === 'string' ? item.retrieved_at : null,
      card_name: str(item.card_name),
      kind: str(item.kind, 'product'),
      published_at: typeof item.published_at === 'string' ? item.published_at : null,
      rank_score: num(item.rank_score),
    }));
}

/** Result of a validate or what-if run: `{idea_id, title, verdict, evidence}`. */
export function readVerdictResult(result: unknown): VerdictResult | null {
  if (!isDict(result)) return null;
  const verdict = normalizeVerdict(result.verdict);
  if (!verdict) return null;
  return {
    idea_id: str(result.idea_id, verdict.idea_id),
    title: str(result.title),
    verdict,
    evidence: normalizeEvidence(result.evidence),
  };
}

/**
 * The evidence for one idea in any run result. A validate, what-if or challenge result has it at the
 * top (`evidence`); a discover result has it on the idea's own entry (`ideas[].evidence`).
 */
export function readEvidence(result: unknown, ideaId: string): EvidenceItem[] {
  if (!isDict(result)) return [];
  if (Array.isArray(result.evidence)) return normalizeEvidence(result.evidence);
  const entry = list(result.ideas)
    .filter(isDict)
    .find((idea) => idea.idea_id === ideaId);
  return normalizeEvidence(entry?.evidence);
}

/** Result of a challenge run: the verdict result plus `{dimension, claims}`. */
export function readChallengeResult(result: unknown): ChallengeResult | null {
  const base = readVerdictResult(result);
  if (!base || !isDict(result)) return null;
  const claims: ChallengedClaim[] = list(result.claims)
    .filter(isDict)
    .map((claim, index) => ({
      id: str(claim.id, `claim-${index + 1}`),
      text: str(claim.text),
      evidence_ids: list(claim.evidence_ids).filter((id): id is string => typeof id === 'string'),
      dimension: typeof claim.dimension === 'string' ? claim.dimension : null,
      supported: claim.supported === true,
      reason: str(claim.reason),
      missing_ids: list(claim.missing_ids).filter((id): id is string => typeof id === 'string'),
    }));
  return { ...base, dimension: str(result.dimension), claims };
}

/** Result of a discover run: `{ideas: [...]}`, returned in rank order. */
export function readDiscoverResult(result: unknown): DiscoverIdea[] {
  if (!isDict(result)) return [];
  return list(result.ideas)
    .filter(isDict)
    .filter((idea) => typeof idea.idea_id === 'string')
    .map((idea, index) => ({
      idea_id: str(idea.idea_id),
      rank: num(idea.rank) ?? index + 1,
      title: str(idea.title, 'Untitled idea'),
      pitch: str(idea.pitch),
      verdict: str(idea.verdict, 'INSUFFICIENT_EVIDENCE') as DiscoverIdea['verdict'],
      stability: idea.stability === 'BORDERLINE' ? ('BORDERLINE' as const) : ('STABLE' as const),
      score: num(idea.score),
      reason: str(idea.reason),
    }))
    .sort((a, b) => a.rank - b.rank);
}
