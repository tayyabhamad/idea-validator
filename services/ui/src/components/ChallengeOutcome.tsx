import { useId } from 'react';

import type { ChallengeResult } from '../api';
import { dimensionLabel } from '../lib/labels';

/** After a challenge run: which claims the critic defended and which it removed. */
export function ChallengeOutcome({ result }: { result: ChallengeResult }) {
  const headingId = useId();
  const defended = result.claims.filter((claim) => claim.supported);
  const removed = result.claims.filter((claim) => !claim.supported);
  return (
    <section className="callout" aria-labelledby={headingId}>
      <h3 id={headingId}>Challenge result{result.dimension ? `: ${dimensionLabel(result.dimension)}` : ''}</h3>
      {result.claims.length === 0 ? (
        <p>The challenge run returned no claims. The card below is the recomputed verdict.</p>
      ) : (
        <>
          <p>
            {defended.length} defended, {removed.length} removed. The card below is recomputed without the removed claims.
          </p>
          <ul className="claims">
            {result.claims.map((claim) => (
              <li key={claim.id}>
                <span className={`badge ${claim.supported ? 'tone-good' : 'tone-bad'}`}>
                  <span aria-hidden="true">{claim.supported ? '✓' : '✕'}</span> {claim.supported ? 'Defended' : 'Removed'}
                </span>
                <div>
                  <p>{claim.text}</p>
                  {claim.reason && <p className="muted">{claim.reason}</p>}
                  {claim.missing_ids.length > 0 && <p className="muted">Evidence not found: {claim.missing_ids.join(', ')}</p>}
                </div>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
