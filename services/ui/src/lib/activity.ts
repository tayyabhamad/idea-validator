// The live run in plain words. The stream carries one event per state change, agent step, tool
// call and model call. This turns them into a short list a person can follow. The raw events are
// still shown, behind "Technical details".

import type { RunEvent } from '../api/types';
import { humanize } from './labels';
import { eventState } from './runSummary';
import { findStep } from './workflows';

export type ActivityKind = 'stage' | 'step' | 'calls' | 'note' | 'question' | 'approval' | 'result' | 'error';

export interface ActivityItem {
  key: string;
  kind: ActivityKind;
  title: string;
  detail: string;
  /** Stages and agent steps are `running` until they end. Other lines have no status. */
  status: 'running' | 'done' | null;
  ts: string | null;
  durationMs: number | null;
}

const AGENT_LABELS: Record<string, string> = {
  orchestrator: 'Orchestrator',
  demand_pain: 'Demand and pain scorer',
  competition_differentiation: 'Competition and differentiation scorer',
  feasibility_learning: 'Feasibility and learning scorer',
  risk: 'Risk scorer',
  skeptic: 'Skeptic',
  critic: 'Critic',
  debate: 'Skeptic and critic',
  scout: 'Scout',
  scouts: 'Scouts',
  ideator: 'Ideator',
  ideation: 'Ideator',
  gap_analyst: 'Gap analyst',
  analyst: 'Analyst',
  scorer: 'Scoring model',
  validators: 'Scorers',
  verdict: 'Verdict engine',
  kb: 'Knowledge base',
  tools: 'Tool layer',
  profile: 'Profile store',
  create: 'Idea store',
};

const STEP_TITLES: Record<string, string> = {
  demand_pain: 'Scoring demand and pain',
  competition_differentiation: 'Scoring competition and differentiation',
  feasibility_learning: 'Scoring feasibility and learning value',
  risk: 'Scoring risk',
  skeptic: 'The skeptic argues against the scores',
  critic: 'The critic checks each objection against the evidence',
  debate: 'Skeptic and critic debate the scores',
  scout: 'Scouts look for more evidence on the web',
  scouts: 'Scouts look for more evidence on the web',
  ideator: 'Drafting ideas that fit your profile',
  gap_analyst: 'Reading complaints for gaps',
  analyst: 'Matching niches and trends',
  create: 'Saving the idea',
};

/** "idea.ab12.SCORE.demand_pain" and "demand_pain" both name the demand scorer: the last part counts. */
function lastPart(agent: string): string {
  return agent.split('.').filter(Boolean).at(-1) ?? agent;
}

/** A readable name for an agent or step name from the stream. */
export function agentLabel(agent: string): string {
  const part = lastPart(agent);
  return AGENT_LABELS[part.toLowerCase()] ?? findStep(part)?.label ?? humanize(part.toLowerCase());
}

function stepTitle(agent: string): string {
  const part = lastPart(agent);
  return STEP_TITLES[part.toLowerCase()] ?? findStep(part)?.activity ?? agentLabel(agent);
}

/** A step named after a workflow state repeats the stage line above it. */
function isStateStep(agent: string): boolean {
  return findStep(lastPart(agent)) !== undefined;
}

// Service and path pattern to a phrase. `null` hides bookkeeping calls from the plain list.
const CALL_PHRASES: [service: string, path: RegExp, phrase: string | null][] = [
  ['kb', /search/, 'Searched the knowledge base'],
  ['kb', /ingest/, 'Added new pages to the knowledge base'],
  ['kb', /./, 'Looked up the sources'],
  ['tools', /fetch/, 'Fetched web pages'],
  ['tools', /llm/, 'Asked the language model'],
  ['tools', /./, null],
  ['scouts', /./, 'Searched the web for more evidence'],
  ['validators', /./, 'Ran a scorer'],
  ['scorer', /./, 'Scored with the fine-tuned model'],
  ['verdict', /./, 'Applied the verdict rules'],
  ['critic', /guard.*budget/, null],
  ['critic', /guard/, 'Checked the input against the guardrails'],
  ['critic', /./, 'Checked claims against the evidence'],
  ['ideation', /ideate/, 'Drafted ideas'],
  ['ideation', /gaps/, 'Analysed gaps'],
  ['ideation', /skeptic/, 'Raised objections'],
  ['analyst', /./, 'Matched niches and trends'],
  ['profile', /./, null],
];

/** "svc:kb:POST:/search" in the cluster and "kb.search" in the development mock. */
function parseTool(tool: string): { service: string; path: string } {
  const parts = tool.split(':');
  if (parts[0] === 'svc' && parts.length >= 4) return { service: parts[1] ?? '', path: parts.slice(3).join(':') };
  const [service = tool, ...rest] = tool.split('.');
  return { service, path: `/${rest.join('/')}` };
}

function text(value: unknown): string {
  return typeof value === 'string' ? value : '';
}

