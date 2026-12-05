import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { describe, expect, it } from 'vitest';

import { App } from '../App';
import { setSession } from '../api/client';
import { setTheme } from '../lib/theme';
import type { RunStatus } from '../api';
import {
  borderlineGo,
  compareResult,
  discoverIdeas,
  event,
  evidence,
  ideas,
  insufficient,
  profile,
  runStatus,
  stableGoV2,
  trace,
  versions,
} from '../mocks/fixtures';
import { eventStream, frame, json, mockGateway } from '../test/gateway';
import type { Handler } from '../test/gateway';

function renderApp(path: string, handler: Handler, loggedIn = true) {
  if (loggedIn) setSession({ token: 'tok-1', user_id: 'u-demo', email: 'student@example.test' });
  const calls = mockGateway(handler);
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
  return calls;
}

/** A run that is already finished: its stream replays one event and closes. */
function finishedRun(status: RunStatus): Handler {
  return (call) => {
    if (call.path === `/runs/${status.run_id}`) return json(status);
    if (call.path === `/runs/${status.run_id}/events`) return eventStream([frame(1, event('result', 'orchestrator', 'finished'))]);
    return undefined;
  };
}

describe('login', () => {
  it('sends a visitor without a session to the login page', () => {
    renderApp('/history', () => undefined, false);
    expect(screen.getByRole('heading', { name: 'Log in' })).toBeInTheDocument();
    expect(screen.queryByRole('navigation', { name: 'Main' })).not.toBeInTheDocument();
  });

  it('logs in and returns to the page that was asked for', async () => {
    const calls = renderApp('/history', (call) => (call.path === '/auth/login' ? json({ token: 'tok-2', user_id: 'u-demo' }) : json([])), false);
    await userEvent.type(screen.getByLabelText('Email'), 'student@example.test');
    await userEvent.type(screen.getByLabelText('Password'), 'a long password');
    await userEvent.click(screen.getByRole('button', { name: 'Log in' }));
    expect(await screen.findByRole('heading', { name: 'History' })).toBeInTheDocument();
    expect(calls[0]).toMatchObject({ path: '/auth/login', body: { email: 'student@example.test', password: 'a long password' } });
    await waitFor(() => expect(calls.find((call) => call.path === '/ideas')?.headers.authorization).toBe('Bearer tok-2'));
  });

  it('shows the gateway error for wrong credentials', async () => {
    renderApp('/login', () => json({ detail: 'invalid email or password' }, 401), false);
    await userEvent.type(screen.getByLabelText('Email'), 'student@example.test');
    await userEvent.type(screen.getByLabelText('Password'), 'wrong');
    await userEvent.click(screen.getByRole('button', { name: 'Log in' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('invalid email or password');
  });

  it('checks the passwords before registering, then opens the profile', async () => {
    const calls = renderApp('/register', (call) => (call.path === '/auth/register' ? json({ token: 'tok-3', user_id: 'u-new' }) : json(profile)), false);
    await userEvent.type(screen.getByLabelText('Email'), 'new@example.test');
    await userEvent.type(screen.getByLabelText('Password'), 'long enough');
    await userEvent.type(screen.getByLabelText('Repeat password'), 'different');
    await userEvent.click(screen.getByRole('button', { name: 'Register' }));
    expect(screen.getByRole('alert')).toHaveTextContent('do not match');
    expect(calls).toHaveLength(0);

    await userEvent.clear(screen.getByLabelText('Repeat password'));
    await userEvent.type(screen.getByLabelText('Repeat password'), 'long enough');
    await userEvent.click(screen.getByRole('button', { name: 'Register' }));
    expect(await screen.findByRole('heading', { name: 'Profile' })).toBeInTheDocument();
  });

  it('returns to the login page when the gateway answers 401', async () => {
    renderApp('/history', () => json({ detail: 'token expired' }, 401));
    expect(await screen.findByRole('heading', { name: 'Log in' })).toBeInTheDocument();
    expect(screen.getByText('Your session has ended. Log in again.')).toBeInTheDocument();
  });
});

describe('app shell', () => {
  it('has the main navigation, marks the current page and switches between light and dark', async () => {
    renderApp('/history', () => json([]));
    const nav = screen.getByRole('navigation', { name: 'Main' });
    expect(within(nav).getAllByRole('link').map((link) => link.textContent)).toEqual(['Discover', 'Validate', 'History', 'Compare', 'Profile']);
    expect(within(nav).getByRole('link', { name: 'History' })).toHaveAttribute('aria-current', 'page');
    expect(await screen.findByText('No ideas yet.')).toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: 'Switch to the dark theme' }));
    expect(document.documentElement).toHaveAttribute('data-theme', 'dark');
    await userEvent.click(screen.getByRole('button', { name: 'Switch to the light theme' }));
    expect(document.documentElement).toHaveAttribute('data-theme', 'light');
    setTheme('system');
  });

  it('has a page for unknown addresses', () => {
    renderApp('/nowhere', () => undefined);
    expect(screen.getByText('Page not found.')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Go to Discover' })).toHaveAttribute('href', '/discover');
  });
});

describe('profile page', () => {
  it('shows the current version and the new one after saving', async () => {
    const calls = renderApp('/profile', (call) => {
      if (call.method === 'PUT') return json({ ...(call.body as object), version: 4 });
      return json(profile);
    });
    expect(await screen.findByText(/Current profile version:/)).toHaveTextContent('Current profile version: 3');
    await userEvent.clear(screen.getByLabelText('Weeks until your deadline'));
    await userEvent.type(screen.getByLabelText('Weeks until your deadline'), '10');
    await userEvent.click(screen.getByRole('button', { name: 'Docker' }));
    await userEvent.click(screen.getByRole('button', { name: 'Save profile' }));

    await waitFor(() => expect(screen.getByText(/Current profile version:/)).toHaveTextContent('Current profile version: 4. Saved.'));
    expect(calls.find((call) => call.method === 'PUT')).toMatchObject({
      path: '/profile',
      body: { ...profile, weeks_available: 10, skills: [...profile.skills, 'Docker'] },
    });
    expect(screen.getByLabelText('Weeks until your deadline')).toHaveValue(10);
    expect(screen.getByRole('button', { name: 'Docker' })).toHaveAttribute('aria-pressed', 'true');
  });

  it('starts from the defaults when no profile exists yet', async () => {
    renderApp('/profile', () => json({ detail: 'profile not found' }, 404));
    expect(await screen.findByText(/No profile saved yet/)).toBeInTheDocument();
    expect(screen.getByLabelText('Team size')).toHaveValue(1);
  });

  it('shows an error with a retry when the profile cannot be loaded', async () => {
    let fail = true;
    renderApp('/profile', () => (fail ? json({ detail: 'profile service unavailable' }, 503) : json(profile)));
    expect(await screen.findByRole('alert')).toHaveTextContent('profile service unavailable');
    fail = false;
    await userEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByText(/Current profile version:/)).toBeInTheDocument();
  });
});

