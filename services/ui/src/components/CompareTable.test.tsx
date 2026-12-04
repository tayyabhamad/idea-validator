import { render, screen, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import type { IdeaSummary } from '../api';
import { compareResult, comparison, ideas, insufficient, stableGoV2 } from '../mocks/fixtures';
import { CompareTable } from './CompareTable';

const DIMENSIONS = ['Demand and pain', 'Competition', 'Differentiation', 'Feasibility', 'Risk', 'Learning and portfolio value'];
const [ideaOne, ideaTwo] = ideas as [IdeaSummary, IdeaSummary];

function row(name: string): HTMLElement {
  return screen.getByRole('row', { name: new RegExp(`^${name}`) });
}

describe('CompareTable', () => {
  it('renders two ideas side by side across the six dimensions', () => {
    render(<CompareTable result={compareResult} />);
    const table = screen.getByRole('table', { name: 'Office hours queue for course staff compared with Campus-wide tutoring marketplace' });

    expect(within(table).getAllByRole('columnheader').map((header) => header.textContent)).toEqual([
      'Dimension',
      'Office hours queue for course staff (version 2)',
      'Campus-wide tutoring marketplace (version 1)',
    ]);
    expect(within(table).getAllByRole('rowheader').map((header) => header.textContent)).toEqual(['Verdict', 'Overall score', ...DIMENSIONS]);

    for (const name of DIMENSIONS) expect(within(row(name)).getAllByRole('cell')).toHaveLength(2);
    const [first, second] = within(row('Competition')).getAllByRole('cell');
    expect(first).toHaveTextContent('3 of 5 Higher');
    expect(first).toHaveTextContent('Confidence 70%');
    expect(second).toHaveTextContent('2 of 5');
    expect(second).not.toHaveTextContent(/higher/i);
    // Equal scores are not marked on either side.
    expect(row('Feasibility')).not.toHaveTextContent(/higher/i);
  });

  it('shows each verdict as text and the overall score only where one exists', () => {
    render(<CompareTable result={compareResult} />);
    const [first, second] = within(row('Verdict')).getAllByRole('cell');
    expect(first).toHaveTextContent(/GO.*STABLE/);
    expect(second).toHaveTextContent('NO-GO');
    // A gate decided the second verdict: no sensitivity check ran, so it has no stability to show.
    expect(second).not.toHaveTextContent('STABLE');
    const [scoreA, scoreB] = within(row('Overall score')).getAllByRole('cell');
    expect(scoreA).toHaveTextContent('73.5 of 100');
    expect(scoreB).toHaveTextContent('No score');
  });

  it('shows no scores for an idea with insufficient evidence', () => {
    // The gateway still sends the scores it has; the table must not present them.
    const result = comparison(ideaOne, stableGoV2, ideaTwo, insufficient);
    expect(result.dimensions.find((item) => item.dimension === 'demand_pain')?.b.score).toBe(3.5);
    render(<CompareTable result={result} />);
    for (const name of DIMENSIONS) {
      const [first, second] = within(row(name)).getAllByRole('cell');
      expect(first).toHaveTextContent('of 5');
      expect(second).toHaveTextContent('No score');
      expect(first).not.toHaveTextContent(/higher/i);
    }
    expect(within(row('Overall score')).getAllByRole('cell')[1]).toHaveTextContent('No score');
  });

  it('shows an idea that has no verdict yet', () => {
    render(<CompareTable result={comparison(ideaOne, stableGoV2, ideaTwo, null)} />);
    expect(screen.getByRole('columnheader', { name: /Lab equipment booking/ })).toHaveTextContent('(no verdict yet)');
    expect(within(row('Verdict')).getAllByRole('cell')[1]).toHaveTextContent('No verdict yet');
    for (const name of DIMENSIONS) expect(within(row(name)).getAllByRole('cell')[1]).toHaveTextContent('No score');
  });
});
