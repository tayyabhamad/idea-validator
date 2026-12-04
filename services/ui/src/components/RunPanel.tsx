import {
  Activity,
  Check,
  ChevronRight,
  CircleAlert,
  CircleCheck,
  CirclePause,
  Clock,
  Coins,
  Gauge,
  Hand,
  Info,
  LoaderCircle,
  MessageCircleQuestion,
  Wrench,
} from 'lucide-react';
import type { LucideIcon } from 'lucide-react';
import { useEffect, useId, useMemo, useRef } from 'react';

import type { RunStatus } from '../api';
import { useNow } from '../hooks/useNow';
import type { Connection, LiveEvent } from '../hooks/useRun';
import { buildActivity } from '../lib/activity';
import type { ActivityItem } from '../lib/activity';
import { formatClock, formatDuration, formatInt, formatPercent, formatTime, formatUsd } from '../lib/labels';
import { describeEvent, EVENT_LABELS } from '../lib/runSummary';
import type { RunSummary, Spend } from '../lib/runSummary';
import { findStep, RUN_KIND_LABELS, RUN_KIND_TITLES, RUN_STATUS_LABELS, workflowSteps } from '../lib/workflows';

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
  connecting: 'Connecting',
  live: 'Live',
  reconnecting: 'Reconnecting',
  closed: 'Stream closed',
  lost: 'Stream lost',
};

const STATUS_TONES: Record<string, string> = {
  queued: 'neutral',
  running: 'brand',
  waiting_answer: 'warn',
  waiting_approval: 'warn',
  done: 'good',
  failed: 'bad',
};

function withCap(value: string, cap: number | undefined, format: (cap: number) => string): string {
  return cap !== undefined && cap > 0 ? `${value} of ${format(cap)}` : value;
}

function time(value: string | null | undefined): number | null {
  if (!value) return null;
  const ms = new Date(value).getTime();
  return Number.isFinite(ms) ? ms : null;
}

/** The largest share of any cap the run has used, and which cap it is. */
function budgetUse(spend: Spend | null): { share: number; name: string } | null {
  if (!spend) return null;
  const used: [string, number, number | undefined][] = [
    ['cost', spend.cost_usd, spend.caps.cost_usd],
    ['tokens', spend.tokens, spend.caps.tokens],
    ['pages', spend.pages, spend.caps.pages],
  ];
  let best: { share: number; name: string } | null = null;
  for (const [name, value, cap] of used) {
    if (cap === undefined || cap <= 0) continue;
    const share = value / cap;
    if (!best || share > best.share) best = { share, name };
  }
  return best;
}

function Meter({
  icon: Icon,
  label,
  value,
  note,
  share,
}: {
  icon: LucideIcon;
  label: string;
  value: string;
  note?: string;
  share?: number;
}) {
  const tone = share === undefined ? '' : share >= 0.9 ? ' tone-bad' : share >= 0.7 ? ' tone-warn' : '';
  return (
    <div className={`meter${tone}`}>
      <span className="meter-label">
        <Icon size={14} />
        {label}
      </span>
      <span className="meter-value">{value}</span>
      {share !== undefined && (
        <span className="meter-track" aria-hidden="true">
          <span className="meter-fill" style={{ width: `${Math.min(100, Math.max(2, share * 100))}%` }} />
        </span>
      )}
      {note && <span className="meter-note">{note}</span>}
    </div>
  );
}

const ITEM_ICONS: Record<ActivityItem['kind'], LucideIcon> = {
  stage: Activity,
  step: ChevronRight,
  calls: Wrench,
  note: Info,
  question: MessageCircleQuestion,
  approval: Hand,
  result: CircleCheck,
  error: CircleAlert,
};

