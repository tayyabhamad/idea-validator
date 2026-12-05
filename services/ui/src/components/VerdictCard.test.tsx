import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { describe, expect, it, vi } from 'vitest';

import type { EvidenceItem, Verdict } from '../api';
import { borderlineGo, evidence, insufficient, lowConfidence, noGoDuplicate, noGoHours, stableGoV2 } from '../mocks/fixtures';
import { VerdictCard } from './VerdictCard';
import type { VerdictCardProps } from './VerdictCard';

function renderCard(verdict: Verdict, props: Partial<VerdictCardProps> = {}) {
  return render(
    <MemoryRouter>
      <VerdictCard verdict={verdict} evidence={evidence} title="Office hours queue" {...props} />
    </MemoryRouter>,
  );
}

const DIMENSION_NAMES = [
  'Demand and pain',
  'Competition',
  'Differentiation',
  'Feasibility',
  'Risk',
  'Learning and portfolio value',
];

describe('VerdictCard', () => {
  it('shows the verdict and stability as text, not only as colour', () => {
    renderCard(borderlineGo);
    const badges = screen.getByLabelText('Verdict');
    expect(badges).toHaveTextContent('GO');
    expect(badges).toHaveTextContent('BORDERLINE');
    expect(screen.getByRole('heading', { level: 2, name: 'Office hours queue' })).toBeInTheDocument();
    expect(screen.getByText(/Verdict card · Version 1/)).toBeInTheDocument();
  });

  it('lists the four gates with their status', () => {
    renderCard(borderlineGo);
    const gates = within(screen.getByRole('region', { name: 'Gates' })).getAllByRole('listitem');
    expect(gates.map((gate) => gate.textContent)).toEqual([
      expect.stringMatching(/Pass.*Evidence gate/),
      expect.stringMatching(/Pass.*Feasibility gate/),
      expect.stringMatching(/Pass.*Risk gate/),
      expect.stringMatching(/Pass.*Duplicate gate/),
    ]);
  });

  it('shows a failed gate with its detail and the gates after it as not checked', () => {
    renderCard(noGoHours);
    const gates = within(screen.getByRole('region', { name: 'Gates' })).getAllByRole('listitem');
    expect(gates[0]).toHaveTextContent('Pass');
    expect(gates[1]).toHaveTextContent('Fail');
    expect(gates[1]).toHaveTextContent('needs about 420 h, 240 h available, 180 h short');
    expect(gates[2]).toHaveTextContent('Not checked');
    expect(gates[3]).toHaveTextContent('Not checked');
    expect(screen.getByLabelText('Verdict')).toHaveTextContent('NO-GO');
    expect(screen.getByText(/No overall score: a gate failed/)).toBeInTheDocument();
  });

  it('names the product when the duplicate gate fails', () => {
    renderCard(noGoDuplicate);
    expect(within(screen.getByRole('region', { name: 'Gates' })).getAllByRole('listitem')[3]).toHaveTextContent(/Fail.*StudyBuddy/);
  });

  it('renders six labelled score bars with score, confidence, weight, reason and features', () => {
    renderCard(borderlineGo);
    const section = screen.getByRole('region', { name: 'Dimension scores' });
    expect(within(section).getAllByRole('heading', { level: 4 }).map((heading) => heading.textContent)).toEqual(DIMENSION_NAMES);

    const bars = within(section).getAllByRole('img');
    expect(bars.map((bar) => bar.getAttribute('aria-label'))).toEqual([
      'Demand and pain: 3.5 of 5',
      'Competition: 2 of 5',
      'Differentiation: 3 of 5',
      'Feasibility: 4 of 5',
      'Risk: 3.5 of 5',
      'Learning and portfolio value: 4.5 of 5',
    ]);

    const demand = within(section).getAllByRole('listitem')[0] as HTMLElement;
    expect(demand).toHaveTextContent('Confidence80%');
    expect(demand).toHaveTextContent('Weight15 of 100');
    expect(demand).toHaveTextContent('Fourteen complaints across three platforms');
    const features = within(demand).getByLabelText('Demand and pain: computed features');
    expect(features).toHaveTextContent('Complaint count14');
    expect(features).toHaveTextContent('N platforms3');
  });

  it('links each evidence id to its source and shows the quote', () => {
    renderCard(borderlineGo);
    const cited = borderlineGo.scores.flatMap((score) => score.evidence_ids);
    expect(cited).toHaveLength(10);
    for (const id of cited) {
      const item = evidence.find((candidate) => candidate.evidence_id === id) as EvidenceItem;
      const link = screen.getByRole('link', { name: id });
      expect(link).toHaveAttribute('href', item.url);
      expect(link).toHaveAttribute('rel', 'noopener noreferrer');
      expect(screen.getByText(item.quote)).toBeInTheDocument();
    }
  });

  it('never turns a non-http evidence address into a link', () => {
    const unsafe = evidence.map((item) => (item.evidence_id === 'hn-4411#c0' ? { ...item, url: 'javascript:alert(1)' } : item));
    renderCard(borderlineGo, { evidence: unsafe });
    expect(screen.queryByRole('link', { name: 'hn-4411#c0' })).not.toBeInTheDocument();
    expect(screen.getByText('hn-4411#c0')).toBeInTheDocument();
  });

  it('shows the overall score against the GO and NO-GO lines, with confidence', () => {
    renderCard(borderlineGo);
    const overall = screen.getByRole('region', { name: 'Overall score' });
    expect(overall).toHaveTextContent('70.5 of 100');
    expect(overall).toHaveTextContent('At or above the GO line (70).');
    expect(within(overall).getByRole('img')).toHaveAccessibleName('Score 70.5 of 100. The NO-GO line is 50, the GO line is 70.');
    expect(overall).toHaveTextContent('Confidence79%');
    expect(overall).toHaveTextContent('Weakest dimensionCompetition');
  });

  it('shows a long dimension reason in full', () => {
    const reason =
      'Fourteen complaints across three platforms describe the same pain in the last four months. ' +
      'Most come from course staff who lose track of the queue during busy weeks, and several say they gave up on office hours.';
    const verdict = { ...borderlineGo, scores: borderlineGo.scores.map((score) => (score.dimension === 'demand_pain' ? { ...score, reason } : score)) };
    renderCard(verdict);
    expect(screen.getByText(reason)).toBeInTheDocument();
  });

  it('shows the sensitivity result and what flips the verdict', () => {
    renderCard(borderlineGo);
    const section = screen.getByRole('region', { name: 'Sensitivity' });
    expect(section).toHaveTextContent('4 of 14 runs changed the verdict');
    const rows = within(section).getAllByRole('row').slice(1);
    expect(rows).toHaveLength(borderlineGo.sensitivity.flips.length);
    expect(rows[0]).toHaveTextContent(borderlineGo.sensitivity.flips[0]?.change ?? '');
    expect(rows[0]).toHaveTextContent('PIVOT');
  });

  it('says a stable verdict is stable and offers nothing to change', () => {
    renderCard(stableGoV2);
    expect(screen.getByLabelText('Verdict')).toHaveTextContent('STABLE');
    expect(screen.getByRole('region', { name: 'Sensitivity' })).toHaveTextContent('None of the 14 runs changed the verdict');
    expect(screen.getByRole('region', { name: 'What would make this GO?' })).toHaveTextContent('already a stable GO');
    expect(screen.queryByRole('button', { name: /^Apply/ })).not.toBeInTheDocument();
  });

  it('lists the what-would-make-GO options and reports which one is applied', async () => {
    const onApply = vi.fn();
    renderCard(borderlineGo, { onApply });
    const buttons = screen.getAllByRole('button', { name: /^Apply option/ });
    expect(buttons).toHaveLength(3);
    await userEvent.click(buttons[1] as HTMLElement);
    expect(onApply).toHaveBeenCalledExactlyOnceWith(1, borderlineGo.what_would_make_go[1]);
  });

  it('has a Challenge button on each scored dimension', async () => {
    const onChallenge = vi.fn();
    renderCard(borderlineGo, { onChallenge });
    expect(screen.getAllByRole('button', { name: /^Challenge the/ })).toHaveLength(6);
    await userEvent.click(screen.getByRole('button', { name: 'Challenge the Risk score' }));
    expect(onChallenge).toHaveBeenCalledExactlyOnceWith(borderlineGo.scores[4]);
  });

  it('links to the run trace', () => {
    renderCard(borderlineGo);
    expect(screen.getByRole('link', { name: 'Run trace' })).toHaveAttribute('href', '/runs/run-validate-1/trace');
  });
});

