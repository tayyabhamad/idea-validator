import { ArrowRight, Compass, Lightbulb, Plus, Search, Shuffle, Swords, Trophy } from 'lucide-react';
import { useId, useState } from 'react';
import type { FormEvent } from 'react';
import { Link, useSearchParams } from 'react-router';

import { errorMessage, readDiscoverResult, startDiscover } from '../api';
import type { DiscoverIdea } from '../api';
import { StabilityBadge, VerdictBadge } from '../components/Badges';
import { PageHeader } from '../components/PageHeader';
import { RunSession } from '../components/RunSession';
import { Empty } from '../components/States';
import { usePageTitle } from '../hooks/usePageTitle';
import { stripEvidenceRefs } from '../lib/ideaText';
import { formatNumber, verdictLook } from '../lib/labels';

const MAX_WISH = 300;

/** Fields a wish can be set to with one click. Surprise me leaves the wish empty. */
const FIELDS = [
  'Small businesses',
  'Students and teachers',
  'Health and fitness',
  'Personal finance',
  'Creators and media',
  'Music and audio',
  'Games and puzzles',
  'Travel, food and maps',
  'Privacy and security',
  'Hardware and IoT',
  'Climate and energy',
  'Developer tools',
  'Customer support',
];

const STAGES = [
  {
    icon: Search,
    title: 'Find niches',
    text: 'Matches your skills and interests with niches that have real complaints. With mixing on, it adds a few niches from other fields.',
  },
  { icon: Lightbulb, title: 'Propose ideas', text: 'Drafts ideas for the gaps it finds, in up to three rounds.' },
  { icon: Swords, title: 'Argue against them', text: 'A skeptic objects; ideas with a fatal, backed objection are dropped.' },
  { icon: Trophy, title: 'Validate and rank', text: 'Every survivor gets a full verdict card, then they are ranked.' },
];

function IdeaCard({ idea }: { idea: DiscoverIdea }) {
  const look = verdictLook(idea.verdict);
  const href = `/ideas/${encodeURIComponent(idea.idea_id)}`;
  const scored = idea.verdict !== 'INSUFFICIENT_EVIDENCE' && idea.score !== null;
  const pitch = stripEvidenceRefs(idea.pitch).trim();
  const reason = stripEvidenceRefs(idea.reason).trim();
  return (
    <li className={`idea-card tone-${look.tone}`}>
      <div className="idea-card-top">
        <span className="rank" aria-label={`Rank ${idea.rank}`}>
          #{idea.rank}
        </span>
        <p className="badges">
          <VerdictBadge verdict={idea.verdict} />
          {scored && <StabilityBadge stability={idea.stability} />}
        </p>
        {scored && idea.score !== null && (
          <span className="score-chip">
            <strong>{formatNumber(idea.score)}</strong> of 100
          </span>
        )}
      </div>
      <h3>
        <Link to={href}>{idea.title}</Link>
      </h3>
      {pitch && <p className="pitch">{pitch}</p>}
      {reason && (
        <div className="why-box">
          <p className="eyebrow">Why this verdict</p>
          <p className="reason">{reason}</p>
        </div>
      )}
      <div className="idea-card-actions">
        <Link className="btn soft small" to={href} aria-label={`Open the verdict card for ${idea.title}`}>
          Open verdict card
          <ArrowRight size={14} />
        </Link>
      </div>
    </li>
  );
}

