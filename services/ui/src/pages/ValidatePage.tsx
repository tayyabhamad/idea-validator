import { useId, useState } from 'react';
import type { FormEvent } from 'react';
import { useSearchParams } from 'react-router';

import { errorMessage, readVerdictResult, startValidate } from '../api';
import type { VerdictResult } from '../api';
import { RunSession } from '../components/RunSession';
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
      <h1>Validate your idea</h1>
      <p className="lead">
        Describe an idea. It is checked against evidence, scored on six dimensions, and the verdict engine decides.
      </p>

      {!runId && (
        <form className="panel form" onSubmit={(event) => void submit(event)} noValidate>
          <div className="field">
            <label htmlFor={`${id}-title`}>Title</label>
            <input
              id={`${id}-title`}
              type="text"
              maxLength={TITLE_MAX}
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
              Who it is for, what problem it solves and the core features. {TEXT_MIN} to {TEXT_MAX.toLocaleString('en-US')}{' '}
              characters.
            </p>
            <textarea
              id={`${id}-text`}
              rows={8}
              value={text}
              onChange={(event) => setText(event.target.value)}
              aria-invalid={submitted && errors.text ? true : undefined}
              aria-describedby={`${id}-text-hint ${id}-text-count${submitted && errors.text ? ` ${id}-text-error` : ''}`}
              required
            />
            <p className={`hint count${length > TEXT_MAX ? ' count-over' : ''}`} id={`${id}-text-count`}>
              {length.toLocaleString('en-US')} of {TEXT_MAX.toLocaleString('en-US')} characters
            </p>
            {submitted && errors.text && (
              <p className="field-error" id={`${id}-text-error`}>
                {errors.text}
              </p>
            )}
          </div>
          {error && (
            <p className="field-error" role="alert">
              {error}
            </p>
          )}
          <div className="actions">
            <button type="submit" className="primary" disabled={starting}>
              {starting ? 'Starting…' : 'Validate'}
            </button>
          </div>
        </form>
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
            <button type="button" onClick={() => setParams({})}>
              Validate another idea
            </button>
          </div>
        </>
      )}
    </>
  );
}
