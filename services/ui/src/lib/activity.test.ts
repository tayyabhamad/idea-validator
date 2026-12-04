import { describe, expect, it } from 'vitest';

import type { RunEvent } from '../api';
import { event, validateEvents } from '../mocks/fixtures';
import { agentLabel, buildActivity, callPhrase } from './activity';

function at(item: RunEvent, ts: string): RunEvent {
  return { ...item, ts };
}

describe('the plain-language run activity', () => {
  it('turns the raw stream into stages, steps and grouped calls without tool names', () => {
    const items = buildActivity(validateEvents, 'validate', false);
    expect(items.map((item) => [item.kind, item.title, item.status])).toEqual([
      ['stage', 'Checking your idea', 'done'],
      ['stage', 'Gathering evidence', 'done'],
      ['step', 'Scoring demand and pain', 'done'],
      ['calls', 'Searched the knowledge base · Scored with the fine-tuned model', null],
      ['stage', 'Applying the verdict rules', 'running'],
    ]);
    expect(items[3]?.detail).toBe('1 answered from the cache');
    expect(JSON.stringify(items)).not.toMatch(/kb\.search|scorer-ft-v1/);
  });

  it('measures a stage from its start to the next state', () => {
    const items = buildActivity(
      [
        at(event('state', 'orchestrator', 'SCORE', { state: 'SCORE' }), '2026-12-04T10:00:00Z'),
        at(event('state', 'orchestrator', 'VERDICT', { state: 'VERDICT' }), '2026-12-04T10:00:42Z'),
      ],
      'validate',
      false,
    );
    expect(items[0]).toMatchObject({ title: 'Scoring six dimensions', status: 'done', durationMs: 42_000 });
    expect(items[1]).toMatchObject({ title: 'Applying the verdict rules', status: 'running', durationMs: null });
  });

  it('reads the service calls of the cluster and hides bookkeeping', () => {
    expect(callPhrase(event('tool_call', 'demand_pain', 'svc:kb:POST:/search', { tool: 'svc:kb:POST:/search' }))).toBe(
      'Searched the knowledge base',
    );
    expect(callPhrase(event('tool_call', 'scout', 'svc:tools:POST:/fetch', { tool: 'svc:tools:POST:/fetch' }))).toBe('Fetched web pages');
    expect(callPhrase(event('llm_call', 'risk', 'model-server', { tool: 'model-server' }))).toBe('Scored with the fine-tuned model');
    expect(callPhrase(event('llm_call', 'skeptic', 'openrouter', { tool: 'openrouter', model: 'some/hosted-model' }))).toBe(
      'Asked the language model',
    );
    expect(callPhrase(event('tool_call', 'orchestrator', 'svc:profile:GET:/profile', { tool: 'svc:profile:GET:/profile' }))).toBeNull();
    expect(callPhrase(event('tool_call', 'orchestrator', 'svc:tools:GET:/budget', { tool: 'svc:tools:GET:/budget' }))).toBeNull();

    const items = buildActivity(
      [
        event('tool_call', 'orchestrator', 'svc:profile:GET:/profile', { tool: 'svc:profile:GET:/profile' }),
        event('tool_call', 'demand_pain', 'svc:kb:POST:/search', { tool: 'svc:kb:POST:/search' }),
        event('tool_call', 'risk', 'svc:kb:POST:/search', { tool: 'svc:kb:POST:/search' }),
      ],
      'validate',
      false,
    );
    expect(items.map((item) => item.title)).toEqual(['Searched the knowledge base ×2']);
  });

  it('shows questions, approvals, failed calls and the end of the run', () => {
    const items = buildActivity(
      [
        event('state', 'orchestrator', 'INTAKE', { state: 'INTAKE' }),
        event('question', 'orchestrator', 'Who would use it?'),
        event('approval_request', 'orchestrator', 'Deep search: 12 pages'),
        event('tool_call', 'scout', 'svc:tools:POST:/fetch', { tool: 'svc:tools:POST:/fetch', error: 'timed out' }),
        event('info', 'orchestrator', 'SCORE', { tool: 'SCORE' }),
        event('error', 'orchestrator', 'budget_exceeded: tokens'),
      ],
      'validate',
      true,
    );
    expect(items.map((item) => [item.kind, item.title, item.detail])).toEqual([
      ['stage', 'Checking your idea', 'Input check and clarifying questions'],
      ['question', 'A question for you', 'Who would use it?'],
      ['approval', 'Your approval is needed', 'Deep search: 12 pages'],
      ['note', 'A call failed. The run goes on if it can.', 'timed out'],
      ['error', 'The run stopped', 'budget_exceeded: tokens'],
    ]);
    expect(items.every((item) => item.status !== 'running')).toBe(true);
  });

  it('names agents in words, including the steps of a Discover survivor', () => {
    expect(agentLabel('demand_pain')).toBe('Demand and pain scorer');
    expect(agentLabel('idea.ab12.SCORE.risk')).toBe('Risk scorer');
    expect(agentLabel('VERDICT')).toBe('Verdict engine');
    expect(agentLabel('GAP_ANALYSIS')).toBe('Gap analysis');
  });
});
