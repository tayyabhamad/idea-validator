import {
  ArrowRight,
  ChevronRight,
  CircleHelp,
  ExternalLink,
  FileSearch,
  ListChecks,
  Scale,
  Sparkles,
  Swords,
  TriangleAlert,
  Waypoints,
} from 'lucide-react';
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
  sourceLabel,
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
  if (tGo !== undefined && score >= tGo) return `At or above the GO line (${formatNumber(tGo)}).`;
  if (tNo !== undefined && score >= tNo) {
    return `Between the NO-GO line (${formatNumber(tNo)}) and the GO line (${tGo === undefined ? '?' : formatNumber(tGo)}).`;
  }
  if (tNo !== undefined) return `Below the NO-GO line (${formatNumber(tNo)}).`;
  return '';
}

const RING = { size: 132, stroke: 11 };

/** The overall score as a ring, with ticks at the NO-GO line and the GO line. */
function ScoreRing({ score, tGo, tNo, tone }: { score: number; tGo?: number; tNo?: number; tone: string }) {
  const radius = (RING.size - RING.stroke) / 2;
  const centre = RING.size / 2;
  const length = 2 * Math.PI * radius;
  const share = Math.max(0, Math.min(100, score)) / 100;
  const tick = (value: number) => {
    const angle = (value / 100) * 2 * Math.PI - Math.PI / 2;
    const inner = radius - RING.stroke / 2 - 3;
    const outer = radius + RING.stroke / 2 + 3;
    return {
      x1: centre + inner * Math.cos(angle),
      y1: centre + inner * Math.sin(angle),
      x2: centre + outer * Math.cos(angle),
      y2: centre + outer * Math.sin(angle),
    };
  };
  return (
    <div className={`ring tone-${tone}`}>
      <svg
        width={RING.size}
        height={RING.size}
        viewBox={`0 0 ${RING.size} ${RING.size}`}
        role="img"
        aria-label={`Score ${formatNumber(score)} of 100. The NO-GO line is ${tNo === undefined ? 'not set' : formatNumber(tNo)}, the GO line is ${tGo === undefined ? 'not set' : formatNumber(tGo)}.`}
      >
        <circle className="ring-track" cx={centre} cy={centre} r={radius} strokeWidth={RING.stroke} fill="none" />
        <circle
          className="ring-fill"
          cx={centre}
          cy={centre}
          r={radius}
          strokeWidth={RING.stroke}
          fill="none"
          strokeLinecap="round"
          strokeDasharray={`${share * length} ${length}`}
          transform={`rotate(-90 ${centre} ${centre})`}
        />
        {tNo !== undefined && <line className="ring-tick" {...tick(tNo)} />}
        {tGo !== undefined && <line className="ring-tick" {...tick(tGo)} />}
      </svg>
      <div className="ring-label">
        <strong>{formatNumber(score)}</strong>
        <span> of 100</span>
      </div>
    </div>
  );
}

