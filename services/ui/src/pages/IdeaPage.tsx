import { ClipboardCheck, GitCompareArrows } from 'lucide-react';
import { useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router';

import { errorMessage, evidenceFor, listVersions, startValidate } from '../api';
import { VerdictBadge } from '../components/Badges';
import { IdeaText } from '../components/IdeaText';
import { PageHeader } from '../components/PageHeader';
import { Empty, ErrorMessage, Loading } from '../components/States';
import { VerdictWorkspace } from '../components/VerdictWorkspace';
import { useLoad } from '../hooks/useLoad';
import { usePageTitle } from '../hooks/usePageTitle';
import { formatDay } from '../lib/labels';

/** The verdict card of one stored idea version, reached from Discover, History and Compare. */
export function IdeaPage() {
  const { ideaId = '' } = useParams();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const wanted = Number(params.get('version')) || null;
  // What the address asks for. A what-if applied on this page shows the next version in place
  // without changing it, so the card and its summary of changes stay on screen.
  const viewKey = `${ideaId}:${wanted ?? 'latest'}`;
  const [starting, setStarting] = useState(false);
  const [startError, setStartError] = useState<string | null>(null);
  const [shown, setShown] = useState<{ viewKey: string; version: number } | null>(null);

  const versions = useLoad(`versions:${ideaId}`, (signal) => listVersions(ideaId, signal));
  const list = versions.data ?? [];
  const selected = list.find((version) => version.version === wanted) ?? list[list.length - 1] ?? null;
  const evidence = useLoad(selected?.verdict ? `evidence:${viewKey}` : null, (signal) =>
    selected ? evidenceFor(selected, signal) : Promise.resolve([]),
  );
  usePageTitle(selected?.title || 'Idea');

  async function validate() {
    setStarting(true);
    setStartError(null);
    try {
      const started = await startValidate({ idea_id: ideaId });
      void navigate(`/validate?run=${encodeURIComponent(started.run_id)}&idea=${encodeURIComponent(started.idea_id)}`);
    } catch (failure) {
      setStartError(errorMessage(failure));
      setStarting(false);
    }
  }

  if (versions.status === 'loading') return <Loading label="Loading the idea" lines={5} />;
  if (versions.status === 'error') return <ErrorMessage message={versions.error} onRetry={versions.reload} />;
  if (!selected) {
    return (
      <Empty title="This idea has no versions.">
        <Link className="btn" to="/history">
          Back to history
        </Link>
      </Empty>
    );
  }
  const currentVersion = shown && shown.viewKey === viewKey ? shown.version : selected.version;

  return (
    <>
      <PageHeader title={selected.title || 'Idea'} eyebrow={`Idea · ${list.length} ${list.length === 1 ? 'version' : 'versions'}`}>
        <Link className="btn ghost" to={`/compare?a=${encodeURIComponent(ideaId)}`}>
          <GitCompareArrows size={16} />
          Compare
        </Link>
      </PageHeader>

      <div className={`idea-top${list.length > 1 ? ' has-versions' : ''}`}>
        {selected.text && (
          <section className="panel idea-brief" aria-label="The idea">
            <p className="eyebrow">The idea</p>
            <IdeaText text={selected.text} />
          </section>
        )}
        {list.length > 1 && (
          <nav className="panel versions-nav" aria-label="Versions of this idea">
            <p className="eyebrow">Versions</p>
            <ul className="versions">
              {list.map((version) => {
                const current = version.version === currentVersion;
                return (
                  <li key={version.version} className={`version-item${current ? ' is-current' : ''}`}>
                    <div className="version-row">
                      <Link
                        to={`/ideas/${encodeURIComponent(ideaId)}?version=${version.version}`}
                        aria-current={current ? 'page' : undefined}
                      >
                        Version {version.version}
                      </Link>{' '}
                      {version.verdict ? <VerdictBadge verdict={version.verdict.verdict} /> : <span className="muted">no verdict</span>}
                    </div>
                    <span className="version-note">
                      {version.change_note ? ` ${version.change_note}` : ` Created ${formatDay(version.created_at)}`}
                    </span>
                  </li>
                );
              })}
            </ul>
          </nav>
        )}
      </div>

      {!selected.verdict ? (
        <Empty title={`Version ${selected.version} has no verdict yet.`} icon={<ClipboardCheck size={22} />}>
          <p>Run the full validation to score it on the six dimensions.</p>
          {startError && (
            <p className="field-error" role="alert">
              {startError}
            </p>
          )}
          <button type="button" className="primary" onClick={() => void validate()} disabled={starting}>
            {starting ? 'Starting…' : 'Validate this idea'}
          </button>
        </Empty>
      ) : evidence.status === 'loading' ? (
        <Loading label="Loading the evidence" lines={5} />
      ) : (
        <VerdictWorkspace
          key={viewKey}
          ideaId={ideaId}
          title={selected.title || 'Idea'}
          verdict={selected.verdict}
          evidence={evidence.data ?? []}
          onChanged={(verdict) => {
            setShown({ viewKey, version: verdict.version });
            versions.reload();
          }}
        />
      )}
    </>
  );
}
