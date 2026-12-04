import { ClipboardCheck, Compass, GitCompareArrows, Lightbulb, Search, SearchX } from 'lucide-react';
import { useId, useState } from 'react';
import { Link } from 'react-router';

import { listIdeas, listVersions } from '../api';
import type { IdeaSummary, IdeaVersion } from '../api';
import { StabilityBadge, VerdictBadge } from '../components/Badges';
import { PageHeader } from '../components/PageHeader';
import { Empty, ErrorMessage, Loading } from '../components/States';
import { useLoad } from '../hooks/useLoad';
import { usePageTitle } from '../hooks/usePageTitle';
import { formatDate, formatDay, formatNumber, formatPercent, verdictLook } from '../lib/labels';
import { isUndecided } from '../lib/verdict';

interface IdeaHistory {
  idea: IdeaSummary;
  /** Null when the versions of this one idea could not be loaded. */
  versions: IdeaVersion[] | null;
}

async function loadHistory(signal: AbortSignal): Promise<IdeaHistory[]> {
  const ideas = await listIdeas(signal);
  const versions = await Promise.allSettled(ideas.map((idea) => listVersions(idea.id, signal)));
  return ideas.map((idea, index) => {
    const result = versions[index];
    return { idea, versions: result?.status === 'fulfilled' ? result.value : null };
  });
}

const VERDICT_FILTERS = [
  { value: '', label: 'All verdicts' },
  { value: 'GO', label: 'GO' },
  { value: 'PIVOT', label: 'PIVOT' },
  { value: 'NO-GO', label: 'NO-GO' },
  { value: 'INSUFFICIENT_EVIDENCE', label: 'Insufficient evidence' },
  { value: 'none', label: 'No verdict yet' },
];

const SOURCE_FILTERS = [
  { value: '', label: 'All sources' },
  { value: 'own', label: 'Your own ideas' },
  { value: 'generated', label: 'From Discover' },
];