describe('VerdictCard for INSUFFICIENT_EVIDENCE', () => {
  it('lists exactly what was missing', () => {
    renderCard(insufficient);
    expect(screen.getByLabelText('Verdict')).toHaveTextContent('INSUFFICIENT EVIDENCE');
    const missing = within(screen.getByRole('region', { name: 'What was missing' })).getAllByRole('listitem');
    expect(missing.map((item) => item.textContent)).toEqual([
      '2 independent source(s) found, 3 needed',
      '1 platform(s) found, 2 needed',
      'no evidence-backed score for: competition, differentiation',
    ]);
  });

  it('shows no score: no overall score, no score bars, no stability', () => {
    const { container } = renderCard(insufficient, { onChallenge: vi.fn() });
    expect(screen.queryByRole('region', { name: 'Overall score' })).not.toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'Sensitivity' })).not.toBeInTheDocument();
    expect(screen.queryByRole('img')).not.toBeInTheDocument();
    expect(container).not.toHaveTextContent(/of 100|of 5\b/);
    expect(screen.getByLabelText('Verdict')).not.toHaveTextContent(/STABLE|BORDERLINE/);
    expect(screen.queryByRole('button', { name: /^Challenge/ })).not.toBeInTheDocument();
    // The two dimensions the scorers abstained on say so.
    expect(screen.getAllByText('The scorer abstained: it had no evidence it could cite.')).toHaveLength(2);
    // The gate that failed is still explained.
    expect(within(screen.getByRole('region', { name: 'Gates' })).getAllByRole('listitem')[0]).toHaveTextContent('Fail');
  });

  it('withholds a score the engine computed when confidence was too low', () => {
    // The payload carries score 70.5 and confidence 0.39, but the verdict is "not decided".
    expect(lowConfidence.score).toBe(70.5);
    const { container } = renderCard(lowConfidence);
    expect(container).not.toHaveTextContent('70.5');
    expect(container).not.toHaveTextContent(/of 100|of 5\b/);
    expect(screen.queryByRole('img')).not.toBeInTheDocument();
    expect(screen.getByRole('region', { name: 'What was missing' })).toHaveTextContent('overall confidence 0.39 is below 0.5');
    // The evidence that was found is still shown, without a number attached.
    expect(screen.getByRole('link', { name: 'hn-4411#c0' })).toBeInTheDocument();
    expect(screen.getAllByText('Score withheld')).toHaveLength(6);
  });
});