describe('validate page', () => {
  it('requires a title and 20 to 2,000 characters of text', async () => {
    const calls = renderApp('/validate', () => json({ run_id: 'run-9', idea_id: 'idea-9' }));
    const text = screen.getByLabelText('The idea');
    await userEvent.click(screen.getByRole('button', { name: 'Validate' }));
    expect(screen.getByLabelText('Title')).toBeInvalid();
    expect(screen.getByLabelText('Title')).toHaveFocus();

    await userEvent.type(screen.getByLabelText('Title'), 'Queue');
    await userEvent.type(text, 'Nineteen characters');
    await userEvent.click(screen.getByRole('button', { name: 'Validate' }));
    expect(text).toBeInvalid();
    expect(text).toHaveAccessibleDescription(/at least 20 characters \(19 so far\)/);

    fireEvent.change(text, { target: { value: 'x'.repeat(2001) } });
    expect(screen.getByText('2,001 of 2,000 characters')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Validate' }));
    expect(text).toHaveAccessibleDescription(/under 2,000 characters/);
    expect(calls).toHaveLength(0);

    fireEvent.change(text, { target: { value: 'x'.repeat(2000) } });
    await userEvent.click(screen.getByRole('button', { name: 'Validate' }));
    await waitFor(() => expect(calls[0]).toMatchObject({ method: 'POST', path: '/validate', body: { title: 'Queue', text: 'x'.repeat(2000) } }));
  });

  it('shows the verdict card when the run is done', async () => {
    const status = runStatus({
      run_id: 'run-9',
      status: 'done',
      state: 'DONE',
      result: { idea_id: 'idea-9', title: 'Office hours queue', verdict: borderlineGo, evidence },
    });
    renderApp('/validate?run=run-9&idea=idea-9', finishedRun(status));
    expect(await screen.findByText(/Verdict card · Version 1/)).toBeInTheDocument();
    expect(screen.getByRole('heading', { level: 2, name: 'Office hours queue' })).toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: /^Apply option/ })).toHaveLength(3);
  });
});

