import { useId } from 'react';
import { Link } from 'react-router';

import { DIMENSIONS, FLOOR_DIMENSIONS, GATES } from '../api';
import type { DimensionScore, EvidenceItem, GoOption, Verdict } from '../api';
import {
  dimensionLabel,
  formatFeature,
  formatNumber,
  formatPercent,
  GATE_LABELS,
  gateLook,
  humanize,
  verdictLook,
} from '../lib/labels';
import { isScored, isUndecided, safeHttpUrl, scoresByDimension } from '../lib/verdict';
import { StabilityBadge, StatusBadge, VerdictBadge } from './Badges';

export interface VerdictCardProps {
  verdict: Verdict;
  /** The evidence items the scores cite. Ids without an item are shown unlinked. */
  evidence?: EvidenceItem[];
  title?: string;
  /** Apply a "what would make this GO" option. `index` is its position in the list. */
  onApply?: (index: number, option: GoOption) => void;
  onChallenge?: (score: DimensionScore) => void;
  /** Disables Apply and Challenge while a follow-up run is starting or running. */
  busy?: boolean;
}

function optionOutcome(option: GoOption, undecided: boolean): string {
  if (option.new_verdict === 'UNKNOWN') return 'The outcome cannot be computed until this is done.';
  const stability = option.new_stability ? ' (' + option.new_stability.toLowerCase() + ')' : '';
  // Without enough evidence the engine's projection is not shown as a number.
  if (undecided) return 'Could then reach ' + verdictLook(option.new_verdict).label + stability + ', if the scores hold.';
  const parts = [`Would give ${verdictLook(option.new_verdict).label}`];
  if (option.new_stability) parts.push(`(${option.new_stability.toLowerCase()})`);
  if (option.new_score !== null) parts.push(`at ${formatNumber(option.new_score)} of 100`);
  return `${parts.join(' ')}.`;
}

function scorePosition(score: number, tGo: number | undefined, tNo: number | undefined): string {
  if (tGo !== undefined && score >= tGo) return `At or above T_go (${formatNumber(tGo)}).`;
  if (tNo !== undefined && score >= tNo) {
    return `Between T_no (${formatNumber(tNo)}) and T_go (${tGo === undefined ? '?' : formatNumber(tGo)}).`;
  }
  if (tNo !== undefined) return `Below T_no (${formatNumber(tNo)}).`;
  return '';
}

function EvidenceList({ ids, evidence }: { ids: string[]; evidence: Map<string, EvidenceItem> }) {
  if (ids.length === 0) return <p className="hint">No evidence cited.</p>;
  return (
    <ul className="evidence">
      {ids.map((id) => {
        const item = evidence.get(id);
        const href = item ? safeHttpUrl(item.url) : null;
        return (
          <li key={id}>
            {href ? (
              <a href={href} target="_blank" rel="noopener noreferrer">
                {id}
              </a>
            ) : (
              <span className="evidence-id">{id}</span>
            )}
            {item ? (
              <>
                <span className="muted">
                  {' '}
                  {item.card_name ? `${item.card_name}, ` : ''}
                  {item.source}
                </span>
                <blockquote>{item.quote}</blockquote>
              </>
            ) : (
              <span className="muted"> (source not loaded)</span>
            )}
          </li>
        );
      })}
    </ul>
  );
}

