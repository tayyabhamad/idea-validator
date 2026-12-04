import { ArrowRight, CircleAlert, GitCompareArrows } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';

import { challenge, errorMessage, readChallengeResult, readVerdictResult, whatIf } from '../api';
import type { ChallengeResult, DimensionScore, EvidenceItem, GoOption, RunStarted, RunStatus, Verdict } from '../api';
import { dimensionLabel } from '../lib/labels';
import { mergeEvidence, verdictChanges } from '../lib/verdict';
import type { VerdictChange } from '../lib/verdict';
import { ChallengeOutcome } from './ChallengeOutcome';
import { RunSession } from './RunSession';
import { VerdictCard } from './VerdictCard';

interface VerdictWorkspaceProps {
  ideaId: string;
  title: string;
  verdict: Verdict;
  evidence: EvidenceItem[];
  /** Called after a what-if or challenge run produced a new verdict, so lists can refresh. */
  onChanged?: (verdict: Verdict) => void;
}

interface FollowUp {
  kind: 'whatif' | 'challenge';
  runId: string;
  label: string;
}

interface Outcome {
  kind: 'whatif' | 'challenge';
  label: string;
  changes: VerdictChange[];
  challenge: ChallengeResult | null;
}

/** "Competition: 2 → 3." with the two values set apart, so before and after read at a glance. */
function ChangeLine({ change, first }: { change: VerdictChange; first: boolean }) {
  if (first && change.from === change.to) {
    return (
      <li className="change">
        Verdict unchanged: <span className="change-after">{change.to}</span>
        <span className="visually-hidden">.</span>
      </li>
    );
  }
  return (
    <li className="change">
      <span className="change-label">{change.label}:</span> <span className="change-before">{change.from}</span>
      <span className="change-arrow">
        {' '}
        <ArrowRight size={14} aria-hidden="true" />
        <span className="visually-hidden">→</span>{' '}
      </span>
      <span className="change-after">{change.to}</span>
      <span className="visually-hidden">.</span>
    </li>
  );
}

/**
 * A verdict card plus the two things a user can do with it: apply a what-if option (which
 * produces the next version) and challenge a dimension. Each starts a run that is shown live.
 */
export function VerdictWorkspace({ ideaId, title, verdict, evidence, onChanged }: VerdictWorkspaceProps) {
  const [card, setCard] = useState({ verdict, evidence });
  const [outcome, setOutcome] = useState<Outcome | null>(null);
  const [followUp, setFollowUp] = useState<FollowUp | null>(null);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const outcomeRef = useRef<HTMLDivElement>(null);

  // Move focus to the summary of what changed, so the new version is announced.
  useEffect(() => {
    if (outcome) outcomeRef.current?.focus();
  }, [outcome]);

  async function start(kind: FollowUp['kind'], label: string, begin: () => Promise<RunStarted>) {
    setStarting(true);
    setError(null);
    try {
      const { run_id } = await begin();
      setFollowUp({ kind, runId: run_id, label });
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setStarting(false);
    }
  }

  function applyOption(index: number, option: GoOption) {
    void start('whatif', option.change, () => whatIf(ideaId, { option_index: index }));
  }

  function challengeScore(score: DimensionScore) {
    // The claim behind a dimension's score is its stated reason.
    const body = score.reason ? { dimension: score.dimension, claim: score.reason } : { dimension: score.dimension };
    void start('challenge', dimensionLabel(score.dimension), () => challenge(ideaId, body));
  }

  function finish(status: RunStatus) {
    if (!followUp) return;
    const challengeResult = followUp.kind === 'challenge' ? readChallengeResult(status.result) : null;
    const result = challengeResult ?? readVerdictResult(status.result);
    setFollowUp(null);
    if (!result) {
      setError('The run finished without a verdict.');
      return;
    }
    setOutcome({
      kind: followUp.kind,
      label: followUp.label,
      changes: verdictChanges(card.verdict, result.verdict),
      challenge: challengeResult,
    });
    setCard({ verdict: result.verdict, evidence: mergeEvidence(card.evidence, result.evidence) });
    onChanged?.(result.verdict);
  }

  return (
    <div className="workspace">
      {error && (
        <p className="field-error" role="alert">
          <CircleAlert size={16} />
          {error}
        </p>
      )}
      {followUp && (
        <>
          <p className="followup-note">
            <span className="chip tone-brand">{followUp.kind === 'whatif' ? 'What-if' : 'Challenge'}</span>
            {followUp.kind === 'whatif' ? 'Applying: ' : 'Challenging: '}
            {followUp.label}
          </p>
          <RunSession
            key={followUp.runId}
            runId={followUp.runId}
            kind={followUp.kind}
            onDone={finish}
            onDismiss={() => setFollowUp(null)}
          />
        </>
      )}
      {outcome && !followUp && (
        <div className="callout tone-brand outcome" ref={outcomeRef} tabIndex={-1} role="status">
          <p className="outcome-title">
            <GitCompareArrows size={16} aria-hidden="true" />
            <strong>
              {outcome.kind === 'whatif'
                ? `Version ${card.verdict.version} is shown. Applied: ${outcome.label}`
                : `The ${outcome.label} score was challenged and the verdict recomputed.`}
            </strong>
          </p>
          <ul className="changes">
            {outcome.changes.map((change, index) => (
              <ChangeLine key={change.label} change={change} first={index === 0} />
            ))}
          </ul>
        </div>
      )}
      {outcome?.challenge && !followUp && <ChallengeOutcome result={outcome.challenge} />}
      <VerdictCard
        verdict={card.verdict}
        evidence={card.evidence}
        title={title}
        onApply={applyOption}
        onChallenge={challengeScore}
        busy={starting || followUp !== null}
      />
    </div>
  );
}
