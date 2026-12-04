import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

import { approval } from '../mocks/fixtures';
import { ApprovalPrompt } from './ApprovalPrompt';

describe('ApprovalPrompt', () => {
  it('states the action, the estimated cost and the pages in a labelled dialog', () => {
    render(<ApprovalPrompt prompt={approval} onDecide={vi.fn()} />);
    const dialog = screen.getByRole('alertdialog', { name: 'Approve this step?' });
    expect(dialog).toHaveAttribute('aria-modal', 'true');
    expect(approval.message).toContain('A deep search can look for more.');
    expect(dialog).toHaveAccessibleDescription(/A deep search can look for more\./);
    expect(dialog).toHaveTextContent('ActionDeep search');
    expect(dialog).toHaveTextContent('Estimated cost$0.02');
    expect(dialog).toHaveTextContent('Pages to fetch12');
  });

  it('calls back with true for Approve and false for Decline', async () => {
    const onDecide = vi.fn();
    render(<ApprovalPrompt prompt={approval} onDecide={onDecide} />);
    await userEvent.click(screen.getByRole('button', { name: 'Approve' }));
    expect(onDecide).toHaveBeenLastCalledWith(true);
    await userEvent.click(screen.getByRole('button', { name: 'Decline' }));
    expect(onDecide).toHaveBeenLastCalledWith(false);
    expect(onDecide).toHaveBeenCalledTimes(2);
  });

  it('can be operated by keyboard: focus starts on Decline, Tab stays inside, focus returns on close', async () => {
    const onDecide = vi.fn();
    const { rerender } = render(
      <>
        <button type="button">Start</button>
      </>,
    );
    const opener = screen.getByRole('button', { name: 'Start' });
    opener.focus();

    rerender(
      <>
        <button type="button">Start</button>
        <ApprovalPrompt prompt={approval} onDecide={onDecide} />
      </>,
    );
    const decline = screen.getByRole('button', { name: 'Decline' });
    const approve = screen.getByRole('button', { name: 'Approve' });
    expect(decline).toHaveFocus();

    await userEvent.tab();
    expect(approve).toHaveFocus();
    await userEvent.tab();
    expect(decline).toHaveFocus();
    await userEvent.tab({ shift: true });
    expect(approve).toHaveFocus();

    await userEvent.keyboard('{Enter}');
    expect(onDecide).toHaveBeenCalledExactlyOnceWith(true);

    // Escape does not dismiss a prompt that needs an answer.
    await userEvent.keyboard('{Escape}');
    expect(screen.getByRole('alertdialog')).toBeInTheDocument();

    rerender(
      <>
        <button type="button">Start</button>
      </>,
    );
    expect(opener).toHaveFocus();
  });

  it('disables both buttons while the decision is being sent and shows an error', () => {
    render(<ApprovalPrompt prompt={approval} busy error="The run is not waiting for approval." onDecide={vi.fn()} />);
    expect(screen.getByRole('button', { name: 'Approve' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Decline' })).toBeDisabled();
    expect(screen.getByRole('alert')).toHaveTextContent('The run is not waiting for approval.');
  });
});
