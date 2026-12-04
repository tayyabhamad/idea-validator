import { CircleAlert, Info, MessageCircleQuestion, Send } from 'lucide-react';
import { useId, useState } from 'react';
import type { FormEvent } from 'react';

import type { Question } from '../api';

interface QuestionsFormProps {
  questions: Question[];
  busy?: boolean;
  error?: string | null;
  onSubmit: (answers: Record<string, string>) => void;
}

const MAX_ANSWER = 1000;

/** Clarifying questions from the run. Each one says why it is asked. */
export function QuestionsForm({ questions, busy = false, error, onSubmit }: QuestionsFormProps) {
  const baseId = useId();
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [showErrors, setShowErrors] = useState(false);
  const missing = questions.filter((question) => !(answers[question.id] ?? '').trim());

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (missing.length > 0) {
      setShowErrors(true);
      const first = missing[0];
      if (first) document.getElementById(`${baseId}-${first.id}`)?.focus();
      return;
    }
    onSubmit(Object.fromEntries(questions.map((question) => [question.id, (answers[question.id] ?? '').trim()])));
  }

  return (
    <form className="panel questions" onSubmit={submit} noValidate aria-labelledby={`${baseId}-title`}>
      <div className="card-title">
        <span className="icon-tile tone-warn" aria-hidden="true">
          <MessageCircleQuestion size={18} />
        </span>
        <div>
          <h3 id={`${baseId}-title`}>Questions before scoring</h3>
          <p className="hint">The run is paused. It only asks when an answer would change a gate or a score.</p>
        </div>
      </div>
      {questions.map((question, index) => {
        const inputId = `${baseId}-${question.id}`;
        const invalid = showErrors && !(answers[question.id] ?? '').trim();
        return (
          <div className="field question" key={question.id}>
            <span className="eyebrow">
              Question {index + 1} of {questions.length}
            </span>
            <label htmlFor={inputId}>{question.text}</label>
            {question.why && (
              <p className="why" id={`${inputId}-why`}>
                <Info size={14} aria-hidden="true" />
                <span>Why this is asked: {question.why}</span>
              </p>
            )}
            <textarea
              id={inputId}
              rows={2}
              maxLength={MAX_ANSWER}
              placeholder="Your answer"
              value={answers[question.id] ?? ''}
              onChange={(event) => setAnswers({ ...answers, [question.id]: event.target.value })}
              aria-describedby={[question.why ? `${inputId}-why` : '', invalid ? `${inputId}-error` : ''].join(' ').trim() || undefined}
              aria-invalid={invalid || undefined}
              required
            />
            {invalid && (
              <p className="field-error" id={`${inputId}-error`}>
                Answer this question to continue.
              </p>
            )}
          </div>
        );
      })}
      {error && (
        <p className="field-error" role="alert">
          <CircleAlert size={16} />
          {error}
        </p>
      )}
      <div className="actions">
        <button type="submit" className="primary" disabled={busy}>
          <Send size={16} />
          {busy ? 'Sending…' : 'Send answers'}
        </button>
      </div>
    </form>
  );
}
