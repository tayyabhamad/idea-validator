// What the live run panel shows, derived from the run status and the events seen so far.

import type { BudgetState, RunEvent, RunStatus } from '../api/types';

export interface Spend {
  tokens: number;
  pages: number;
  cost_usd: number;
  caps: Record<string, number>;
}

export interface RunSummary {
  /** The latest workflow state, for example EVIDENCE. Empty before the first one. */
  state: string;
  /** Agents that have started and not yet finished, in start order. */
  activeAgents: string[];
  spend: Spend | null;
  toolCalls: number;
  modelCalls: number;
}

function numberOr(value: unknown, fallback: number): number {
  return typeof value === 'number' && Number.isFinite(value) ? value : fallback;
}

function spendFrom(data: Record<string, unknown> | BudgetState, previous: Spend | null): Spend {
  const record = data as Record<string, unknown>;
  const caps = typeof record.caps === 'object' && record.caps !== null ? (record.caps as Record<string, number>) : {};
  return {
    tokens: numberOr(record.tokens, previous?.tokens ?? 0),
    pages: numberOr(record.pages, previous?.pages ?? 0),
    cost_usd: numberOr(record.cost_usd, previous?.cost_usd ?? 0),
    caps: Object.keys(caps).length ? caps : (previous?.caps ?? {}),
  };
}

export function eventState(event: RunEvent): string {
  const state = event.data.state;
  return typeof state === 'string' && state ? state : event.message;
}

export function summarizeRun(status: RunStatus | null, events: readonly RunEvent[]): RunSummary {
  let state = '';
  let spend: Spend | null = null;
  let toolCalls = 0;
  let modelCalls = 0;
  const active: string[] = [];

  for (const event of events) {
    switch (event.type) {
      case 'state':
        state = eventState(event) || state;
        break;
      case 'agent_start':
        if (event.agent && !active.includes(event.agent)) active.push(event.agent);
        break;
      case 'agent_end': {
        const index = active.indexOf(event.agent);
        if (index !== -1) active.splice(index, 1);
        break;
      }
      case 'tool_call':
        toolCalls += 1;
        break;
      case 'llm_call':
        modelCalls += 1;
        break;
      case 'spend':
        spend = spendFrom(event.data, spend);
        break;
      default:
        break;
    }
  }

  const over = status?.status === 'done' || status?.status === 'failed';
  // Once the run is over its stored spend is final. Before that the stream is fresher.
  if (status?.spend && (over || !spend)) spend = spendFrom(status.spend, spend);
  return {
    state: state || status?.state || '',
    activeAgents: over ? [] : active,
    spend,
    toolCalls,
    modelCalls,
  };
}

/** One line of text for an event in the activity list. */
export function describeEvent(event: RunEvent): string {
  const data = event.data;
  const parts: string[] = [];
  const text = (value: unknown): string | null => (typeof value === 'string' && value ? value : null);
  const number = (value: unknown): number | null => (typeof value === 'number' ? value : null);

  switch (event.type) {
    case 'state':
      return eventState(event);
    case 'tool_call': {
      parts.push(text(data.tool) ?? event.message ?? 'tool');
      break;
    }
    case 'llm_call': {
      parts.push(text(data.model) ?? event.message ?? 'model');
      const tokensIn = number(data.tokens_in);
      const tokensOut = number(data.tokens_out);
      if (tokensIn !== null || tokensOut !== null) parts.push(`${tokensIn ?? 0} in, ${tokensOut ?? 0} out tokens`);
      const cost = number(data.cost_usd);
      if (cost !== null && cost > 0) parts.push(`$${cost.toFixed(4)}`);
      break;
    }
    default:
      return event.message;
  }
  const latency = number(data.latency_ms);
  if (latency !== null) parts.push(`${latency} ms`);
  if (data.cache_hit === true) parts.push('cache hit');
  const error = text(data.error);
  if (error) parts.push(`error: ${error}`);
  return parts.join(' · ');
}

export const EVENT_LABELS: Record<string, string> = {
  state: 'State',
  agent_start: 'Agent started',
  agent_end: 'Agent finished',
  tool_call: 'Tool call',
  llm_call: 'Model call',
  spend: 'Spend',
  question: 'Question',
  approval_request: 'Approval needed',
  result: 'Result',
  error: 'Error',
  info: 'Info',
};