function FeedItem({ item }: { item: ActivityItem }) {
  const running = item.status === 'running';
  const Icon = running ? LoaderCircle : item.status === 'done' && item.kind === 'stage' ? Check : ITEM_ICONS[item.kind];
  return (
    <li className={`feed-item feed-${item.kind}${running ? ' is-running' : ''}`}>
      <span className="feed-icon" aria-hidden="true">
        <Icon
          size={item.kind === 'stage' || item.kind === 'result' || item.kind === 'error' ? 16 : 14}
          className={running ? 'spin' : undefined}
        />
      </span>
      <div className="feed-text">
        <p className="feed-title">
          {item.title}
          {running && <span className="visually-hidden"> (in progress)</span>}
        </p>
        {item.detail && <p className="feed-detail">{item.detail}</p>}
      </div>
      {item.durationMs !== null && item.durationMs > 0 && <span className="feed-time">{formatDuration(item.durationMs)}</span>}
    </li>
  );
}

/** The live view of one run: the stage it is in, what it is doing in plain words, and what it costs. */
export function RunPanel({ kind, status, summary, events, dropped = 0, connection, error, onReconnect }: RunPanelProps) {
  const headingId = useId();
  const feedRef = useRef<HTMLOListElement>(null);
  const stepperRef = useRef<HTMLOListElement>(null);
  const pinned = useRef(true);
  const runKind = status?.kind || kind;
  const steps = workflowSteps(runKind);
  const runStatus = status?.status ?? 'queued';
  const over = runStatus === 'done' || runStatus === 'failed';
  const visible = events.filter((event) => event.type !== 'spend');
  const activity = useMemo(() => buildActivity(events, runKind, over), [events, runKind, over]);

  // Remember the furthest workflow step reached, so a waiting state keeps the progress shown.
  let reached = -1;
  for (const event of events) {
    if (event.type !== 'state') continue;
    const index = steps.findIndex((step) => step.state === (typeof event.data.state === 'string' ? event.data.state : event.message));
    if (index !== -1) reached = index;
  }
  if (reached === -1) reached = steps.findIndex((step) => step.state === summary.state);
  if (runStatus === 'done' && steps.length > 0) reached = steps.length - 1;

  const current = findStep(summary.state, runKind);
  const stage = runStatus === 'done' ? 'Finished' : runStatus === 'failed' ? 'Stopped' : (current?.activity ?? 'Starting');

  // Time: from the first event to the last one, or to now while the run goes on.
  const now = useNow(!over && visible.length > 0);
  const first = time(events[0]?.ts);
  const last = time(events.at(-1)?.ts);
  const end = over ? last : Math.max(now, last ?? 0);
  const elapsed = first !== null && end !== null ? end - first : 0;

  const spend = summary.spend;
  const budget = budgetUse(spend);
  const costCap = spend?.caps.cost_usd;

  useEffect(() => {
    const list = feedRef.current;
    if (list && pinned.current) list.scrollTop = list.scrollHeight;
  }, [activity.length]);

  // On a narrow screen the stepper scrolls sideways: keep the current step in view.
  useEffect(() => {
    const list = stepperRef.current;
    const step = list?.querySelector<HTMLElement>('[aria-current="step"]');
    if (!list || !step || list.scrollWidth <= list.clientWidth) return;
    list.scrollLeft = step.offsetLeft - (list.clientWidth - step.offsetWidth) / 2;
  }, [reached]);

  return (
    <section className={`panel run-panel run-${runStatus}`} aria-labelledby={headingId}>
      <header className="run-head">
        <div className="card-title">
          <span className={`icon-tile tone-${STATUS_TONES[runStatus] ?? 'brand'}`} aria-hidden="true">
            {runStatus === 'done' ? (
              <CircleCheck size={18} />
            ) : runStatus === 'failed' ? (
              <CircleAlert size={18} />
            ) : runStatus.startsWith('waiting') ? (
              <CirclePause size={18} />
            ) : (
              <LoaderCircle size={18} className="spin" />
            )}
          </span>
          <div>
            <h2 id={headingId}>{RUN_KIND_TITLES[runKind] ?? `${RUN_KIND_LABELS[runKind] ?? runKind} run`}</h2>
            <p className="run-status" role="status">
              <span className={`pill tone-${STATUS_TONES[runStatus] ?? 'neutral'}`}>{RUN_STATUS_LABELS[runStatus] ?? runStatus}</span>
              <span className="run-stage">{stage}</span>
            </p>
          </div>
        </div>
        <p className={`connection connection-${connection}`}>
          <span className="connection-dot" aria-hidden="true" />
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
      </header>

      {steps.length > 0 && (
        <ol className="stepper" ref={stepperRef} aria-label="Workflow steps">
          {steps.map((step, index) => {
            const phase = index < reached || runStatus === 'done' ? 'done' : index === reached ? 'current' : 'todo';
            return (
              <li
                key={step.state}
                className={`step step-${phase}`}
                aria-current={phase === 'current' ? 'step' : undefined}
                title={step.hint}
              >
                <span className="step-dot" aria-hidden="true">
                  {phase === 'done' ? <Check size={12} strokeWidth={3} /> : index + 1}
                </span>
                {step.label}
                <span className="visually-hidden">
                  {phase === 'done' ? ' (done)' : phase === 'current' ? ' (current)' : ' (not started)'}
                </span>
              </li>
            );
          })}
        </ol>
      )}

      <div className="meters">
        <Meter icon={Clock} label="Time" value={formatClock(elapsed)} note={over ? 'Total' : 'Elapsed'} />
        <Meter
          icon={Coins}
          label="Cost"
          value={spend ? formatUsd(spend.cost_usd) : '$0.00'}
          note={costCap ? `of ${formatUsd(costCap)} cap` : 'Hosted model calls'}
          share={spend && costCap ? spend.cost_usd / costCap : undefined}
        />
        <Meter
          icon={Gauge}
          label="Budget used"
          value={budget ? formatPercent(budget.share) : '—'}
          note={budget ? `Highest: ${budget.name}` : 'No spend reported yet'}
          share={budget?.share}
        />
      </div>

      {error && (
        <p className="field-error" role="alert">
          <CircleAlert size={16} />
          {error}
        </p>
      )}
      {status?.status === 'failed' && (
        <p className="field-error" role="alert">
          <CircleAlert size={16} />
          The run failed{status.error ? `: ${status.error}` : '.'}
        </p>
      )}

      <div className="feed-wrap">
        <h3 className="sub-heading">Activity</h3>
        {activity.length === 0 ? (
          <p className="hint feed-empty">
            {connection === 'closed' ? (
              'This run reported no activity.'
            ) : (
              <>
                <LoaderCircle size={14} className="spin" aria-hidden="true" /> Waiting for the first update…
              </>
            )}
          </p>
        ) : (
          <ol
            className="feed"
            ref={feedRef}
            aria-label="Run activity"
            tabIndex={0}
            onScroll={(event) => {
              const list = event.currentTarget;
              pinned.current = list.scrollHeight - list.scrollTop - list.clientHeight < 24;
            }}
          >
            {activity.map((item) => (
              <FeedItem key={item.key} item={item} />
            ))}
          </ol>
        )}
      </div>

      <details className="disclosure tech">
        <summary>
          <ChevronRight size={14} className="chevron" aria-hidden="true" />
          Technical details
          <span className="count">{visible.length}</span>
        </summary>
        <div className="disclosure-body">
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
            <div>
              <dt>State</dt>
              <dd className="mono">{summary.state || '—'}</dd>
            </div>
          </dl>
          {dropped > 0 && (
            <p className="hint">
              Showing the latest {visible.length} events. {dropped} earlier ones are hidden.
            </p>
          )}
          {visible.length > 0 && (
            <ol className="event-log" aria-label="Event log">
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
        </div>
      </details>
    </section>
  );
}
