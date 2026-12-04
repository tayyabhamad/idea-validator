import { useId, useState } from 'react';
import type { FormEvent } from 'react';
import { Link, useSearchParams } from 'react-router';

import { errorMessage, readDiscoverResult, startDiscover } from '../api';
import type { DiscoverIdea } from '../api';
import { StabilityBadge, VerdictBadge } from '../components/Badges';
import { RunSession } from '../components/RunSession';
import { Empty } from '../components/States';
import { usePageTitle } from '../hooks/usePageTitle';
import { formatNumber } from '../lib/labels';

const MAX_WISH = 300;

function Results({ ideas }: { ideas: DiscoverIdea[] }) {
  if (ideas.length === 0) {
    return (
      <Empty title="No idea survived.">
        <p>Every idea was dropped by the critic or had too little evidence. Try another wish, or widen the interests in your profile.</p>
      </Empty>
    );
  }
  return (
    <ol className="ranked">
      {ideas.map((idea) => (
        <li key={idea.idea_id} className="panel ranked-item">
          <span className="rank" aria-label={`Rank ${idea.rank}`}>
            {idea.rank}
          </span>
          <div>
            <h3>
              <Link to={`/ideas/${encodeURIComponent(idea.idea_id)}`}>{idea.title}</Link>
            </h3>
            {idea.pitch && <p>{idea.pitch}</p>}
            <p className="badges">
              <VerdictBadge verdict={idea.verdict} />
              {idea.verdict !== 'INSUFFICIENT_EVIDENCE' && idea.score !== null && (
                <>
                  <StabilityBadge stability={idea.stability} />
                  <span className="score-chip">
                    <strong>{formatNumber(idea.score)}</strong> of 100
                  </span>
                </>
              )}
            </p>
            {idea.reason && <p className="reason">{idea.reason}</p>}
            <p>
              <Link to={`/ideas/${encodeURIComponent(idea.idea_id)}`} aria-label={`Open the verdict card for ${idea.title}`}>
                Open verdict card
              </Link>
            </p>
          </div>
        </li>
      ))}
    </ol>
  );
}

export function DiscoverPage() {
  usePageTitle('Discover');
  const id = useId();
  const [params, setParams] = useSearchParams();
  const runId = params.get('run');
  const [wish, setWish] = useState('');
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [results, setResults] = useState<{ runId: string; ideas: DiscoverIdea[] } | null>(null);
  const ideas = results && results.runId === runId ? results.ideas : null;

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setStarting(true);
    setError(null);
    try {
      const { run_id } = await startDiscover(wish);
      setParams({ run: run_id });
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setStarting(false);
    }
  }

  return (
    <>
      <h1>Discover ideas</h1>
      <p className="lead">
        Agents propose ideas that fit your profile, argue against them, validate the survivors and rank what is left.
      </p>

      {!runId && (
        <form className="panel form" onSubmit={(event) => void submit(event)}>
          <div className="field">
            <label htmlFor={`${id}-wish`}>Wish or niche (optional)</label>
            <p className="hint" id={`${id}-wish-hint`}>
              For example “tools for teaching assistants”. Leave empty to use only your profile.
            </p>
            <input
              id={`${id}-wish`}
              type="text"
              maxLength={MAX_WISH}
              value={wish}
              onChange={(event) => setWish(event.target.value)}
              aria-describedby={`${id}-wish-hint`}
            />
          </div>
          {error && (
            <p className="field-error" role="alert">
              {error}
            </p>
          )}
          <div className="actions">
            <button type="submit" className="primary" disabled={starting}>
              {starting ? 'Starting…' : 'Start'}
            </button>
          </div>
        </form>
      )}

      {runId && (
        <>
          <RunSession
            key={runId}
            runId={runId}
            kind="discover"
            onDone={(status) => setResults({ runId, ideas: readDiscoverResult(status.result) })}
            onDismiss={() => setParams({})}
          />
          {ideas && (
            <section aria-labelledby={`${id}-results`}>
              <h2 id={`${id}-results`}>Ranked ideas</h2>
              <Results ideas={ideas} />
              <div className="actions">
                <button type="button" onClick={() => setParams({})}>
                  Start another search
                </button>
              </div>
            </section>
          )}
        </>
      )}
    </>
  );
}