/** The verdict card: verdict, gates, six dimension scores with evidence, sensitivity and what-if. */
export function VerdictCard({ verdict, evidence = [], title, onApply, onChallenge, busy = false }: VerdictCardProps) {
  const baseId = useId();
  const undecided = isUndecided(verdict);
  const look = verdictLook(verdict.verdict);
  const byDimension = scoresByDimension(verdict);
  const evidenceById = new Map(evidence.map((item) => [item.evidence_id, item]));
  const { T_go: tGo, T_no: tNo, floor } = verdict.thresholds;
  const hasStability = verdict.sensitivity.runs > 0;
  const showOverall = !undecided && verdict.score !== null;

  return (
    <article className="card verdict-card" aria-labelledby={`${baseId}-title`}>
      <header className="card-head">
        <div>
          <p className="eyebrow">Verdict card · Version {verdict.version}</p>
          <h2 id={`${baseId}-title`}>{title || 'Your idea'}</h2>
        </div>
        <p className="badges" aria-label="Verdict">
          <VerdictBadge verdict={verdict.verdict} large />
          {hasStability && <StabilityBadge stability={verdict.stability} />}
        </p>
      </header>
      <p className="meaning">{look.meaning}</p>
      {/* An undecided verdict is explained by the missing list and the gates. The engine's own
          reasons can quote the weighted score it computed, which must not be shown here. */}
      {!undecided && verdict.reasons.length > 0 && (
        <ul className="reasons">
          {verdict.reasons.map((reason) => (
            <li key={reason}>{reason}</li>
          ))}
        </ul>
      )}

      {undecided && (
        <section className={`callout tone-${look.tone}`} aria-labelledby={`${baseId}-missing`}>
          <h3 id={`${baseId}-missing`}>What was missing</h3>
          <p>The engine did not decide, and no score is shown, because a number here would be a guess.</p>
          {verdict.missing.length > 0 ? (
            <ul>
              {verdict.missing.map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
          ) : (
            <p>The engine did not say what was missing.</p>
          )}
        </section>
      )}

      <section aria-labelledby={`${baseId}-gates`}>
        <h3 id={`${baseId}-gates`}>Gates</h3>
        <ul className="gates">
          {GATES.map((gate) => {
            const detail = verdict.gate_details[gate];
            return (
              <li key={gate} className="gate">
                <StatusBadge look={gateLook(verdict.gates[gate])} />
                <div>
                  <p className="gate-title">{GATE_LABELS[gate].title} gate</p>
                  <p className="hint">{GATE_LABELS[gate].rule}</p>
                  {detail && <p className="gate-detail">{detail}</p>}
                </div>
              </li>
            );
          })}
        </ul>
      </section>

      {!undecided && (
        <section aria-labelledby={`${baseId}-overall`}>
          <h3 id={`${baseId}-overall`}>Overall score</h3>
          {showOverall && verdict.score !== null ? (
            <>
              <p className="overall">
                <strong className="overall-score">{formatNumber(verdict.score)}</strong> of 100
                <span className="muted"> {scorePosition(verdict.score, tGo, tNo)}</span>
              </p>
              <div
                className="meter"
                role="img"
                aria-label={`Score ${formatNumber(verdict.score)} of 100. T_no is ${tNo ?? 'not set'}, T_go is ${tGo ?? 'not set'}.`}
              >
                <div className={`meter-fill tone-${look.tone}`} style={{ width: `${Math.max(0, Math.min(100, verdict.score))}%` }} />
                {tNo !== undefined && (
                  <span className="meter-mark" style={{ left: `${tNo}%` }}>
                    <span>T_no {formatNumber(tNo)}</span>
                  </span>
                )}
                {tGo !== undefined && (
                  <span className="meter-mark" style={{ left: `${tGo}%` }}>
                    <span>T_go {formatNumber(tGo)}</span>
                  </span>
                )}
              </div>
              <dl className="facts">
                <div>
                  <dt>Confidence</dt>
                  <dd>{verdict.confidence === null ? '—' : formatPercent(verdict.confidence)}</dd>
                </div>
                <div>
                  <dt>Weakest dimension</dt>
                  <dd>{verdict.weakest_dimension ? dimensionLabel(verdict.weakest_dimension) : '—'}</dd>
                </div>
                {floor !== undefined && (
                  <div>
                    <dt>Floor</dt>
                    <dd>{formatNumber(floor)} on the first five dimensions</dd>
                  </div>
                )}
              </dl>
            </>
          ) : (
            <p className="hint">No overall score: a gate failed before the score was computed.</p>
          )}
        </section>
      )}

      <section aria-labelledby={`${baseId}-dimensions`}>
        <h3 id={`${baseId}-dimensions`}>{undecided ? 'Evidence found per dimension' : 'Dimension scores'}</h3>
        <ol className="dimensions">
          {DIMENSIONS.map((dimension) => {
            const score = byDimension[dimension];
            const label = dimensionLabel(dimension);
            const scored = isScored(score);
            const weight = verdict.weights[dimension];
            const belowFloor = scored && floor !== undefined && FLOOR_DIMENSIONS.includes(dimension) && score.score < floor;
            const features = score ? Object.entries(score.features) : [];
            return (
              <li key={dimension} className="dimension">
                <div className="dimension-head">
                  <h4>{label}</h4>
                  {undecided ? (
                    <span className="muted">{scored ? 'Score withheld' : 'Not scored'}</span>
                  ) : scored ? (
                    <span className="dimension-score">
                      <strong>{formatNumber(score.score)}</strong> of 5
                    </span>
                  ) : (
                    <span className="muted">Not scored</span>
                  )}
                </div>
                {!undecided && scored && (
                  <>
                    <div className="bar" role="img" aria-label={`${label}: ${formatNumber(score.score)} of 5`}>
                      <div className="bar-fill" style={{ width: `${(score.score / 5) * 100}%` }} />
                    </div>
                    <dl className="facts facts-inline">
                      <div>
                        <dt>Confidence</dt>
                        <dd>{formatPercent(score.confidence)}</dd>
                      </div>
                      <div>
                        <dt>Weight</dt>
                        <dd>{weight === undefined ? '—' : `${formatNumber(weight)} of 100`}</dd>
                      </div>
                      {belowFloor && (
                        <div>
                          <dt>Floor</dt>
                          <dd>Below the floor of {formatNumber(floor)}</dd>
                        </div>
                      )}
                    </dl>
                  </>
                )}
                {!scored && (
                  <p className="hint">
                    {score?.abstained
                      ? 'The scorer abstained: it had no evidence it could cite.'
                      : 'No evidence-backed score was produced for this dimension.'}
                  </p>
                )}
                {score?.reason && <p className="reason">{score.reason}</p>}
                {features.length > 0 && (
                  <dl className="features" aria-label={`${label}: computed features`}>
                    {features.map(([name, value]) => (
                      <div key={name}>
                        <dt>{humanize(name)}</dt>
                        <dd>{formatFeature(value)}</dd>
                      </div>
                    ))}
                  </dl>
                )}
                {score && (scored || score.evidence_ids.length > 0) && (
                  <>
                    <p className="sub-heading">Evidence</p>
                    <EvidenceList ids={score.evidence_ids} evidence={evidenceById} />
                  </>
                )}
                {onChallenge && !undecided && scored && (
                  <button
                    type="button"
                    onClick={() => onChallenge(score)}
                    disabled={busy}
                    aria-label={`Challenge the ${label} score`}
                  >
                    Challenge
                  </button>
                )}
              </li>
            );
          })}
        </ol>
      </section>

      {!undecided && (
        <section aria-labelledby={`${baseId}-sensitivity`}>
          <h3 id={`${baseId}-sensitivity`}>Sensitivity</h3>
          {verdict.sensitivity.runs === 0 ? (
            <p className="hint">Not run: the sensitivity check needs a computed score.</p>
          ) : verdict.sensitivity.flipped === 0 ? (
            <p>None of the {verdict.sensitivity.runs} runs changed the verdict, so it is stable.</p>
          ) : (
            <>
              <p>
                {verdict.sensitivity.flipped} of {verdict.sensitivity.runs} runs changed the verdict, so it is borderline.
                These changes flip it:
              </p>
              <table className="table">
                <thead>
                  <tr>
                    <th scope="col">Change</th>
                    <th scope="col">Score</th>
                    <th scope="col">Verdict</th>
                  </tr>
                </thead>
                <tbody>
                  {verdict.sensitivity.flips.map((flip) => (
                    <tr key={flip.change}>
                      <th scope="row">{flip.change}</th>
                      <td>{formatNumber(flip.score)}</td>
                      <td>
                        <VerdictBadge verdict={flip.verdict} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </>
          )}
        </section>
      )}

      <section aria-labelledby={`${baseId}-whatif`}>
        <h3 id={`${baseId}-whatif`}>What would make this GO?</h3>
        {verdict.what_would_make_go.length === 0 ? (
          <p>
            {verdict.verdict === 'GO'
              ? 'Nothing to change: this is already a stable GO.'
              : 'The engine found no change that would make this a GO.'}
          </p>
        ) : (
          <>
            <ol className="options">
              {verdict.what_would_make_go.map((option, index) => (
                <li key={`${index}-${option.change}`} className="option">
                  <div>
                    <p className="option-change">{option.change}</p>
                    <p className="muted">{optionOutcome(option, undecided)}</p>
                  </div>
                  {onApply && (
                    <button
                      type="button"
                      onClick={() => onApply(index, option)}
                      disabled={busy}
                      aria-label={`Apply option ${index + 1}: ${option.change}`}
                    >
                      Apply
                    </button>
                  )}
                </li>
              ))}
            </ol>
            {onApply && <p className="hint">Apply starts a what-if run and saves the result as the next version of this idea.</p>}
          </>
        )}
      </section>

      <footer className="card-foot">
        {Object.entries(verdict.versions)
          .filter(([, value]) => value)
          .map(([name, value]) => (
            <span key={name}>
              {humanize(name)}: {value}
            </span>
          ))}
        {verdict.run_id && <Link to={`/runs/${encodeURIComponent(verdict.run_id)}/trace`}>Run trace</Link>}
      </footer>
    </article>
  );
}