function VersionRows({ idea, versions }: IdeaHistory & { versions: IdeaVersion[] }) {
  return (
    <div className="table-scroll flush">
      <table className="table history-table">
        <caption className="visually-hidden">Versions of {idea.title}</caption>
        <thead>
          <tr>
            <th scope="col">Version</th>
            <th scope="col">Verdict</th>
            <th scope="col">Score</th>
            <th scope="col">Confidence</th>
            <th scope="col">Created</th>
            <th scope="col">Change</th>
          </tr>
        </thead>
        <tbody>
          {versions.map((version) => {
            const verdict = version.verdict;
            const decided = verdict !== null && !isUndecided(verdict);
            return (
              <tr key={version.version}>
                <th scope="row">
                  <Link to={`/ideas/${encodeURIComponent(idea.id)}?version=${version.version}`}>
                    Version {version.version}
                    <span className="visually-hidden"> of {idea.title}</span>
                  </Link>
                </th>
                <td>
                  {verdict ? (
                    <span className="badges">
                      <VerdictBadge verdict={verdict.verdict} />
                      {verdict.sensitivity.runs > 0 && <StabilityBadge stability={verdict.stability} />}
                    </span>
                  ) : (
                    <span className="muted">No verdict yet</span>
                  )}
                </td>
                <td className="num">{decided && verdict.score !== null ? `${formatNumber(verdict.score)} of 100` : '—'}</td>
                <td className="num">{decided && verdict.confidence !== null ? formatPercent(verdict.confidence) : '—'}</td>
                <td className="num muted">{formatDate(version.created_at)}</td>
                <td className="muted">{version.change_note || '—'}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function verdictOf(idea: IdeaSummary): string {
  return idea.latest_verdict?.verdict ?? 'none';
}

function Stats({ items }: { items: IdeaHistory[] }) {
  const count = (verdict: string) => items.filter(({ idea }) => verdictOf(idea) === verdict).length;
  const tiles = [
    { label: 'Ideas', value: items.length, tone: 'brand' },
    { label: 'GO', value: count('GO'), tone: 'good' },
    { label: 'PIVOT', value: count('PIVOT'), tone: 'warn' },
    { label: 'NO-GO', value: count('NO-GO'), tone: 'bad' },
    { label: 'Insufficient evidence', value: count('INSUFFICIENT_EVIDENCE'), tone: 'neutral' },
  ];
  return (
    <dl className="stats" aria-label="Latest verdicts">
      {tiles.map((tile) => (
        <div key={tile.label} className={`stat stat-${tile.tone}`}>
          <dt className="stat-label">
            <span className="stat-dot" aria-hidden="true" />
            {tile.label}
          </dt>
          <dd className="stat-value">{tile.value}</dd>
        </div>
      ))}
    </dl>
  );
}

function IdeaCard({ idea, versions }: IdeaHistory) {
  const latest = idea.latest_verdict;
  const look = latest ? verdictLook(latest.verdict) : null;
  return (
    <section className={`panel history-card${look ? ` tone-${look.tone}` : ''}`} aria-label={idea.title}>
      <header className="history-head">
        <div className="history-title">
          <span className="icon-tile small" aria-hidden="true">
            {idea.source === 'generated' ? <Compass size={16} /> : <Lightbulb size={16} />}
          </span>
          <div>
            <h2>
              <Link to={`/ideas/${encodeURIComponent(idea.id)}`}>{idea.title}</Link>
            </h2>
            <p className="hint">
              {idea.source === 'generated' ? 'Generated by Discover' : 'Your own idea'} · Created {formatDay(idea.created_at)} ·{' '}
              {idea.latest_version} {idea.latest_version === 1 ? 'version' : 'versions'}
            </p>
          </div>
        </div>
        <Link className="btn ghost small" to={`/compare?a=${encodeURIComponent(idea.id)}`}>
          <GitCompareArrows size={14} />
          Compare<span className="visually-hidden"> {idea.title} with another idea</span>
        </Link>
      </header>
      {versions === null ? (
        <p className="field-error">The versions of this idea could not be loaded.</p>
      ) : versions.length === 0 ? (
        <p className="hint">No versions stored.</p>
      ) : (
        <VersionRows idea={idea} versions={versions} />
      )}
    </section>
  );
}

export function HistoryPage() {
  usePageTitle('History');
  const id = useId();
  const history = useLoad('history', loadHistory);
  const [query, setQuery] = useState('');
  const [verdict, setVerdict] = useState('');
  const [source, setSource] = useState('');

  const all = history.data ?? [];
  const shown = all.filter(({ idea }) => {
    if (query.trim() && !idea.title.toLowerCase().includes(query.trim().toLowerCase())) return false;
    if (verdict && verdictOf(idea) !== verdict) return false;
    if (source && idea.source !== source) return false;
    return true;
  });
  const filtered = query.trim() !== '' || verdict !== '' || source !== '';

  return (
    <>
      <PageHeader title="History" lead="Every idea you validated or kept from Discover, with its versions and verdicts.">
        <Link className="btn primary" to="/validate">
          <ClipboardCheck size={16} />
          Validate an idea
        </Link>
      </PageHeader>
      {history.status === 'loading' && <Loading label="Loading your ideas" lines={4} />}
      {history.status === 'error' && <ErrorMessage message={history.error} onRetry={history.reload} />}
      {history.status === 'ready' && all.length === 0 && (
        <Empty title="No ideas yet." icon={<Lightbulb size={22} />}>
          <p>Validate an idea of your own, or let the agents propose some that fit your profile.</p>
          <div className="actions">
            <Link className="btn" to="/discover">
              <Compass size={16} />
              Discover ideas
            </Link>
            <Link className="btn primary" to="/validate">
              <ClipboardCheck size={16} />
              Validate your own
            </Link>
          </div>
        </Empty>
      )}
      {history.status === 'ready' && all.length > 0 && (
        <>
          <Stats items={all} />
          <div className="toolbar" role="search">
            <div className="search">
              <Search size={16} aria-hidden="true" />
              <label htmlFor={`${id}-query`} className="visually-hidden">
                Search ideas
              </label>
              <input
                id={`${id}-query`}
                type="search"
                placeholder="Search ideas"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
              />
            </div>
            <div className="field-inline">
              <label htmlFor={`${id}-verdict`}>Verdict</label>
              <select id={`${id}-verdict`} value={verdict} onChange={(event) => setVerdict(event.target.value)}>
                {VERDICT_FILTERS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </div>
            <div className="field-inline">
              <label htmlFor={`${id}-source`}>Source</label>
              <select id={`${id}-source`} value={source} onChange={(event) => setSource(event.target.value)}>
                {SOURCE_FILTERS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </div>
            <span className="toolbar-count" aria-live="polite">
              {shown.length} of {all.length}
            </span>
          </div>
          {shown.length === 0 ? (
            <Empty title="No idea matches these filters." icon={<SearchX size={22} />}>
              <button
                type="button"
                onClick={() => {
                  setQuery('');
                  setVerdict('');
                  setSource('');
                }}
              >
                Clear the filters
              </button>
            </Empty>
          ) : (
            <div className="history-list">
              {shown.map((item) => (
                <IdeaCard key={item.idea.id} {...item} />
              ))}
            </div>
          )}
          {filtered && shown.length > 0 && <p className="hint">Filters apply to the latest verdict of each idea.</p>}
        </>
      )}
    </>
  );
}
