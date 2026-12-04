import { ArrowUp } from 'lucide-react';

import { DIMENSIONS } from '../api';
import type { CompareCell, CompareResult, CompareSide } from '../api';
import { dimensionLabel, formatNumber, formatPercent } from '../lib/labels';
import { StabilityBadge, VerdictBadge } from './Badges';

const NO_CELL: CompareCell = { score: null, confidence: null };

/** INSUFFICIENT_EVIDENCE means the engine declined to decide, and no verdict means nothing was scored. */
function decided(side: CompareSide): boolean {
  return side.verdict !== null && side.verdict !== 'INSUFFICIENT_EVIDENCE';
}

/** The score to present for one side on one dimension, or null when none may be shown. */
function presentable(side: CompareSide, cell: CompareCell): number | null {
  return decided(side) ? cell.score : null;
}

function DimensionCell({ side, cell, higher }: { side: CompareSide; cell: CompareCell; higher: boolean }) {
  const score = presentable(side, cell);
  if (score === null) return <td className="muted no-score">No score</td>;
  return (
    <td className={higher ? 'best' : undefined}>
      <div className="compare-score">
        <span>
          <strong>{formatNumber(score)}</strong> of 5
        </span>
        {higher && (
          <span className="chip tone-good">
            <ArrowUp size={12} strokeWidth={2.6} aria-hidden="true" /> Higher
          </span>
        )}
      </div>
      <div className="bar" aria-hidden="true">
        <div className="bar-fill" style={{ width: `${(score / 5) * 100}%` }} />
      </div>
      {cell.confidence !== null && <div className="hint">Confidence {formatPercent(cell.confidence)}</div>}
    </td>
  );
}

function overall(side: CompareSide): string {
  return decided(side) && side.score !== null ? `${formatNumber(side.score)} of 100` : 'No score';
}

/** Two ideas side by side on the six dimensions, as `GET /compare` returns them. */
export function CompareTable({ result }: { result: CompareResult }) {
  const sides = [result.a, result.b] as const;
  const rows = new Map(result.dimensions.map((row) => [row.dimension, row]));
  return (
    <div className="table-scroll">
      <table className="table compare">
        <caption>
          {result.a.title} compared with {result.b.title}
        </caption>
        <thead>
          <tr>
            <th scope="col">Dimension</th>
            {sides.map((side) => (
              <th scope="col" key={side.idea_id} className="compare-side">
                <span className="compare-title">{side.title}</span>{' '}
                <span className="hint">({side.version === null ? 'no verdict yet' : `version ${side.version}`})</span>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          <tr>
            <th scope="row">Verdict</th>
            {sides.map((side) => (
              <td key={side.idea_id}>
                {side.verdict === null ? (
                  <span className="muted">No verdict yet</span>
                ) : (
                  <span className="badges">
                    <VerdictBadge verdict={side.verdict} />
                    {/* Stability comes from the sensitivity check, which only runs on a scored verdict. */}
                    {decided(side) && side.score !== null && side.stability && <StabilityBadge stability={side.stability} />}
                  </span>
                )}
              </td>
            ))}
          </tr>
          <tr className="compare-overall">
            <th scope="row">Overall score</th>
            {sides.map((side, index) => {
              const other = sides[1 - index];
              const mine = decided(side) ? side.score : null;
              const theirs = other && decided(other) ? other.score : null;
              const higher = mine !== null && theirs !== null && mine > theirs;
              return (
                <td key={side.idea_id} className={higher ? 'best' : undefined}>
                  <strong>{overall(side)}</strong>
                </td>
              );
            })}
          </tr>
          {DIMENSIONS.map((dimension) => {
            const row = rows.get(dimension);
            const cellA = row?.a ?? NO_CELL;
            const cellB = row?.b ?? NO_CELL;
            const a = presentable(result.a, cellA);
            const b = presentable(result.b, cellB);
            return (
              <tr key={dimension}>
                <th scope="row">{dimensionLabel(dimension)}</th>
                <DimensionCell side={result.a} cell={cellA} higher={a !== null && b !== null && a > b} />
                <DimensionCell side={result.b} cell={cellB} higher={a !== null && b !== null && b > a} />
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
