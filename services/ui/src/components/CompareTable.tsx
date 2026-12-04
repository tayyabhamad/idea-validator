import { DIMENSIONS } from '../api';
import type { CompareResult, CompareSide, Dimension } from '../api';
import { dimensionLabel, formatNumber, formatPercent } from '../lib/labels';
import { isScored, isUndecided, scoresByDimension } from '../lib/verdict';
import { StabilityBadge, VerdictBadge } from './Badges';

function DimensionCell({ side, dimension, higher }: { side: CompareSide; dimension: Dimension; higher: boolean }) {
  const score = scoresByDimension(side.verdict)[dimension];
  if (isUndecided(side.verdict) || !isScored(score)) return <td className="muted">No score</td>;
  return (
    <td>
      <div className="compare-score">
        <strong>{formatNumber(score.score)}</strong> of 5
        {higher && <span className="tag-note"> ▲ higher</span>}
      </div>
      <div className="bar" aria-hidden="true">
        <div className="bar-fill" style={{ width: `${(score.score / 5) * 100}%` }} />
      </div>
      <div className="muted">Confidence {formatPercent(score.confidence)}</div>
    </td>
  );
}

function comparable(side: CompareSide, dimension: Dimension): number | null {
  const score = scoresByDimension(side.verdict)[dimension];
  return !isUndecided(side.verdict) && isScored(score) ? score.score : null;
}

function overall(side: CompareSide): string {
  return !isUndecided(side.verdict) && side.verdict.score !== null ? `${formatNumber(side.verdict.score)} of 100` : 'No score';
}

/** Two ideas side by side on the six dimensions. */
export function CompareTable({ result }: { result: CompareResult }) {
  const sides = [result.a, result.b] as const;
  return (
    <table className="table compare">
      <caption>
        {result.a.title} compared with {result.b.title}
      </caption>
      <thead>
        <tr>
          <th scope="col">Dimension</th>
          {sides.map((side) => (
            <th scope="col" key={side.idea_id}>
              {side.title} <span className="muted">(version {side.version})</span>
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        <tr>
          <th scope="row">Verdict</th>
          {sides.map((side) => (
            <td key={side.idea_id}>
              <span className="badges">
                <VerdictBadge verdict={side.verdict.verdict} />
                {side.verdict.sensitivity.runs > 0 && <StabilityBadge stability={side.verdict.stability} />}
              </span>
            </td>
          ))}
        </tr>
        <tr>
          <th scope="row">Overall score</th>
          {sides.map((side) => (
            <td key={side.idea_id}>{overall(side)}</td>
          ))}
        </tr>
        {DIMENSIONS.map((dimension) => {
          const a = comparable(result.a, dimension);
          const b = comparable(result.b, dimension);
          return (
            <tr key={dimension}>
              <th scope="row">{dimensionLabel(dimension)}</th>
              <DimensionCell side={result.a} dimension={dimension} higher={a !== null && b !== null && a > b} />
              <DimensionCell side={result.b} dimension={dimension} higher={a !== null && b !== null && b > a} />
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}