function Results({ ideas }: { ideas: DiscoverIdea[] }) {
  if (ideas.length === 0) {
    return (
      <Empty title="No idea survived." icon={<Compass size={22} />}>
        <p>Every idea was dropped by the critic or had too little evidence. Try another wish, or widen the interests in your profile.</p>
      </Empty>
    );
  }
  return (
    <ol className="idea-grid">
      {ideas.map((idea) => (
        <IdeaCard key={idea.idea_id} idea={idea} />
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
  const [explore, setExplore] = useState(true);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [results, setResults] = useState<{ runId: string; ideas: DiscoverIdea[] } | null>(null);
  const ideas = results && results.runId === runId ? results.ideas : null;

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setStarting(true);
    setError(null);
    try {
      const { run_id } = await startDiscover(wish, explore);
      setParams({ run: run_id });
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setStarting(false);
    }
  }

  return (
    <>
      <PageHeader
        title="Discover ideas"
        lead="Agents propose ideas that fit your profile, argue against them, validate the survivors and rank what is left."
      >
        {runId && (
          <button type="button" onClick={() => setParams({})}>
            <Plus size={16} />
            New search
          </button>
        )}
      </PageHeader>

      {!runId && (
        <div className="split">
          <form className="panel form discover-form" onSubmit={(event) => void submit(event)}>
            <div className="field">
              <label htmlFor={`${id}-wish`}>Wish or niche (optional)</label>
              <p className="hint" id={`${id}-wish-hint`}>
                For example “tools for teaching assistants”. Leave it empty to go by your profile alone.
              </p>
              <div className="search big-search">
                <Search size={18} aria-hidden="true" />
                <input
                  id={`${id}-wish`}
                  type="text"
                  maxLength={MAX_WISH}
                  placeholder="What would you like to build for?"
                  value={wish}
                  onChange={(event) => setWish(event.target.value)}
                  aria-describedby={`${id}-wish-hint`}
                />
              </div>
            </div>
            <div className="field-picker">
              <p className="hint" id={`${id}-fields`}>
                Pick a field or type your own
              </p>
              <div className="suggestions" role="group" aria-labelledby={`${id}-fields`}>
                <button type="button" className="chip-btn chip-surprise" aria-pressed={wish.trim() === ''} onClick={() => setWish('')}>
                  <Shuffle size={14} aria-hidden="true" />
                  Surprise me
                </button>
                {FIELDS.map((field) => (
                  <button key={field} type="button" className="chip-btn" aria-pressed={wish === field} onClick={() => setWish(field)}>
                    {field}
                  </button>
                ))}
              </div>
            </div>
            <div className="switch-field">
              <label className="switch">
                <input
                  type="checkbox"
                  role="switch"
                  checked={explore}
                  onChange={(event) => setExplore(event.target.checked)}
                  aria-describedby={`${id}-explore-hint`}
                />
                <span className="switch-track" aria-hidden="true">
                  <span className="switch-thumb" />
                </span>
                <span className="switch-label">Mix in fields outside my interests</span>
              </label>
              <p className="hint" id={`${id}-explore-hint`}>
                Adds a few unrelated niches so the ideas are more varied.
              </p>
            </div>
            {error && (
              <p className="field-error" role="alert">
                {error}
              </p>
            )}
            <div className="actions">
              <p className="hint actions-note">A search takes a few minutes and costs a few cents.</p>
              <button type="submit" className="primary" disabled={starting}>
                <Compass size={16} />
                {starting ? 'Starting…' : 'Find ideas'}
              </button>
            </div>
          </form>
          <aside className="panel how" aria-label="How Discover works">
            <h2 className="sub-heading">How Discover works</h2>
            <ol className="how-steps">
              {STAGES.map(({ icon: Icon, title, text }) => (
                <li key={title}>
                  <span className="icon-tile small" aria-hidden="true">
                    <Icon size={16} />
                  </span>
                  <div>
                    <p className="how-title">{title}</p>
                    <p className="hint">{text}</p>
                  </div>
                </li>
              ))}
            </ol>
          </aside>
        </div>
      )}

      {runId && (
        <>
          {!ideas && (
            <RunSession
              key={runId}
              runId={runId}
              kind="discover"
              onDone={(status) => setResults({ runId, ideas: readDiscoverResult(status.result) })}
              onDismiss={() => setParams({})}
            />
          )}
          {ideas && (
            <section className="results" aria-labelledby={`${id}-results`}>
              <div className="panel-head">
                <h2 id={`${id}-results`}>Ranked ideas</h2>
                <span className="hint">
                  {ideas.length} {ideas.length === 1 ? 'idea' : 'ideas'} survived the critic
                </span>
              </div>
              <Results ideas={ideas} />
            </section>
          )}
        </>
      )}
    </>
  );
}
