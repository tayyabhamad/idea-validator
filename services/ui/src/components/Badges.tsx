import type { StatusLook } from '../lib/labels';
import { verdictLook } from '../lib/labels';

/** A status as a symbol plus a word. The colour only repeats what the text already says. */
export function StatusBadge({ look, large = false }: { look: StatusLook; large?: boolean }) {
  return (
    <span className={`badge tone-${look.tone}${large ? ' badge-large' : ''}`}>
      <span aria-hidden="true">{look.symbol}</span> {look.label}
    </span>
  );
}

export function VerdictBadge({ verdict, large = false }: { verdict: string; large?: boolean }) {
  return <StatusBadge look={verdictLook(verdict)} large={large} />;
}

export function StabilityBadge({ stability }: { stability: string }) {
  const borderline = stability === 'BORDERLINE';
  return (
    <span
      className={`badge badge-outline ${borderline ? 'tone-warn' : 'tone-neutral'}`}
      title={
        borderline
          ? 'A small change to a weight or to the least confident score changes this verdict.'
          : 'No small change to a weight or score changes this verdict.'
      }
    >
      <span aria-hidden="true">{borderline ? '≈' : '='}</span> {borderline ? 'BORDERLINE' : 'STABLE'}
    </span>
  );
}
