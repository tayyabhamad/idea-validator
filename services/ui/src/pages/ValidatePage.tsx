import { ArrowRight, CircleAlert, FileSearch, ListChecks, Plus, Scale, Sparkles } from 'lucide-react';
import type { LucideIcon } from 'lucide-react';
import { useId, useState } from 'react';
import type { FormEvent } from 'react';
import { Link, useSearchParams } from 'react-router';

import { errorMessage, readVerdictResult, startValidate } from '../api';
import type { VerdictResult } from '../api';
import { RunSession } from '../components/RunSession';
import { PageHeader } from '../components/PageHeader';
import { ErrorMessage } from '../components/States';
import { VerdictWorkspace } from '../components/VerdictWorkspace';
import { usePageTitle } from '../hooks/usePageTitle';

export const TEXT_MIN = 20;
export const TEXT_MAX = 2000;
const TITLE_MAX = 120;

export function validateIdea(title: string, text: string): { title: string | null; text: string | null } {
  const length = text.trim().length;
  return {
    title: title.trim() ? null : 'Give the idea a short title.',
    text:
      length < TEXT_MIN
        ? `Describe the idea in at least ${TEXT_MIN} characters (${length} so far).`
        : length > TEXT_MAX
          ? `Keep the description under ${TEXT_MAX.toLocaleString('en-US')} characters (${length.toLocaleString('en-US')} now).`
          : null,
  };
}

const EXAMPLE = {
  title: 'Office hours queue for course staff',
  text: 'A shared queue for course office hours. Students join from their phone and pick a topic. Teaching assistants see the questions grouped by topic, answer one topic at a time, and the queue shows each student their place in line.',
};

const STEPS: { icon: LucideIcon; title: string; text: string }[] = [
  { icon: FileSearch, title: 'Evidence', text: 'Products, launches and complaints from Hacker News, GitHub and Y Combinator.' },
  {
    icon: ListChecks,
    title: 'Six dimensions',
    text: 'Demand, competition, differentiation, feasibility, risk and learning value, each scored 0 to 5 with its sources.',
  },
  {
    icon: Scale,
    title: 'Rules decide',
    text: 'Four gates and a weighted score give GO, PIVOT or NO-GO. With too little evidence, no verdict is guessed.',
  },
  { icon: Sparkles, title: 'What would make it GO', text: 'Concrete changes you can apply as a new version of the idea.' },
];

