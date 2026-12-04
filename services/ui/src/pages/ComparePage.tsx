import { useId } from 'react';
import { Link, useSearchParams } from 'react-router';

import { compare, listIdeas } from '../api';
import { CompareTable } from '../components/CompareTable';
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

  function pick(side: 'a' | 'b', value: string) {
    const next = { a, b, [side]: value };
    setParams(Object.fromEntries(Object.entries(next).filter(([, item]) => item !== '')));
  }

  return (
    <>
      <h1>Compare two ideas</h1>
      <p className="lead">Pick two ideas to see their six dimension scores side by side.</p>
      {ideas.status === 'loading' && <Loading label="Loading your ideas" />}
      {ideas.status === 'error' && <ErrorMessage message={ideas.error} onRetry={ideas.reload} />}
      {ideas.status === 'ready' && ideas.data.length < 2 && (
        <Empty title="You need two ideas to compare.">
          <p>
            <Link to="/discover">Discover ideas</Link> or <Link to="/validate">validate your own</Link>.
          </p>
        </Empty>
      )}
      {ideas.status === 'ready' && ideas.data.length >= 2 && (
        <>
          <div className="panel form field-row">
            {(['a', 'b'] as const).map((side) => (
              <div className="field" key={side}>
                <label htmlFor={`${id}-${side}`}>{side === 'a' ? 'First idea' : 'Second idea'}</label>
                <select id={`${id}-${side}`} value={side === 'a' ? a : b} onChange={(event) => pick(side, event.target.value)}>
                  <option value="">Choose an idea</option>
                  {ideas.data.map((idea) => (
                    <option key={idea.id} value={idea.id}>
                      {idea.title}
                    </option>
                  ))}
                </select>
              </div>
            ))}
          </div>
          {a !== '' && a === b && <p className="field-error">Choose two different ideas.</p>}
          {!ready && a !== b && <p className="hint">Choose both ideas to see the comparison.</p>}
          {ready && result.status === 'loading' && <Loading label="Comparing" />}
          {ready && result.status === 'error' && <ErrorMessage message={result.error} onRetry={result.reload} />}
          {ready && result.status === 'ready' && (
            <>
              <CompareTable result={result.data} />
              <p>
                Open the cards: <Link to={`/ideas/${encodeURIComponent(result.data.a.idea_id)}`}>{result.data.a.title}</Link>
                {' · '}
                <Link to={`/ideas/${encodeURIComponent(result.data.b.idea_id)}`}>{result.data.b.title}</Link>
              </p>
            </>
          )}
        </>
      )}
    </>
  );
}
