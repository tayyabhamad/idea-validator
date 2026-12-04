// Small pure helpers over a Verdict, shared by the card, the comparison and the history.

import { DIMENSIONS } from '../api/types';
import type { Dimension, DimensionScore, EvidenceItem, Verdict } from '../api/types';
import { dimensionLabel, formatNumber, verdictLook } from './labels';

export function scoresByDimension(verdict: Verdict): Partial<Record<Dimension, DimensionScore>> {
  const map: Partial<Record<Dimension, DimensionScore>> = {};
  for (const score of verdict.scores) map[score.dimension] = score;
  return map;
}

/** True when the dimension has a number the scorer could back with evidence. */
export function isScored(score: DimensionScore | undefined): score is DimensionScore & { score: number } {
  return score !== undefined && !score.abstained && score.score !== null;
}

/** INSUFFICIENT_EVIDENCE means the engine declined to decide: no score may be presented. */
export function isUndecided(verdict: Verdict): boolean {
  return verdict.verdict === 'INSUFFICIENT_EVIDENCE';
}

/** Only http and https links are followed. Anything else from fetched data stays plain text. */
export function safeHttpUrl(url: string): string | null {
  try {
    const parsed = new URL(url);
    return parsed.protocol === 'http:' || parsed.protocol === 'https:' ? parsed.href : null;
  } catch {
    return null;
  }
}

export function mergeEvidence(current: EvidenceItem[], incoming: EvidenceItem[]): EvidenceItem[] {
  const map = new Map(current.map((item) => [item.evidence_id, item]));
  for (const item of incoming) map.set(item.evidence_id, item);
  return [...map.values()];
}

function headline(verdict: Verdict): string {
  const label = verdictLook(verdict.verdict).label;
  const stability = verdict.sensitivity.runs > 0 ? `, ${verdict.stability.toLowerCase()}` : '';
  const score = !isUndecided(verdict) && verdict.score !== null ? ` at ${formatNumber(verdict.score)}` : '';
  return `${label}${stability}${score}`;
}

/** One line of a before and after comparison. `from` equals `to` when nothing changed. */
export interface VerdictChange {
  label: string;
  from: string;
  to: string;
}

/** What changed between two verdicts of the same idea: the verdict first, then each dimension score that moved. */
export function verdictChanges(before: Verdict, after: Verdict): VerdictChange[] {
  const changes: VerdictChange[] = [{ label: 'Verdict', from: headline(before), to: headline(after) }];
  if (isUndecided(before) || isUndecided(after)) return changes;
  const old = scoresByDimension(before);
  const now = scoresByDimension(after);
  for (const dimension of DIMENSIONS) {
    const a = old[dimension];
    const b = now[dimension];
    if (isScored(a) && isScored(b) && a.score !== b.score) {
      changes.push({ label: dimensionLabel(dimension), from: formatNumber(a.score), to: formatNumber(b.score) });
    }
  }
  return changes;
}

/** The same changes as short sentences. */
export function describeChanges(before: Verdict, after: Verdict): string[] {
  return verdictChanges(before, after).map((change, index) =>
    index === 0 && change.from === change.to ? `Verdict unchanged: ${change.to}.` : `${change.label}: ${change.from} → ${change.to}.`,
  );
}