function EvidenceList({ ids, evidence }: { ids: string[]; evidence: Map<string, EvidenceItem> }) {
  if (ids.length === 0) return <p className="hint">No evidence cited.</p>;
  return (
    <ul className="evidence">
      {ids.map((id) => {
        const item = evidence.get(id);
        const href = item ? safeHttpUrl(item.url) : null;
        return (
          <li key={id} className="evidence-item">
            <div className="evidence-meta">
              {item && <span className="chip">{sourceLabel(item.source)}</span>}
              {item?.card_name && <span className="evidence-name">{item.card_name}</span>}
              {href ? (
                <a className="evidence-id" href={href} target="_blank" rel="noopener noreferrer">
                  {id}
                  <ExternalLink size={12} aria-hidden="true" />
                </a>
              ) : (
                <span className="evidence-id">{id}</span>
              )}
            </div>
            {item ? <blockquote>{item.quote}</blockquote> : <p className="hint">The source of this item was not loaded.</p>}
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
  const passed = GATES.filter((gate) => verdict.gates[gate] === 'pass').length;

  return (
    <article className="verdict-card" aria-labelledby={`${baseId}-title`}>
      <section className={`card verdict-hero tone-${look.tone}`}>
        <div className="hero-main">
          <p className="eyebrow">Verdict card · Version {verdict.version}</p>
          <h2 id={`${baseId}-title`}>{title || 'Your idea'}</h2>
          <p className="badges" aria-label="Verdict">
            <VerdictBadge verdict={verdict.verdict} large />
            {hasStability && <StabilityBadge stability={verdict.stability} />}
          </p>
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
        </div>

        {undecided ? (
          <div className="hero-side hero-noscore">
            <span className="icon-tile tone-neutral" aria-hidden="true">
              <CircleHelp size={22} />
            </span>
            <p className="hero-side-title">No score</p>
            <p className="hint">A number here would be a guess, so none is shown.</p>
          </div>
        ) : (
          <section className="hero-side" aria-labelledby={`${baseId}-overall`}>
            <h3 id={`${baseId}-overall`} className="eyebrow">
              Overall score
            </h3>
            {showOverall && verdict.score !== null ? (
              <>
                <ScoreRing score={verdict.score} tGo={tGo} tNo={tNo} tone={look.tone} />
                <p className="hint position">{scorePosition(verdict.score, tGo, tNo)}</p>
                <dl className="facts hero-facts">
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
      </section>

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

      <div className="verdict-grid">
        <section className="card" aria-labelledby={`${baseId}-gates`}>
          <div className="panel-head">
            <div className="card-title">
              <span className="icon-tile small" aria-hidden="true">
                <ListChecks size={16} />
              </span>
              <h3 id={`${baseId}-gates`}>Gates</h3>
            </div>
            <span className="chip">
              {passed} of {GATES.length} passed
            </span>
          </div>
          <p className="rule-note">
            <Scale size={14} aria-hidden="true" />
            Checked in order by the rule engine, not by a model. A failed gate decides the verdict.
          </p>
          <ul className="gates">
            {GATES.map((gate) => {
              const detail = verdict.gate_details[gate];
              const gateState = gateLook(verdict.gates[gate]);
              return (
                <li key={gate} className={`gate tone-${gateState.tone}`}>
                  <StatusBadge look={gateState} />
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
          <section className="card" aria-labelledby={`${baseId}-sensitivity`}>
            <div className="card-title">
              <span className="icon-tile small" aria-hidden="true">
                <Waypoints size={16} />
              </span>
              <h3 id={`${baseId}-sensitivity`}>Sensitivity</h3>
            </div>
            {verdict.sensitivity.runs === 0 ? (
              <p className="hint">Not run: the sensitivity check needs a computed score.</p>
            ) : verdict.sensitivity.flipped === 0 ? (
              <p>None of the {verdict.sensitivity.runs} runs changed the verdict, so it is stable.</p>
            ) : (
              <>
                <p>
                  {verdict.sensitivity.flipped} of {verdict.sensitivity.runs} runs changed the verdict, so it is borderline. These changes
                  flip it:
                </p>
                <div className="table-scroll">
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
                          <td className="num">{formatNumber(flip.score)}</td>
                          <td>
                            <VerdictBadge verdict={flip.verdict} />
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </>
            )}
          </section>
        )}
      </div>

      <section className="card" aria-labelledby={`${baseId}-dimensions`}>
        <div className="panel-head">
          <div className="card-title">
            <span className="icon-tile small" aria-hidden="true">
              <FileSearch size={16} />
            </span>
            <h3 id={`${baseId}-dimensions`}>{undecided ? 'Evidence found per dimension' : 'Dimension scores'}</h3>
          </div>
          {!undecided && <span className="hint">Each score is 0 to 5 and cites its sources.</span>}
        </div>
        <ol className="dimensions">
          {DIMENSIONS.map((dimension) => {
            const score = byDimension[dimension];
            const label = dimensionLabel(dimension);
            const scored = isScored(score);
            const weight = verdict.weights[dimension];
            const belowFloor = scored && floor !== undefined && FLOOR_DIMENSIONS.includes(dimension) && score.score < floor;
            const features = score ? Object.entries(score.features) : [];
            const cited = score?.evidence_ids.length ?? 0;
            const showEvidence = score !== undefined && (scored || cited > 0);
            return (
              <li key={dimension} className={`dimension${belowFloor ? ' below-floor' : ''}`}>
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
                      <div className={`bar-fill${belowFloor ? ' tone-bad' : ''}`} style={{ width: `${(score.score / 5) * 100}%` }} />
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
                        <div className="floor-note">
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
                {(showEvidence || features.length > 0 || (onChallenge && !undecided && scored)) && (
                  <div className="dimension-foot">
                    {(showEvidence || features.length > 0) && (
                      <details className="disclosure">
                        <summary>
                          <ChevronRight size={14} className="chevron" aria-hidden="true" />
                          Evidence
                          <span className="count">{cited}</span>
                        </summary>
                        <div className="disclosure-body">
                          {features.length > 0 && (
                            <div className="evidence-block">
                              <p className="sub-heading">Signals</p>
                              <dl className="features" aria-label={`${label}: computed features`}>
                                {features.map(([name, value]) => (
                                  <div key={name}>
                                    <dt>{humanize(name)}</dt>
                                    <dd>{formatFeature(value)}</dd>
                                  </div>
                                ))}
                              </dl>
                            </div>
                          )}
                          {showEvidence && (
                            <div className="evidence-block">
                              <p className="sub-heading">Evidence</p>
                              <EvidenceList ids={score.evidence_ids} evidence={evidenceById} />
                            </div>
                          )}
                        </div>
                      </details>
                    )}
                    {onChallenge && !undecided && scored && (
                      <button
                        type="button"
                        className="ghost small challenge-btn"
                        onClick={() => onChallenge(score)}
                        disabled={busy}
                        aria-label={`Challenge the ${label} score`}
                      >
                        <Swords size={14} />
                        Challenge
                      </button>
                    )}
                  </div>
                )}
              </li>
            );
          })}
        </ol>
      </section>

      <section className="card" aria-labelledby={`${baseId}-whatif`}>
        <div className="card-title">
          <span className="icon-tile small tone-good" aria-hidden="true">
            <Sparkles size={16} />
          </span>
          <h3 id={`${baseId}-whatif`}>What would make this GO?</h3>
        </div>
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
                  <span className="option-index" aria-hidden="true">
                    {index + 1}
                  </span>
                  <div>
                    <p className="option-change">{option.change}</p>
                    <p className="option-outcome">
                      <ArrowRight size={14} aria-hidden="true" />
                      {optionOutcome(option, undecided)}
                    </p>
                  </div>
                  {onApply && (
                    <button
                      type="button"
                      className="soft small"
                      onClick={() => onApply(index, option)}
                      disabled={busy}
                      aria-label={`Apply option ${index + 1}: ${option.change}`}
                    >
                      <Sparkles size={14} />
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

      {verdict.what_would_make_go.length === 0 && verdict.verdict === 'NO-GO' && (
        <p className="hint risk-note">
          <TriangleAlert size={14} aria-hidden="true" />
          Change the idea or your profile and validate it again to get a new verdict.
        </p>
      )}

      <footer className="card-foot">
        {Object.entries(verdict.versions)
          .filter(([, value]) => value)
          .map(([name, value]) => (
            <span key={name}>
              {humanize(name)}: <span className="mono">{value}</span>
            </span>
          ))}
        {verdict.run_id && <Link to={`/runs/${encodeURIComponent(verdict.run_id)}/trace`}>Run trace</Link>}
      </footer>
    </article>
  );
}