describe('discover page', () => {
  it('starts a run with the wish and lists the ranked ideas', async () => {
    const status = runStatus({ run_id: 'run-d1', kind: 'discover', status: 'done', state: 'DONE', result: { ideas: discoverIdeas } });
    const finished = finishedRun(status);
    const calls = renderApp('/discover', (call, signal) => (call.path === '/discover' ? json({ run_id: 'run-d1' }) : finished(call, signal)));
    await userEvent.type(screen.getByLabelText(/Wish or niche/), 'tools for teaching assistants');
    await userEvent.click(screen.getByRole('button', { name: 'Find ideas' }));

    const results = await screen.findByRole('region', { name: 'Ranked ideas' });
    expect(calls[0]).toEqual(expect.objectContaining({ method: 'POST', path: '/discover', body: { wish: 'tools for teaching assistants', explore: true } }));
    const items = within(results).getAllByRole('listitem');
    expect(items).toHaveLength(3);
    expect(items[0]).toHaveTextContent('Office hours queue for course staff');
    expect(items[0]).toHaveTextContent(/GO.*BORDERLINE.*70\.5 of 100/);
    expect(items[0]).toHaveTextContent('Strong feasibility and learning value.');
    expect(within(items[0] as HTMLElement).getByRole('link', { name: /Open the verdict card/ })).toHaveAttribute('href', '/ideas/idea-1');
    expect(items[1]).toHaveTextContent('NO-GO');
    expect(items[2]).toHaveTextContent('INSUFFICIENT EVIDENCE');
    expect(items[2]).not.toHaveTextContent('of 100');
  });

  it('sets the wish from a field chip, leaves it out for Surprise me and sends the mixing switch', async () => {
    const calls = renderApp('/discover', (call) => (call.path === '/discover' ? json({ run_id: 'run-d3' }) : undefined));
    const fields = screen.getByRole('group', { name: 'Pick a field or type your own' });
    expect(within(fields).getAllByRole('button')).toHaveLength(14);
    expect(within(fields).getByRole('button', { name: 'Surprise me' })).toHaveAttribute('aria-pressed', 'true');

    await userEvent.click(within(fields).getByRole('button', { name: 'Music and audio' }));
    expect(screen.getByLabelText(/Wish or niche/)).toHaveValue('Music and audio');
    expect(within(fields).getByRole('button', { name: 'Music and audio' })).toHaveAttribute('aria-pressed', 'true');
    await userEvent.click(within(fields).getByRole('button', { name: 'Surprise me' }));
    expect(screen.getByLabelText(/Wish or niche/)).toHaveValue('');

    const mix = screen.getByRole('switch', { name: 'Mix in fields outside my interests' });
    expect(mix).toBeChecked();
    expect(mix).toHaveAccessibleDescription('Adds a few unrelated niches so the ideas are more varied.');
    await userEvent.click(mix);
    expect(mix).not.toBeChecked();
    await userEvent.click(screen.getByRole('button', { name: 'Find ideas' }));
    await waitFor(() => expect(calls[0]).toMatchObject({ method: 'POST', path: '/discover' }));
    expect(calls[0]?.body).toEqual({ explore: false });
  });

  it('shows the pitch and reason of an idea without evidence references', async () => {
    const tagged = discoverIdeas.map((idea, index) =>
      index === 0 ? { ...idea, pitch: `${idea.pitch.replace(/\.$/, '')} [card_da0cb853#c2].`, reason: 'Clear pain [card_77#c1] and easy to build.' } : idea,
    );
    renderApp('/discover?run=run-d4', finishedRun(runStatus({ run_id: 'run-d4', kind: 'discover', status: 'done', result: { ideas: tagged } })));
    const results = await screen.findByRole('region', { name: 'Ranked ideas' });
    expect(results).toHaveTextContent('Group office-hour questions by topic so staff answer each topic once.');
    expect(results).toHaveTextContent('Clear pain and easy to build.');
    expect(results).not.toHaveTextContent('card_');
  });

  it('says so when no idea survived', async () => {
    renderApp('/discover?run=run-d2', finishedRun(runStatus({ run_id: 'run-d2', kind: 'discover', status: 'done', result: { ideas: [] } })));
    expect(await screen.findByText('No idea survived.')).toBeInTheDocument();
  });
});

