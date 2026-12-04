import { ArrowLeftRight, ArrowRight, GitCompareArrows, Lightbulb } from 'lucide-react';
import { useId } from 'react';
import { Link, useSearchParams } from 'react-router';

import { compare, listIdeas } from '../api';
import { CompareTable } from '../components/CompareTable';
import { PageHeader } from '../components/PageHeader';
import { Empty, ErrorMessage, Loading } from '../components/States';
import { useLoad } from '../hooks/useLoad';
import { usePageTitle } from '../hooks/usePageTitle';

export function ComparePage() {
  usePageTitle('Compare');
  const id = useId();
  const [params, setParams] = useSearchParams();
  const a = params.get('a') ?? '';
  const b = params.get('b') ?? '';
  const ideas = useLoad('ideas', listIdeas);
  const ready = a !== '' && b !== '' && a !== b;
  const result = useLoad(ready ? `compare:${a}:${b}` : null, (signal) => compare(a, b, signal));

  function choose(next: { a: string; b: string }) {
    setParams(Object.fromEntries(Object.entries(next).filter(([, item]) => item !== '')));
  }

  return (
    <>
      <PageHeader title="Compare two ideas" lead="Pick two ideas to see their verdicts and six dimension scores side by side." />
      {ideas.status === 'loading' && <Loading label="Loading your ideas" />}
      {ideas.status === 'error' && <ErrorMessage message={ideas.error} onRetry={ideas.reload} />}
      {ideas.status === 'ready' && ideas.data.length < 2 && (
        <Empty title="You need two ideas to compare." icon={<GitCompareArrows size={22} />}>
          <p>
            <Link to="/discover">Discover ideas</Link> or <Link to="/validate">validate your own</Link>.
          </p>
        </Empty>
      )}
      {ideas.status === 'ready' && ideas.data.length >= 2 && (
        <>
          <div className="panel compare-picker">
            {(['a', 'b'] as const).map((side) => (
              <div className="field" key={side}>
                <div className="side-head">
                  <span className={`side-tag side-${side}`} aria-hidden="true">
                    {side.toUpperCase()}
                  </span>
                  <label htmlFor={`${id}-${side}`}>{side === 'a' ? 'First idea' : 'Second idea'}</label>
                </div>
                <select
                  id={`${id}-${side}`}
                  value={side === 'a' ? a : b}
                  onChange={(event) => choose(side === 'a' ? { a: event.target.value, b } : { a, b: event.target.value })}
                >
                  <option value="">Choose an idea</option>
                  {ideas.data.map((idea) => (
                    <option key={idea.id} value={idea.id}>
                      {idea.title}
                    </option>
                  ))}
                </select>
              </div>
            ))}
            <button
              type="button"
              className="icon-btn swap-btn"
              onClick={() => choose({ a: b, b: a })}
              disabled={a === '' && b === ''}
              aria-label="Swap the two ideas"
              title="Swap the two ideas"
            >
              <ArrowLeftRight size={18} />
            </button>
          </div>
          {a !== '' && a === b && <p className="field-error">Choose two different ideas.</p>}
          {!ready && a !== b && (
            <Empty title="Choose two ideas" icon={<Lightbulb size={22} />}>
              <p>Choose both ideas to see the comparison.</p>
            </Empty>
          )}
          {ready && result.status === 'loading' && <Loading label="Comparing" lines={5} />}
          {ready && result.status === 'error' && <ErrorMessage message={result.error} onRetry={result.reload} />}
          {ready && result.status === 'ready' && (
            <>
              <CompareTable result={result.data} />
              <div className="compare-links">
                {[result.data.a, result.data.b].map((side) => (
                  <Link key={side.idea_id} className="btn ghost small" to={`/ideas/${encodeURIComponent(side.idea_id)}`}>
                    Open {side.title}
                    <ArrowRight size={14} />
                  </Link>
                ))}
              </div>
            </>
          )}
        </>
      )}
    </>
  );
}
