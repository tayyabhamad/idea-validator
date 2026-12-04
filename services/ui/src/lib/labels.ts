// Display text for schema values. Every status has a word and a symbol, never only a colour.

import type { Dimension, GateName, VerdictLabel } from '../api/types';

export const DIMENSION_LABELS: Record<Dimension, string> = {
  demand_pain: 'Demand and pain',
  competition: 'Competition',
  differentiation: 'Differentiation',
  feasibility: 'Feasibility',
  risk: 'Risk',
  learning: 'Learning and portfolio value',
};

export function dimensionLabel(dimension: string | null | undefined): string {
  if (!dimension) return 'Unknown';
  return DIMENSION_LABELS[dimension as Dimension] ?? humanize(dimension);
}

export const GATE_LABELS: Record<GateName, { title: string; rule: string }> = {
  evidence: { title: 'Evidence', rule: 'Enough independent sources on enough platforms' },
  feasibility: { title: 'Feasibility', rule: 'The build fits the hours in the profile' },
  risk: { title: 'Risk', rule: 'No legal or safety blocker' },
  duplicate: { title: 'Duplicate', rule: 'Not a clone for the same user, unless clearly different' },
};

export interface StatusLook {
  label: string;
  symbol: string;
  tone: 'good' | 'warn' | 'bad' | 'neutral';
}

const VERDICT_LOOKS: Record<VerdictLabel, StatusLook & { meaning: string }> = {
  GO: { label: 'GO', symbol: '✓', tone: 'good', meaning: 'Worth building as described.' },
  PIVOT: { label: 'PIVOT', symbol: '↻', tone: 'warn', meaning: 'Promising, but one part needs to change.' },
  'NO-GO': { label: 'NO-GO', symbol: '✕', tone: 'bad', meaning: 'Not worth building as described.' },
  INSUFFICIENT_EVIDENCE: {
    label: 'INSUFFICIENT EVIDENCE',
    symbol: '?',
    tone: 'neutral',
    meaning: 'Not enough evidence to decide. No verdict is guessed.',
  },
};

export function verdictLook(verdict: string): StatusLook & { meaning: string } {
  return (
    VERDICT_LOOKS[verdict as VerdictLabel] ?? { label: humanize(verdict).toUpperCase(), symbol: '?', tone: 'neutral', meaning: '' }
  );
}

export function gateLook(status: string | undefined): StatusLook {
  if (status === 'pass') return { label: 'Pass', symbol: '✓', tone: 'good' };
  if (status === 'fail') return { label: 'Fail', symbol: '✕', tone: 'bad' };
  return { label: 'Not checked', symbol: '–', tone: 'neutral' };
}

export function humanize(value: string): string {
  const text = value.replace(/[_-]+/g, ' ').trim();
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** 70.5, 3, 0.79: at most two decimals, no trailing zeros. */
export function formatNumber(value: number, digits = 2): string {
  return String(Number(value.toFixed(digits)));
}

export function formatPercent(value: number): string {
  return `${Math.round(value * 100)}%`;
}

export function formatUsd(value: number): string {
  // Run costs are fractions of a cent: up to four decimals, never fewer than two.
  return `$${value.toFixed(4).replace(/0{1,2}$/, '')}`;
}

export function formatInt(value: number): string {
  return Math.round(value).toLocaleString('en-US');
}

export function formatDate(value: string | null | undefined): string {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' });
}

export function formatTime(value: string | null | undefined): string {
  if (!value) return '';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '';
  return date.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit', second: '2-digit' });
}

/** A computed feature value as short text: numbers, booleans, lists and nested values. */
export function formatFeature(value: unknown): string {
  if (value === null || value === undefined) return '—';
  if (typeof value === 'boolean') return value ? 'yes' : 'no';
  if (typeof value === 'number') return formatNumber(value);
  if (typeof value === 'string') return value;
  if (Array.isArray(value)) return value.length ? value.map(formatFeature).join(', ') : 'none';
  return JSON.stringify(value);
}