describe('history page', () => {
  it('lists the ideas with their versions and verdicts', async () => {
    renderApp('/history', (call) => {
      if (call.path === '/ideas') return json(ideas);
      const match = /^\/ideas\/([^/]+)\/versions$/.exec(call.path);
      return match ? json(versions[match[1] ?? ''] ?? []) : undefined;
    });
    const first = await screen.findByRole('region', { name: 'Office hours queue for course staff' });
    const rows = within(first).getAllByRole('row').slice(1);
    expect(rows).toHaveLength(2);
    expect(rows[0]).toHaveTextContent(/Version 1.*GO.*BORDERLINE.*70\.5 of 100.*79%/);
    expect(rows[1]).toHaveTextContent(/Version 2.*GO.*STABLE.*73\.5 of 100/);
    expect(rows[1]).toHaveTextContent('What-if applied: competition 2 to 3');
    expect(within(rows[1] as HTMLElement).getByRole('link')).toHaveAttribute('href', '/ideas/idea-1?version=2');

    const second = screen.getByRole('region', { name: 'Lab equipment booking with usage forecasts' });
    expect(second).toHaveTextContent('Generated by Discover');
    expect(within(second).getAllByRole('row')[1]).toHaveTextContent(/INSUFFICIENT EVIDENCE.*—/);
  });

  it('has an empty state', async () => {
    renderApp('/history', () => json([]));
    expect(await screen.findByText('No ideas yet.')).toBeInTheDocument();
  });
});

