import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import * as api from '../api';
import { borderlineGo, challengeResult, evidence, runStatus, stableGoV2 } from '../mocks/fixtures';
import { VerdictWorkspace } from './VerdictWorkspace';

vi.mock('../api', async (importOriginal) => ({
  ...(await importOriginal<typeof api>()),
  whatIf: vi.fn(),
  challenge: vi.fn(),
  getRun: vi.fn(),
  streamRunEvents: vi.fn(),
}));

function renderWorkspace(onChanged = vi.fn()) {
  render(
    <MemoryRouter>
      <VerdictWorkspace ideaId="idea-1" title="Office hours queue" verdict={borderlineGo} evidence={evidence} onChanged={onChanged} />
    </MemoryRouter>,
  );
  return onChanged;
}

beforeEach(() => {
  // The follow-up run's stream ends at once and its status is already done.
  vi.mocked(api.streamRunEvents).mockResolvedValue(undefined);
});

describe('VerdictWorkspace', () => {
  it('Apply calls the what-if API with the chosen option, then shows version 2', async () => {
    vi.mocked(api.whatIf).mockResolvedValue({ run_id: 'run-whatif-1' });
    vi.mocked(api.getRun).mockResolvedValue(
      runStatus({
        run_id: 'run-whatif-1',
        kind: 'whatif',
        status: 'done',
        state: 'DONE',
        result: { idea_id: 'idea-1', title: 'Office hours queue', verdict: stableGoV2, evidence },
      }),
    );
    const onChanged = renderWorkspace();
    expect(screen.getByText(/Verdict card · Version 1/)).toBeInTheDocument();

    // Option 3 in the list is "Raise competition from 2 to 3".
    const option = borderlineGo.what_would_make_go[2];
    await userEvent.click(screen.getByRole('button', { name: `Apply option 3: ${option?.change}` }));

    expect(api.whatIf).toHaveBeenCalledExactlyOnceWith('idea-1', { option_index: 2 });
    expect(await screen.findByText(/Verdict card · Version 2/)).toBeInTheDocument();
    expect(api.getRun).toHaveBeenCalledWith('run-whatif-1', expect.anything());

    const summary = screen.getByRole('status');
    expect(summary).toHaveTextContent(`Version 2 is shown. Applied: ${option?.change}`);
    expect(summary).toHaveTextContent('Verdict: GO, borderline at 70.5 → GO, stable at 73.5.');
    expect(summary).toHaveTextContent('Competition: 2 → 3.');
    // Focus moves in an effect, just after the new card is on screen.
    await waitFor(() => expect(summary).toHaveFocus());
    expect(screen.getByLabelText('Verdict')).toHaveTextContent('STABLE');
    expect(onChanged).toHaveBeenCalledExactlyOnceWith(stableGoV2);
  });

  it('disables the actions while the what-if run is in progress', async () => {
    vi.mocked(api.whatIf).mockResolvedValue({ run_id: 'run-whatif-1' });
    vi.mocked(api.getRun).mockResolvedValue(runStatus({ run_id: 'run-whatif-1', kind: 'whatif', status: 'running', state: 'SCORE' }));
    vi.mocked(api.streamRunEvents).mockReturnValue(new Promise(() => undefined)); // stays open
    renderWorkspace();
    await userEvent.click(screen.getAllByRole('button', { name: /^Apply option/ })[0] as HTMLElement);

    expect(await screen.findByRole('heading', { name: 'Applying a what-if' })).toBeInTheDocument();
    for (const button of screen.getAllByRole('button', { name: /^(Apply option|Challenge the)/ })) expect(button).toBeDisabled();
  });

  it('Challenge calls the API with the dimension and its claim, then shows what was defended or removed', async () => {
    vi.mocked(api.challenge).mockResolvedValue({ run_id: 'run-challenge-1' });
    vi.mocked(api.getRun).mockResolvedValue(
      runStatus({ run_id: 'run-challenge-1', kind: 'challenge', status: 'done', state: 'DONE', result: { ...challengeResult } }),
    );
    renderWorkspace();
    await userEvent.click(screen.getByRole('button', { name: 'Challenge the Demand and pain score' }));

    expect(api.challenge).toHaveBeenCalledExactlyOnceWith('idea-1', {
      dimension: 'demand_pain',
      claim: borderlineGo.scores[0]?.reason,
    });
    const outcome = await screen.findByRole('region', { name: 'Challenge result: Demand and pain' });
    expect(outcome).toHaveTextContent('1 defended, 1 removed');
    expect(outcome).toHaveTextContent(/Defended.*Fourteen complaints across three platforms describe the same pain\./);
    expect(outcome).toHaveTextContent(/Removed.*The complaints come from course staff, the target user\./);
    expect(screen.getByLabelText('Verdict')).toHaveTextContent('PIVOT');
    expect(screen.getByRole('status')).toHaveTextContent('Demand and pain: 3.5 → 3.');
  });

  it('shows the error and keeps the card when the what-if cannot start', async () => {
    vi.mocked(api.whatIf).mockRejectedValue(new api.ApiError(409, 'budget_exceeded'));
    renderWorkspace();
    await userEvent.click(screen.getAllByRole('button', { name: /^Apply option/ })[0] as HTMLElement);
    expect(await screen.findByRole('alert')).toHaveTextContent('budget_exceeded');
    expect(screen.getByText(/Verdict card · Version 1/)).toBeInTheDocument();
    await waitFor(() => expect(screen.getAllByRole('button', { name: /^Apply option/ })[0]).toBeEnabled());
  });
});
