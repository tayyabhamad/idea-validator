import { Activity, ArrowLeft, Search, SearchX } from 'lucide-react';
import { useId, useState } from 'react';
import { Link, useParams } from 'react-router';

import { getTrace } from '../api';
import type { TraceRecord } from '../api';
import { Dialog } from '../components/Dialog';
import { PageHeader } from '../components/PageHeader';
import { Empty, ErrorMessage, Loading } from '../components/States';
import { useLoad } from '../hooks/useLoad';
import { usePageTitle } from '../hooks/usePageTitle';
import { formatDuration, formatInt, formatTime, formatUsd } from '../lib/labels';

const KINDS = [
  { value: '', label: 'All kinds' },
  { value: 'tool_call', label: 'Tool calls' },
  { value: 'llm_call', label: 'Model calls' },
  { value: 'decision', label: 'Decisions' },
];

const KIND_TONES: Record<string, string> = { tool_call: 'brand', llm_call: 'warn', decision: 'good' };

function totalsOf(records: TraceRecord[]) {
  return records.reduce(
    (sum, record) => ({
      tokens: sum.tokens + record.tokens_in + record.tokens_out,
      cost: sum.cost + record.cost_usd,
      latency: sum.latency + record.latency_ms,
      hits: sum.hits + (record.cache_hit ? 1 : 0),
      errors: sum.errors + (record.error ? 1 : 0),
    }),
    { tokens: 0, cost: 0, latency: 0, hits: 0, errors: 0 },
  );
}

/** Wall-clock time from the first record to the last. Step latencies are not added up: steps run
 *  in parallel and a parent step's latency already holds its children's. */
function runTimeOf(records: TraceRecord[]): number | null {
  const times = records.map((record) => (record.ts ? Date.parse(record.ts) : Number.NaN)).filter(Number.isFinite);
  if (times.length < 2) return null;
  return Math.max(...times) - Math.min(...times);
}

function json(value: unknown): string {
  if (value === null || value === undefined) return '—';
  if (typeof value === 'string') return value;
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return 'This value cannot be shown.';
  }
}

function matches(record: TraceRecord, query: string): boolean {
  const needle = query.trim().toLowerCase();
  if (!needle) return true;
  return [record.agent, record.tool, record.model, record.error, String(record.step_id)].some((field) =>
    field?.toLowerCase().includes(needle),
  );
}

function StepDrawer({ record, onClose }: { record: TraceRecord; onClose: () => void }) {
  const facts = [
    { label: 'Kind', value: record.kind },
    { label: 'Tool or model', value: record.tool ?? record.model ?? '—' },
    { label: 'Tokens (in / out)', value: `${formatInt(record.tokens_in)} / ${formatInt(record.tokens_out)}` },
    { label: 'Cost', value: record.cost_usd ? formatUsd(record.cost_usd) : '—' },
    { label: 'Latency', value: `${formatInt(record.latency_ms)} ms` },
    { label: 'Retries', value: formatInt(record.retries) },
    { label: 'Cache hit', value: record.cache_hit ? 'Yes' : 'No' },
    { label: 'Parent step', value: record.parent_step === null ? '—' : String(record.parent_step) },
    { label: 'Time', value: record.ts ? formatTime(record.ts) : '—' },
  ];
  return (
    <Dialog
      variant="drawer"
      title={`Step ${record.step_id}: ${record.agent}`}
      onEscape={onClose}
      icon={
        <span className="icon-tile small" aria-hidden="true">
          <Activity size={16} />
        </span>
      }
    >
      <dl className="facts drawer-facts">
        {facts.map((fact) => (
          <div key={fact.label}>
            <dt>{fact.label}</dt>
            <dd>{fact.value}</dd>
          </div>
        ))}
      </dl>
      {record.error && (
        <p className="callout tone-bad" role="note">
          {record.error}
        </p>
      )}
      <section className="drawer-section">
        <h3 className="sub-heading">Input</h3>
        <pre className="code-block">{json(record.input)}</pre>
      </section>
      <section className="drawer-section">
        <h3 className="sub-heading">Output</h3>
        <pre className="code-block">{json(record.output)}</pre>
      </section>
    </Dialog>
  );
}