describe('idea page', () => {
  it('shows the latest version of an idea, with the evidence from the run that produced its verdict', async () => {
    const calls = renderApp('/ideas/idea-1', (call) => {
      if (call.path === '/ideas/idea-1/versions') return json(versions['idea-1']);
      // The verdict of version 2 came from a what-if run: its result carries the evidence.
      if (call.path === '/runs/run-whatif-1') {
        return json(runStatus({ run_id: 'run-whatif-1', kind: 'whatif', status: 'done', result: { idea_id: 'idea-1', version: 2, verdict: stableGoV2, evidence } }));
      }
      return undefined;
    });
    expect(await screen.findByText(/Verdict card · Version 2/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Version 2' })).toHaveAttribute('aria-current', 'page');
    expect(screen.getByRole('link', { name: 'Version 2' }).closest('li')).toHaveTextContent('What-if applied: competition 2 to 3');
    expect(screen.getByRole('link', { name: 'hn-4411#c0' })).toBeInTheDocument();
    expect(calls.map((call) => call.path)).toContain('/runs/run-whatif-1');
  });

  it('shows the text of a generated idea as labelled parts, without evidence references', async () => {
    const text =
      'Reviews pull requests for small teams [card_da0cb853#c2]. Target user: small dev teams. ' +
      'Core features: review bot; style checks. Complaints it answers: reviews take days [card_da0cb853#c2]. ' +
      'Estimated build effort: about 120 hours.';
    renderApp('/ideas/idea-2', (call) => (call.path === '/ideas/idea-2/versions' ? json([{ ...versions['idea-2']?.[0], text }]) : json({ detail: 'run not found' }, 404)));
    const brief = await screen.findByRole('region', { name: 'The idea' });
    expect(brief).not.toHaveTextContent('card_');
    expect(within(brief).getByText('Reviews pull requests for small teams.')).toBeInTheDocument();
    const terms = within(brief).getAllByRole('term').map((term) => term.textContent);
    // The Ideator's hour guess is not shown: the feasibility gate on the card shows the estimate used.
    expect(terms).toEqual(['Target user', 'Core features', 'Complaints it answers']);
    expect(brief).not.toHaveTextContent('120 hours');
    expect(within(brief).getAllByRole('definition')[0]).toHaveTextContent('small dev teams');
    expect(within(within(brief).getAllByRole('definition')[1] as HTMLElement).getAllByRole('listitem')).toHaveLength(2);
  });

  it('shows text the user typed as it is', async () => {
    renderApp('/ideas/idea-1', (call) => (call.path === '/ideas/idea-1/versions' ? json(versions['idea-1']) : json({ detail: 'run not found' }, 404)));
    const brief = await screen.findByRole('region', { name: 'The idea' });
    expect(brief).toHaveTextContent(versions['idea-1']?.[0]?.text ?? '');
    expect(within(brief).queryByRole('term')).not.toBeInTheDocument();
  });

  it('reads the evidence of an earlier version from its own run', async () => {
    const calls = renderApp('/ideas/idea-1?version=1', (call) => {
      if (call.path === '/ideas/idea-1/versions') return json(versions['idea-1']);
      if (call.path === '/runs/run-validate-1') return json(runStatus({ status: 'done', result: { verdict: borderlineGo, evidence } }));
      return undefined;
    });
    expect(await screen.findByText(/Verdict card · Version 1/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'gh-1200#c1' })).toHaveAttribute('href', 'https://example.org/github/gh-1200');
    expect(calls.map((call) => call.path)).toContain('/runs/run-validate-1');
  });

  it('finds the evidence of an idea that Discover validated in that run’s own entry', async () => {
    const generated = { ...insufficient, run_id: 'run-d1' };
    renderApp('/ideas/idea-2', (call) => {
      if (call.path === '/ideas/idea-2/versions') return json([{ ...versions['idea-2']?.[0], verdict: generated }]);
      if (call.path === '/runs/run-d1') {
        const ranked = [
          { ...discoverIdeas[0], card: borderlineGo, evidence: [] },
          { ...discoverIdeas[2], card: generated, evidence },
        ];
        return json(runStatus({ run_id: 'run-d1', kind: 'discover', status: 'done', result: { ideas: ranked, dropped: [], failed: [] } }));
      }
      return undefined;
    });
    expect(await screen.findByText(/Verdict card · Version 1/)).toBeInTheDocument();
    expect(await screen.findByRole('link', { name: 'hn-4411#c0' })).toBeInTheDocument();
  });

  it('still shows the card when the run of its verdict cannot be read', async () => {
    renderApp('/ideas/idea-1', (call) => (call.path === '/ideas/idea-1/versions' ? json(versions['idea-1']) : json({ detail: 'run not found' }, 404)));
    expect(await screen.findByText(/Verdict card · Version 2/)).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'hn-4411#c0' })).not.toBeInTheDocument();
  });
});