function HowItWorks() {
  return (
    <aside className="panel how" aria-label="How validation works">
      <h2 className="sub-heading">How it works</h2>
      <ol className="how-steps">
        {STEPS.map(({ icon: Icon, title, text }) => (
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
      <p className="hint">
        A run takes about a minute. Check your <Link to="/profile">profile</Link> first: it sets the hours and the weights.
      </p>
    </aside>
  );
}

export function ValidatePage() {
  usePageTitle('Validate');
  const id = useId();
  const [params, setParams] = useSearchParams();
  const runId = params.get('run');
  const ideaId = params.get('idea');
  const [title, setTitle] = useState('');
  const [text, setText] = useState('');
  const [submitted, setSubmitted] = useState(false);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [outcome, setOutcome] = useState<{ runId: string; result: VerdictResult | null } | null>(null);
  const result = outcome && outcome.runId === runId ? outcome : null;

  const errors = validateIdea(title, text);
  const length = text.trim().length;

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSubmitted(true);
    if (errors.title) return document.getElementById(`${id}-title`)?.focus();
    if (errors.text) return document.getElementById(`${id}-text`)?.focus();
    setStarting(true);
    setError(null);
    try {
      const started = await startValidate({ title: title.trim(), text: text.trim() });
      setParams({ run: started.run_id, idea: started.idea_id });
    } catch (failure) {
      setError(errorMessage(failure));
    } finally {
      setStarting(false);
    }
  }

  return (
    <>
      <PageHeader
        title="Validate your idea"
        lead="Describe an idea. It is checked against real evidence, scored on six dimensions, and a rule engine decides."
      >
        {runId && (
          <button type="button" onClick={() => setParams({})}>
            <Plus size={16} />
            New validation
          </button>
        )}
      </PageHeader>

      {!runId && (
        <div className="split">
          <form className="panel form" onSubmit={(event) => void submit(event)} noValidate>
            <div className="field">
              <label htmlFor={`${id}-title`}>Title</label>
              <input
                id={`${id}-title`}
                type="text"
                maxLength={TITLE_MAX}
                placeholder="A short name for the idea"
                value={title}
                onChange={(event) => setTitle(event.target.value)}
                aria-invalid={submitted && errors.title ? true : undefined}
                aria-describedby={submitted && errors.title ? `${id}-title-error` : undefined}
                required
              />
              {submitted && errors.title && (
                <p className="field-error" id={`${id}-title-error`}>
                  {errors.title}
                </p>
              )}
            </div>
            <div className="field">
              <label htmlFor={`${id}-text`}>The idea</label>
              <p className="hint" id={`${id}-text-hint`}>
                Who it is for, what problem it solves and the core features. {TEXT_MIN} to {TEXT_MAX.toLocaleString('en-US')} characters.
              </p>
              <textarea
                id={`${id}-text`}
                rows={9}
                placeholder="For example: a shared queue for office hours that groups student questions by topic…"
                value={text}
                onChange={(event) => setText(event.target.value)}
                aria-invalid={submitted && errors.text ? true : undefined}
                aria-describedby={`${id}-text-hint ${id}-text-count${submitted && errors.text ? ` ${id}-text-error` : ''}`}
                required
              />
              <div className="text-meta">
                <span className="meter-track text-progress" aria-hidden="true">
                  <span
                    className={`meter-fill${length > TEXT_MAX ? ' tone-bad' : length >= TEXT_MIN ? ' tone-good' : ''}`}
                    style={{ width: `${Math.min(100, (length / TEXT_MAX) * 100)}%` }}
                  />
                </span>
                <p className={`hint count${length > TEXT_MAX ? ' count-over' : ''}`} id={`${id}-text-count`}>
                  {length.toLocaleString('en-US')} of {TEXT_MAX.toLocaleString('en-US')} characters
                </p>
              </div>
              {submitted && errors.text && (
                <p className="field-error" id={`${id}-text-error`}>
                  {errors.text}
                </p>
              )}
            </div>
            {error && (
              <p className="field-error" role="alert">
                <CircleAlert size={16} />
                {error}
              </p>
            )}
            <div className="actions">
              <button
                type="button"
                className="ghost"
                onClick={() => {
                  setTitle(EXAMPLE.title);
                  setText(EXAMPLE.text);
                }}
              >
                <Sparkles size={16} />
                Use an example
              </button>
              <button type="submit" className="primary" disabled={starting}>
                {starting ? 'Starting…' : 'Validate'}
                {!starting && <ArrowRight size={16} />}
              </button>
            </div>
          </form>
          <HowItWorks />
        </div>
      )}

      {runId && !result && (
        <RunSession
          key={runId}
          runId={runId}
          kind="validate"
          onDone={(status) => setOutcome({ runId, result: readVerdictResult(status.result) })}
          onDismiss={() => setParams({})}
        />
      )}

      {runId && result && (
        <>
          {result.result ? (
            <VerdictWorkspace
              key={runId}
              ideaId={ideaId ?? result.result.idea_id}
              title={result.result.title || title.trim() || 'Your idea'}
              verdict={result.result.verdict}
              evidence={result.result.evidence}
            />
          ) : (
            <ErrorMessage message="The run finished, but its result holds no verdict." />
          )}
          <div className="actions">
            {result.result && (
              <Link className="btn ghost" to="/history">
                See all your ideas
              </Link>
            )}
            <button type="button" onClick={() => setParams({})}>
              <Plus size={16} />
              Validate another idea
            </button>
          </div>
        </>
      )}
    </>
  );
}
