import { useParams } from 'react-router';

import { getTrace } from '../api';
import { Empty, ErrorMessage, Loading } from '../components/States';
import { useLoad } from '../hooks/useLoad';
import { usePageTitle } from '../hooks/usePageTitle';
import { formatInt, formatUsd } from '../lib/labels';

/** The trace records of one run, one row per agent step, tool call or model call. */
export function TracePage() {
  usePageTitle('Run trace');
  const { runId = '' } = useParams();
  const trace = useLoad(`trace:${runId}`, (signal) => getTrace(runId, signal));
  const records = trace.data ?? [];
  const totals = records.reduce(
    (sum, record) => ({
      tokens: sum.tokens + record.tokens_in + record.tokens_out,
      cost: sum.cost + record.cost_usd,
      latency: sum.latency + record.latency_ms,
      hits: sum.hits + (record.cache_hit ? 1 : 0),
      errors: sum.errors + (record.error ? 1 : 0),
    }),
    { tokens: 0, cost: 0, latency: 0, hits: 0, errors: 0 },
  );

  return (
    <>
      <h1>Run trace</h1>
      <p className="lead">
        Run <code>{runId}</code>: every agent step, tool call and model call in order.
      </p>
      {trace.status === 'loading' && <Loading label="Loading the trace" />}
      {trace.status === 'error' && <ErrorMessage message={trace.error} onRetry={trace.reload} />}
      {trace.status === 'ready' && records.length === 0 && (
        <Empty title="No trace records for this run.">
          <p>Records appear once the run has taken its first step.</p>
        </Empty>
      )}
      {trace.status === 'ready' && records.length > 0 && (
        <div className="table-scroll" tabIndex={0} role="region" aria-label="Trace records">
          <table className="table trace">
            <thead>
              <tr>
                <th scope="col">Step</th>
                <th scope="col">Agent</th>
                <th scope="col">Kind</th>
                <th scope="col">Tool or model</th>
                <th scope="col">Tokens (in / out)</th>
                <th scope="col">Cost</th>
                <th scope="col">Latency</th>
                <th scope="col">Cache hit</th>
                <th scope="col">Error</th>
              </tr>
            </thead>
            <tbody>
              {records.map((record) => (
                <tr key={record.step_id} className={record.error ? 'row-error' : undefined}>
                  <th scope="row">{record.step_id}</th>
                  <td>{record.agent}</td>
                  <td>{record.kind}</td>
                  <td>{record.tool ?? record.model ?? '—'}</td>
                  <td>
                    {record.tokens_in || record.tokens_out ? `${formatInt(record.tokens_in)} / ${formatInt(record.tokens_out)}` : '—'}
                  </td>
                  <td>{record.cost_usd ? formatUsd(record.cost_usd) : '—'}</td>
                  <td>{formatInt(record.latency_ms)} ms</td>
                  <td>{record.cache_hit ? 'Yes' : 'No'}</td>
                  <td>{record.error ?? '—'}</td>
                </tr>
              ))}
            </tbody>
            <tfoot>
              <tr>
                <th scope="row" colSpan={4}>
                  Total, {records.length} steps
                </th>
                <td>{formatInt(totals.tokens)}</td>
                <td>{formatUsd(totals.cost)}</td>
                <td>{formatInt(totals.latency)} ms</td>
                <td>{totals.hits}</td>
                <td>{totals.errors}</td>
              </tr>
            </tfoot>
          </table>
        </div>
      )}
    </>
  );
}