describe('compare page', () => {
  it('compares the two chosen ideas', async () => {
    const calls = renderApp('/compare', (call) => {
      if (call.path === '/ideas') return json(ideas);
      if (call.path === '/compare?a=idea-1&b=idea-3') return json(compareResult);
      return undefined;
    });
    await userEvent.selectOptions(await screen.findByLabelText('First idea'), 'idea-1');
    expect(await screen.findByText('Choose both ideas to see the comparison.')).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText('Second idea'), 'idea-3');
    expect(await screen.findByRole('table')).toBeInTheDocument();
    expect(screen.getAllByRole('rowheader')).toHaveLength(8);
    expect(calls.filter((call) => call.path.startsWith('/compare')).map((call) => call.path)).toEqual(['/compare?a=idea-1&b=idea-3']);
  });

  it('needs two ideas', async () => {
    renderApp('/compare', () => json(ideas.slice(0, 1)));
    expect(await screen.findByText('You need two ideas to compare.')).toBeInTheDocument();
  });
});

describe('trace page', () => {
  it('shows the trace records of a run as a table', async () => {
    renderApp('/runs/run-validate-1/trace', (call) => (call.path === '/runs/run-validate-1/trace' ? json(trace) : undefined));
    const table = await screen.findByRole('table');
    expect(within(table).getAllByRole('columnheader').map((header) => header.textContent)).toEqual([
      'Step',
      'Agent',
      'Kind',
      'Tool or model',
      'Tokens (in / out)',
      'Cost',
      'Latency',
      'Cache hit',
      'Error',
    ]);
    const rows = within(table).getAllByRole('row');
    expect(rows).toHaveLength(trace.length + 2);
    expect(rows[2]).toHaveTextContent('2demand_paintool_callkb.search——84 msYes—');
    expect(rows[3]).toHaveTextContent('3demand_painllm_callscorer-ft-v11,200 / 180$0.0021950 msNo—');
    expect(rows[4]).toHaveTextContent('TimeoutError: fetch timed out after 30 s');
    expect(rows[5]).toHaveTextContent('Total, 4 steps1,380$0.002131,046 ms11');
    // The run's wall-clock time (first to last record), not the sum of the step latencies (31 s).
    const totals = screen.getByLabelText('Run totals');
    expect(within(totals).getByText('Run time').nextSibling).toHaveTextContent('33 s');
  });

  it('filters the steps and opens one in a detail drawer', async () => {
    renderApp('/runs/run-validate-1/trace', (call) => (call.path === '/runs/run-validate-1/trace' ? json(trace) : undefined));
    const table = await screen.findByRole('table');
    await userEvent.click(screen.getByLabelText('Errors only'));
    expect(within(table).getAllByRole('row')).toHaveLength(3);
    expect(within(table).getAllByRole('row')[1]).toHaveTextContent('TimeoutError: fetch timed out after 30 s');
    await userEvent.click(screen.getByLabelText('Errors only'));

    await userEvent.selectOptions(screen.getByLabelText('Kind'), 'llm_call');
    expect(within(table).getAllByRole('row')).toHaveLength(3);
    await userEvent.selectOptions(screen.getByLabelText('Kind'), '');

    await userEvent.click(screen.getByRole('button', { name: 'Step 3: open the details' }));
    const drawer = screen.getByRole('dialog', { name: 'Step 3: demand_pain' });
    expect(drawer).toHaveTextContent('Tool or modelscorer-ft-v1');
    expect(within(drawer).getByRole('heading', { name: 'Input' })).toBeInTheDocument();
    await userEvent.click(within(drawer).getByRole('button', { name: 'Close' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it('has an empty state', async () => {
    renderApp('/runs/run-x/trace', () => json([]));
    expect(await screen.findByText('No trace records for this run.')).toBeInTheDocument();
  });
});