/** What a tool or model call did, or null for a call that is only bookkeeping. */
export function callPhrase(event: RunEvent): string | null {
  const tool = text(event.data.tool) || (event.type === 'tool_call' ? event.message : '');
  if (event.type === 'llm_call') {
    const model = text(event.data.model);
    return tool === 'model-server' || model.includes('scorer') ? 'Scored with the fine-tuned model' : 'Asked the language model';
  }
  if (!tool) return 'Used a tool';
  const { service, path } = parseTool(tool);
  const hit = CALL_PHRASES.find(([name, pattern]) => name === service && pattern.test(path));
  return hit ? hit[2] : `Called ${tool}`;
}

function sentence(value: string): string {
  const trimmed = value.trim();
  return trimmed.charAt(0).toUpperCase() + trimmed.slice(1);
}

function between(start: string | null, end: string | null): number | null {
  if (!start || !end) return null;
  const length = new Date(end).getTime() - new Date(start).getTime();
  return Number.isFinite(length) && length >= 0 ? length : null;
}

interface Draft extends ActivityItem {
  agent?: string;
  counts?: Map<string, number>;
  cached?: number;
}

function openStep(items: Draft[], agent: string): Draft | undefined {
  for (let index = items.length - 1; index >= 0; index -= 1) {
    const item = items[index];
    if (item && item.kind === 'step' && item.status === 'running' && item.agent === agent) return item;
  }
  return undefined;
}

/**
 * The activity list for a run. `over` is true once the run is done or failed: nothing is shown
 * as still running after that.
 */
export function buildActivity(events: readonly (RunEvent & { key?: string })[], kind: string, over: boolean): ActivityItem[] {
  const items: Draft[] = [];
  let stage: Draft | null = null;

  const add = (event: RunEvent & { key?: string }, item: Partial<Draft> & Pick<Draft, 'kind' | 'title'>): Draft => {
    const draft: Draft = { key: event.key ?? `item-${items.length}`, detail: '', status: null, ts: event.ts, durationMs: null, ...item };
    items.push(draft);
    return draft;
  };
  const closeStage = (ts: string | null) => {
    if (!stage) return;
    stage.status = 'done';
    stage.durationMs = between(stage.ts, ts);
    stage = null;
  };

  for (const event of events) {
    switch (event.type) {
      case 'state': {
        const name = eventState(event);
        closeStage(event.ts);
        if (name === 'DONE' || name === 'FAILED') break; // the result or error line says it
        const step = findStep(name, kind);
        stage = add(event, {
          kind: 'stage',
          title: step?.activity ?? humanize(name.toLowerCase()),
          detail: step?.hint ?? '',
          status: 'running',
        });
        break;
      }
      case 'agent_start':
        if (!isStateStep(event.agent)) add(event, { kind: 'step', title: stepTitle(event.agent), status: 'running', agent: event.agent });
        break;
      case 'agent_end': {
        const open = openStep(items, event.agent);
        if (open) {
          open.status = 'done';
          open.durationMs = between(open.ts, event.ts);
        } else if (event.data.reused === true && !isStateStep(event.agent)) {
          add(event, {
            kind: 'step',
            title: stepTitle(event.agent),
            detail: 'Nothing changed, so the stored result is reused.',
            status: 'done',
          });
        }
        break;
      }
      case 'tool_call':
      case 'llm_call': {
        const phrase = callPhrase(event);
        const error = text(event.data.error);
        if (error) {
          add(event, { kind: 'note', title: 'A call failed. The run goes on if it can.', detail: error });
          break;
        }
        if (!phrase) break;
        const last = items.at(-1);
        const group = last?.kind === 'calls' ? last : add(event, { kind: 'calls', title: '', counts: new Map(), cached: 0 });
        const counts = group.counts ?? new Map<string, number>();
        counts.set(phrase, (counts.get(phrase) ?? 0) + 1);
        group.counts = counts;
        group.cached = (group.cached ?? 0) + (event.data.cache_hit === true ? 1 : 0);
        group.title = [...counts].map(([name, count]) => (count > 1 ? `${name} ×${count}` : name)).join(' · ');
        group.detail = group.cached > 0 ? `${group.cached} answered from the cache` : '';
        break;
      }
      case 'info':
        // A traced decision of the orchestrator carries its step name as `tool`: technical only.
        if (!text(event.data.tool) && event.message) add(event, { kind: 'note', title: sentence(event.message) });
        break;
      case 'question':
        add(event, { kind: 'question', title: 'A question for you', detail: event.message });
        break;
      case 'approval_request':
        add(event, { kind: 'approval', title: 'Your approval is needed', detail: event.message });
        break;
      case 'result':
        closeStage(event.ts);
        add(event, { kind: 'result', title: 'Finished' });
        break;
      case 'error':
        closeStage(event.ts);
        add(event, { kind: 'error', title: 'The run stopped', detail: event.message });
        break;
      default:
        break; // spend is shown by the meters
    }
  }

  if (over) {
    for (const item of items) if (item.status === 'running') item.status = 'done';
  }
  return items.map(({ key, kind: itemKind, title, detail, status, ts, durationMs }) => ({
    key,
    kind: itemKind,
    title,
    detail,
    status,
    ts,
    durationMs,
  }));
}