/** The trace records of one run, one row per agent step, tool call or model call. */
export function TracePage() {
  usePageTitle('Run trace');
  const id = useId();
  const { runId = '' } = useParams();
  const trace = useLoad(`trace:${runId}`, (signal) => getTrace(runId, signal));
  const [query, setQuery] = useState('');
  const [kind, setKind] = useState('');
  const [errorsOnly, setErrorsOnly] = useState(false);
  const [open, setOpen] = useState<number | null>(null);

  const records = trace.data ?? [];
  const shown = records.filter((record) => matches(record, query) && (!kind || record.kind === kind) && (!errorsOnly || record.error));
  const all = totalsOf(records);
  const runTime = runTimeOf(records);
  const totals = totalsOf(shown);
  const slowest = Math.max(1, ...records.map((record) => record.latency_ms));
  const selected = records.find((record) => record.step_id === open) ?? null;

  function clear() {
    setQuery('');
    setKind('');
    setErrorsOnly(false);
  }

  return (
    <>
      <PageHeader
        title="Run trace"
        eyebrow="Observability"
        lead={
          <>
            Run <code>{runId}</code>: every agent step, tool call and model call in order.
          </>
        }
      >
        <Link className="btn ghost" to="/history">
          <ArrowLeft size={16} />
          History
        </Link>
      </PageHeader>
      {trace.status === 'loading' && <Loading label="Loading the trace" lines={5} />}
      {trace.status === 'error' && <ErrorMessage message={trace.error} onRetry={trace.reload} />}
      {trace.status === 'ready' && records.length === 0 && (
        <Empty title="No trace records for this run." icon={<Activity size={22} />}>
          <p>Records appear once the run has taken its first step.</p>
        </Empty>
      )}
      {trace.status === 'ready' && records.length > 0 && (
        <>
          <dl className="stats" aria-label="Run totals">
            {[
              { label: 'Steps', value: formatInt(records.length) },
              { label: 'Tokens', value: formatInt(all.tokens) },
              { label: 'Cost', value: formatUsd(all.cost) },
              { label: 'Run time', value: runTime === null ? '—' : formatDuration(runTime) },
              { label: 'Cache hits', value: formatInt(all.hits) },
              { label: 'Errors', value: formatInt(all.errors), tone: all.errors > 0 ? 'bad' : undefined },
            ].map((tile) => (
              <div key={tile.label} className={`stat${tile.tone ? ` tone-${tile.tone}` : ''}`}>
                <dt className="stat-label">{tile.label}</dt>
                <dd className="stat-value">{tile.value}</dd>
              </div>
            ))}
          </dl>

          <div className="toolbar" role="search">
            <div className="search">
              <Search size={16} aria-hidden="true" />
              <label htmlFor={`${id}-query`} className="visually-hidden">
                Search steps
              </label>
              <input
                id={`${id}-query`}
                type="search"
                placeholder="Search agent, tool, model or error"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
              />
            </div>
            <div className="field-inline">
              <label htmlFor={`${id}-kind`}>Kind</label>
              <select id={`${id}-kind`} value={kind} onChange={(event) => setKind(event.target.value)}>
                {KINDS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </div>
            <label className="check">
              <input type="checkbox" checked={errorsOnly} onChange={(event) => setErrorsOnly(event.target.checked)} />
              Errors only
            </label>
            <span className="toolbar-count" aria-live="polite">
              {shown.length} of {records.length}
            </span>
          </div>

          {shown.length === 0 ? (
            <Empty title="No step matches these filters." icon={<SearchX size={22} />}>
              <button type="button" onClick={clear}>
                Clear the filters
              </button>
            </Empty>
          ) : (
            <div className="panel flush">
              <div className="table-scroll" tabIndex={0} role="region" aria-label="Trace records">
                <table className="table trace">
                  <thead>
                    <tr>
                      <th scope="col">Step</th>
                      <th scope="col">Agent</th>
                      <th scope="col">Kind</th>
                      <th scope="col">Tool or model</th>
                      <th scope="col" className="num">
                        Tokens (in / out)
                      </th>
                      <th scope="col" className="num">
                        Cost
                      </th>
                      <th scope="col">Latency</th>
                      <th scope="col">Cache hit</th>
                      <th scope="col">Error</th>
                    </tr>
                  </thead>
                  <tbody>
                    {shown.map((record) => (
                      <tr key={record.step_id} className={record.error ? 'row-error' : undefined} onClick={() => setOpen(record.step_id)}>
                        <th scope="row">
                          <button
                            type="button"
                            className="row-btn"
                            aria-label={`Step ${record.step_id}: open the details`}
                            onClick={(event) => {
                              event.stopPropagation();
                              setOpen(record.step_id);
                            }}
                          >
                            {record.step_id}
                          </button>
                        </th>
                        <td className="trace-agent">{record.agent}</td>
                        <td>
                          <span className={`chip tone-${KIND_TONES[record.kind] ?? 'neutral'}`}>{record.kind}</span>
                        </td>
                        <td className="mono trace-tool">{record.tool ?? record.model ?? '—'}</td>
                        <td className="num">
                          {record.tokens_in || record.tokens_out ? `${formatInt(record.tokens_in)} / ${formatInt(record.tokens_out)}` : '—'}
                        </td>
                        <td className="num">{record.cost_usd ? formatUsd(record.cost_usd) : '—'}</td>
                        <td>
                          <span className="latency">
                            <span className="latency-track" aria-hidden="true">
                              <span className="latency-fill" style={{ width: `${Math.max(4, (record.latency_ms / slowest) * 100)}%` }} />
                            </span>
                            <span className="latency-value">{formatInt(record.latency_ms)} ms</span>
                          </span>
                        </td>
                        <td>{record.cache_hit ? 'Yes' : 'No'}</td>
                        <td className={record.error ? 'trace-error' : undefined}>{record.error ?? '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                  <tfoot>
                    <tr>
                      <th scope="row" colSpan={4}>
                        Total, {shown.length} steps
                      </th>
                      <td className="num">{formatInt(totals.tokens)}</td>
                      <td className="num">{formatUsd(totals.cost)}</td>
                      <td>{formatInt(totals.latency)} ms</td>
                      <td>{totals.hits}</td>
                      <td>{totals.errors}</td>
                    </tr>
                  </tfoot>
                </table>
              </div>
            </div>
          )}
          <p className="hint">Select a step to see its input and output.</p>
        </>
      )}
      {selected && <StepDrawer record={selected} onClose={() => setOpen(null)} />}
    </>
  );
}
