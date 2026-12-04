import { useEffect, useId, useRef } from 'react';

import type { RunStatus } from '../api';
import type { Connection, LiveEvent } from '../hooks/useRun';
import { formatInt, formatTime, formatUsd } from '../lib/labels';
import { describeEvent, EVENT_LABELS } from '../lib/runSummary';
import type { RunSummary } from '../lib/runSummary';
import { RUN_KIND_LABELS, RUN_STATUS_LABELS, workflowSteps } from '../lib/workflows';

interface RunPanelProps {
  /** The run kind to show before the status has loaded. */
  kind: string;
  status: RunStatus | null;
  summary: RunSummary;
  events: LiveEvent[];
  dropped?: number;
  connection: Connection;
  error?: string | null;
  onReconnect?: () => void;
}

const CONNECTION_LABELS: Record<Connection, string> = {
  connecting: 'Connecting to the live stream',
  live: 'Live',
  reconnecting: 'Reconnecting',
  closed: 'Stream closed',
  lost: 'Stream lost',
};

function withCap(value: string, cap: number | undefined, format: (cap: number) => string): string {
  return cap !== undefined && cap > 0 ? `${value} of ${format(cap)}` : value;
}

/** The live view of one run: state, running agent, each tool and model call, and the spend. */
export function RunPanel({ kind, status, summary, events, dropped = 0, connection, error, onReconnect }: RunPanelProps) {
  const headingId = useId();
  const listRef = useRef<HTMLOListElement>(null);
  const pinned = useRef(true);
  const runKind = status?.kind || kind;
  const steps = workflowSteps(runKind);
  const runStatus = status?.status ?? 'queued';
  const visible = events.filter((event) => event.type !== 'spend');

  // Remember the furthest workflow step reached, so a waiting state keeps the progress shown.
  let reached = -1;
  for (const event of events) {
    if (event.type !== 'state') continue;
    const index = steps.findIndex((step) => step.state === (typeof event.data.state === 'string' ? event.data.state : event.message));
    if (index !== -1) reached = index;
  }
  if (reached === -1) reached = steps.findIndex((step) => step.state === summary.state);
  if (runStatus === 'done' && steps.length > 0) reached = steps.length - 1;

  useEffect(() => {
    const list = listRef.current;
    if (list && pinned.current) list.scrollTop = list.scrollHeight;
  }, [visible.length]);

  const spend = summary.spend;
  return (
    <section className="panel run-panel" aria-labelledby={headingId}>
      <header className="panel-head">
        <h2 id={headingId}>Live run: {RUN_KIND_LABELS[runKind] ?? runKind}</h2>
        <p className="run-status" role="status">
          <span className={`pill pill-${runStatus}`}>{RUN_STATUS_LABELS[runStatus] ?? runStatus}</span>
          {summary.state && <span className="run-state">State: {summary.state}</span>}
        </p>
      </header>

      {steps.length > 0 && (
        <ol className="steps" aria-label="Workflow steps">
          {steps.map((step, index) => {
            const phase = index < reached || runStatus === 'done' ? 'done' : index === reached ? 'current' : 'todo';
            return (
              <li key={step.state} className={`step step-${phase}`} aria-current={phase === 'current' ? 'step' : undefined} title={step.hint}>
                <span aria-hidden="true">{phase === 'done' ? '✓' : phase === 'current' ? '▶' : '○'}</span> {step.label}
                <span className="visually-hidden">
                  {phase === 'done' ? ' (done)' : phase === 'current' ? ' (current)' : ' (not started)'}
                </span>
              </li>
            );
          })}
        </ol>
      )}

      <dl className="facts run-facts">
        <div>
          <dt>Running agent</dt>
          <dd>{summary.activeAgents.length > 0 ? summary.activeAgents.join(', ') : 'None'}</dd>
        </div>
        <div>
          <dt>Tokens</dt>
          <dd>{spend ? withCap(formatInt(spend.tokens), spend.caps.tokens, formatInt) : '—'}</dd>
        </div>
        <div>
          <dt>Pages</dt>
          <dd>{spend ? withCap(formatInt(spend.pages), spend.caps.pages, formatInt) : '—'}</dd>
        </div>
        <div>
          <dt>Cost</dt>
          <dd>{spend ? withCap(formatUsd(spend.cost_usd), spend.caps.cost_usd, formatUsd) : '—'}</dd>
        </div>
        <div>
          <dt>Calls</dt>
          <dd>
            {summary.toolCalls} tool, {summary.modelCalls} model
          </dd>
        </div>
      </dl>

      <div className="run-log-head">
        <h3>Activity</h3>
        <p className={`connection connection-${connection}`}>
          {CONNECTION_LABELS[connection]}
          {connection === 'lost' && onReconnect && (
            <>
              {' '}
              <button type="button" className="link" onClick={onReconnect}>
                Reconnect
              </button>
            </>
          )}
        </p>
      </div>
      {error && (
        <p className="field-error" role="alert">
          {error}
        </p>
      )}
      {status?.status === 'failed' && (
        <p className="field-error" role="alert">
          The run failed{status.error ? `: ${status.error}` : '.'}
        </p>
      )}
      {dropped > 0 && <p className="hint">Showing the latest {visible.length} events. {dropped} earlier ones are hidden.</p>}
      {visible.length === 0 ? (
        <p className="hint">{connection === 'closed' ? 'This run reported no activity.' : 'Waiting for the first event…'}</p>
      ) : (
        <ol
          className="events"
          ref={listRef}
          aria-label="Run activity"
          tabIndex={0}
          onScroll={(event) => {
            const list = event.currentTarget;
            pinned.current = list.scrollHeight - list.scrollTop - list.clientHeight < 24;
          }}
        >
          {visible.map((event) => (
            <li key={event.key} className={`event event-${event.type}`}>
              <time className="event-time">{formatTime(event.ts)}</time>
              <span className="event-type">{EVENT_LABELS[event.type] ?? event.type}</span>
              <span className="event-agent">{event.agent}</span>
              <span className="event-text">{describeEvent(event)}</span>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
