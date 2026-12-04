import { Check, CircleCheck, CircleHelp, CircleX, Minus, RefreshCw, Scale, ShieldCheck, X } from 'lucide-react';
import type { LucideIcon } from 'lucide-react';

import type { StatusIcon, StatusLook } from '../lib/labels';
import { verdictLook } from '../lib/labels';

const ICONS: Record<StatusIcon, LucideIcon> = {
  go: CircleCheck,
  pivot: RefreshCw,
  nogo: CircleX,
  unknown: CircleHelp,
  pass: Check,
  fail: X,
  skipped: Minus,
};

/** A status as an icon plus a word. The colour only repeats what the text already says. */
export function StatusBadge({ look, large = false }: { look: StatusLook; large?: boolean }) {
  const Icon = ICONS[look.icon];
  return (
    <span className={`badge tone-${look.tone}${large ? ' badge-large' : ''}`}>
      <Icon strokeWidth={2.4} /> {look.label}
    </span>
  );
}

export function VerdictBadge({ verdict, large = false }: { verdict: string; large?: boolean }) {
  return <StatusBadge look={verdictLook(verdict)} large={large} />;
}

export function StabilityBadge({ stability }: { stability: string }) {
  const borderline = stability === 'BORDERLINE';
  const Icon = borderline ? Scale : ShieldCheck;
  return (
    <span
      className={`badge badge-outline ${borderline ? 'tone-warn' : 'tone-neutral'}`}
      title={
        borderline
          ? 'A small change to a weight or to the least confident score changes this verdict.'
          : 'No small change to a weight or score changes this verdict.'
      }
    >
      <Icon strokeWidth={2.2} /> {borderline ? 'BORDERLINE' : 'STABLE'}
    </span>
  );
}
