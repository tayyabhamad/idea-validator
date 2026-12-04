import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { setSession } from '../api/client';
import type { RunStatus } from '../api';
import { approval, borderlineGo, budget, event, evidence, questions, runStatus, validateEvents } from '../mocks/fixtures';
import { eventStream, frame, json, mockGateway, split } from '../test/gateway';
import { RunSession } from './RunSession';

const RUN = 'run-validate-1';
const DONE = runStatus({
  status: 'done',
  state: 'DONE',
  spend: budget(RUN, 12400, 3, 0.015),
  result: { idea_id: 'idea-1', title: 'Office hours queue', verdict: borderlineGo, evidence },
});

/** The raw events, as the technical details list them. */
function activity(): string[] {
  return within(screen.getByRole('list', { name: 'Event log' }))
    .getAllByRole('listitem')
    .map((item) => item.textContent.replace(/^\d{1,2}:\d{2}:\d{2}(\s?[AP]M)?/, ''));
}

beforeEach(() => {
  setSession({ token: 'tok-1', user_id: 'u-demo', email: '' });
});

describe('live run panel', () => {
  it('renders the events of a mocked stream in order, with state, agent, calls and spend', async () => {
    let status: RunStatus = runStatus({ status: 'running', state: 'INTAKE' });
    const text = validateEvents.map((item, index) => frame(`${index + 1}-0`, item)).join('');
    const calls = mockGateway((call) => {
      if (call.path === `/runs/${RUN}`) return json(status);
      // The stream stays open after its last frame, as it does while a run is still going.
      if (call.path === `/runs/${RUN}/events`) return eventStream(split(text, 9), { close: false });
      return undefined;
    });
    const onDone = vi.fn();
    render(<RunSession runId={RUN} kind="validate" onDone={onDone} />);

    await waitFor(() => expect(activity()).toHaveLength(7));
    expect(activity()).toEqual([
      'StateorchestratorINTAKE',
      'StateorchestratorEVIDENCE',
      'Agent starteddemand_painstarted',
      'Tool calldemand_painkb.search · 84 ms · cache hit',
      'Model calldemand_painscorer-ft-v1 · 1200 in, 180 out tokens · $0.0021 · 950 ms',
      'Agent finisheddemand_painfinished',
      'StateorchestratorVERDICT',
    ]);

    // The same run in plain words: stages, steps and grouped calls, without tool names or model ids.
    const feed = within(screen.getByRole('list', { name: 'Run activity' })).getAllByRole('listitem');
    expect(feed).toHaveLength(5);
    expect(feed[0]).toHaveTextContent('Checking your idea');
    expect(feed[2]).toHaveTextContent('Scoring demand and pain');
    expect(feed[3]).toHaveTextContent('Searched the knowledge base · Scored with the fine-tuned model1 answered from the cache');
    expect(feed[4]).toHaveTextContent('Applying the verdict rules (in progress)');
    expect(feed.map((item) => item.textContent).join(' ')).not.toMatch(/kb\.search|scorer-ft-v1/);

    expect(screen.getByRole('heading', { name: 'Validating your idea' })).toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveTextContent('RunningApplying the verdict rules');
    expect(screen.getByText('Verdict', { selector: 'li' })).toHaveAttribute('aria-current', 'step');
    const facts = screen.getByText('Running agent').closest('dl') as HTMLElement;
    expect(facts).toHaveTextContent('Running agentNone');
    expect(facts).toHaveTextContent('Tokens1,380');
    expect(facts).toHaveTextContent('Pages2');
    expect(facts).toHaveTextContent('Cost$0.0021');
    expect(facts).toHaveTextContent('Calls1 tool, 1 model');
    expect(screen.getByText('Live')).toBeInTheDocument();

    const streamCall = calls.find((call) => call.path.endsWith('/events'));
    expect(streamCall?.headers).toMatchObject({ authorization: 'Bearer tok-1', accept: 'text/event-stream' });
    expect(streamCall?.headers).not.toHaveProperty('last-event-id');
    expect(onDone).not.toHaveBeenCalled();
    status = DONE;
  });

  it('shows the agents that are running at the moment', async () => {
    const text =
      frame(1, event('agent_start', 'demand_pain', 'started')) +
      frame(2, event('agent_start', 'risk', 'started')) +
      frame(3, event('agent_end', 'demand_pain', 'finished'));
    mockGateway((call) => (call.path.endsWith('/events') ? eventStream([text], { close: false }) : json(runStatus())));
    render(<RunSession runId={RUN} kind="validate" onDone={vi.fn()} />);
    await waitFor(() => expect(screen.getByText('Running agent').closest('div')).toHaveTextContent('Running agentrisk'));
  });

  it('reconnects with Last-Event-ID, does not repeat replayed events, and reports the result once', async () => {
    let status: RunStatus = runStatus({ status: 'running', state: 'SCORE' });
    const first = `retry: 250\n\n${frame(1, event('state', 'orchestrator', 'SCORE', { state: 'SCORE' }))}${frame(2, event('info', 'critic', 'first half'))}`;
    // A server that replays from the id it was given, inclusive.
    const second = frame(2, event('info', 'critic', 'first half')) + frame(3, event('info', 'critic', 'second half')) + frame(4, event('result', 'orchestrator', 'finished'));
    let streams = 0;
    const calls = mockGateway((call) => {
      if (call.path === `/runs/${RUN}`) return json(status);
      if (call.path !== `/runs/${RUN}/events`) return undefined;
      streams += 1;
      if (streams === 1) return eventStream([first]); // the connection drops while the run is still going
      return eventStream([second], {
        onEnd: () => {
          status = DONE;
        },
      });
    });
    const onDone = vi.fn();
    render(<RunSession runId={RUN} kind="validate" onDone={onDone} />);

    await waitFor(() => expect(onDone).toHaveBeenCalled());
    expect(onDone).toHaveBeenCalledExactlyOnceWith(DONE);
    expect(activity()).toEqual([
      'StateorchestratorSCORE',
      'Infocriticfirst half',
      'Infocriticsecond half',
      'Resultorchestratorfinished',
    ]);
    const streamCalls = calls.filter((call) => call.path.endsWith('/events'));
    expect(streamCalls).toHaveLength(2);
    expect(streamCalls[1]?.headers['last-event-id']).toBe('2');
    expect(screen.getByRole('status')).toHaveTextContent('Done');
    // The stored spend is final once the run is over.
    expect(screen.getByText('Running agent').closest('dl')).toHaveTextContent('Tokens12,400 of 80,000');
  });

  it('asks for approval with the cost, and sends the decision to the gateway', async () => {
    let status: RunStatus = runStatus({ status: 'waiting_approval', state: 'EVIDENCE', approval });
    const calls = mockGateway((call, signal) => {
      if (call.path === `/runs/${RUN}/approve`) {
        status = runStatus({ status: 'running', state: 'EVIDENCE' });
        return json(status);
      }
      if (call.path === `/runs/${RUN}`) return json(status);
      if (call.path === `/runs/${RUN}/events`) return eventStream([], { close: false, signal });
      return undefined;
    });
    render(<RunSession runId={RUN} kind="validate" onDone={vi.fn()} />);

    const dialog = await screen.findByRole('alertdialog', { name: 'Approve this step?' });
    expect(dialog).toHaveTextContent('Estimated cost$0.02');
    expect(dialog).toHaveTextContent('Pages to fetch12');
    expect(screen.getByRole('status')).toHaveTextContent('Waiting for your approval');

    await userEvent.click(within(dialog).getByRole('button', { name: 'Approve' }));
    await waitFor(() => expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument());
    expect(calls.find((call) => call.path.endsWith('/approve'))).toMatchObject({ method: 'POST', body: { approve: true } });
    expect(screen.getByRole('status')).toHaveTextContent('Running');
  });

  it('sends approve false when the user declines', async () => {
    const calls = mockGateway((call, signal) => {
      if (call.path.endsWith('/approve')) return json(runStatus({ status: 'running' }));
      if (call.path.endsWith('/events')) return eventStream([], { close: false, signal });
      return json(runStatus({ status: 'waiting_approval', approval }));
    });
    render(<RunSession runId={RUN} kind="validate" onDone={vi.fn()} />);
    await userEvent.click(await screen.findByRole('button', { name: 'Decline' }));
    await waitFor(() => expect(calls.find((call) => call.path.endsWith('/approve'))?.body).toEqual({ approve: false }));
  });

  it('shows clarifying questions with why each is asked, and sends the answers', async () => {
    const calls = mockGateway((call, signal) => {
      if (call.path.endsWith('/answer')) return json(runStatus({ status: 'running', state: 'EVIDENCE' }));
      if (call.path.endsWith('/events')) return eventStream([], { close: false, signal });
      return json(runStatus({ status: 'waiting_answer', questions }));
    });
    render(<RunSession runId={RUN} kind="validate" onDone={vi.fn()} />);

    const first = await screen.findByLabelText(questions[0]?.text ?? '');
    expect(first).toHaveAccessibleDescription(`Why this is asked: ${questions[0]?.why}`);
    const second = screen.getByLabelText(questions[1]?.text ?? '');
    expect(second).toHaveAccessibleDescription(`Why this is asked: ${questions[1]?.why}`);

    // An empty answer is refused and the field is marked.
    await userEvent.type(first, 'Teaching assistants');
    await userEvent.click(screen.getByRole('button', { name: 'Send answers' }));
    expect(second).toBeInvalid();
    expect(second).toHaveFocus();
    expect(calls.some((call) => call.path.endsWith('/answer'))).toBe(false);

    await userEvent.type(second, 'No, email login is enough');
    await userEvent.click(screen.getByRole('button', { name: 'Send answers' }));
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Send answers' })).not.toBeInTheDocument());
    expect(calls.find((call) => call.path.endsWith('/answer'))).toMatchObject({
      method: 'POST',
      body: { answers: { q1: 'Teaching assistants', q2: 'No, email login is enough' } },
    });
  });

  it('shows a failed run with its error and offers to close it', async () => {
    mockGateway((call) =>
      call.path.endsWith('/events') ? eventStream([]) : json(runStatus({ status: 'failed', state: 'SCORE', error: 'budget_exceeded: tokens' })),
    );
    const onDismiss = vi.fn();
    render(<RunSession runId={RUN} kind="validate" onDone={vi.fn()} onDismiss={onDismiss} />);
    expect(await screen.findByText('The run failed: budget_exceeded: tokens')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Close this run' }));
    expect(onDismiss).toHaveBeenCalledOnce();
  });

  it('stops with a clear message when the run does not exist', async () => {
    mockGateway(() => json({ detail: 'run not found' }, 404));
    render(<RunSession runId="missing" kind="validate" onDone={vi.fn()} />);
    expect(await screen.findByRole('alert')).toHaveTextContent('run not found');
    expect(screen.getByText(/Stream lost/)).toBeInTheDocument();
  });
});
