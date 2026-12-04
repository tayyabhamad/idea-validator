import { ShieldCheck, ShieldX, Swords } from 'lucide-react';
import { useId } from 'react';

import type { ChallengeResult } from '../api';
import { dimensionLabel } from '../lib/labels';

/** After a challenge run: which claims the critic defended and which it removed. */
export function ChallengeOutcome({ result }: { result: ChallengeResult }) {
  const headingId = useId();
  const defended = result.claims.filter((claim) => claim.supported);
  const removed = result.claims.filter((claim) => !claim.supported);
  return (
    <section className="card challenge-outcome" aria-labelledby={headingId}>
      <div className="card-title">
        <span className="icon-tile small tone-warn" aria-hidden="true">
          <Swords size={16} />
        </span>
        <h3 id={headingId}>Challenge result{result.dimension ? `: ${dimensionLabel(result.dimension)}` : ''}</h3>
      </div>
      {result.claims.length === 0 ? (
        <p>The challenge run returned no claims. The card below is the recomputed verdict.</p>
      ) : (
        <>
          <p className="muted">
            {defended.length} defended, {removed.length} removed. The card below is recomputed without the removed claims.
          </p>
          <ul className="claims">
            {result.claims.map((claim) => (
              <li key={claim.id} className={`claim tone-${claim.supported ? 'good' : 'bad'}`}>
                <span className={`badge tone-${claim.supported ? 'good' : 'bad'}`}>
                  {claim.supported ? <ShieldCheck strokeWidth={2.2} /> : <ShieldX strokeWidth={2.2} />}{' '}
                  {claim.supported ? 'Defended' : 'Removed'}
                </span>
                <div>
                  <p>{claim.text}</p>
                  {claim.reason && <p className="hint">{claim.reason}</p>}
                  {claim.missing_ids.length > 0 && <p className="hint">Evidence not found: {claim.missing_ids.join(', ')}</p>}
                </div>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
