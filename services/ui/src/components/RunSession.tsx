import { X } from 'lucide-react';
import { useEffect, useEffectEvent, useMemo, useState } from 'react';

import { answerRun, approveRun, errorMessage } from '../api';
import type { RunStatus } from '../api';
import { useRun } from '../hooks/useRun';
import { summarizeRun } from '../lib/runSummary';
import { ApprovalPrompt } from './ApprovalPrompt';
import { QuestionsForm } from './QuestionsForm';
import { RunPanel } from './RunPanel';

interface RunSessionProps {
  runId: string;
  kind: string;
  /** Called once when the run reaches `done`, with the status that holds its result. */
  onDone: (status: RunStatus) => void;
  /** Shown as a Close button when the run failed or the stream was lost. */
  onDismiss?: () => void;
}

/**
 * One run from start to finish: the live panel, the clarifying questions when the run asks
 * them (above the panel, where they are seen), and the approval prompt when it wants to spend more.
 */
export function RunSession({ runId, kind, onDone, onDismiss }: RunSessionProps) {
  const run = useRun(runId);
  const { status, events } = run;
  const summary = useMemo(() => summarizeRun(status, events), [status, events]);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const done = status?.status === 'done';
  const notifyDone = useEffectEvent(() => {
    if (status) onDone(status);
  });
  useEffect(() => {
    if (done) notifyDone();
  }, [done, runId]);

  async function act(call: () => Promise<RunStatus>) {
    setBusy(true);
    setActionError(null);
    try {
      run.setStatus(await call());
    } catch (error) {
      setActionError(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }

  const stopped = status?.status === 'failed' || run.connection === 'lost';
  return (
    <div className="run-session">
      {status?.status === 'waiting_answer' && status.questions.length > 0 && (
        <QuestionsForm
          key={status.questions.map((question) => question.id).join('|')}
          questions={status.questions}
          busy={busy}
          error={actionError}
          onSubmit={(answers) => void act(() => answerRun(runId, answers))}
        />
      )}
      {status?.status === 'waiting_approval' && status.approval && (
        <ApprovalPrompt
          prompt={status.approval}
          spend={summary.spend}
          busy={busy}
          error={actionError}
          onDecide={(approve) => void act(() => approveRun(runId, approve))}
        />
      )}
      <RunPanel
        kind={kind}
        status={status}
        summary={summary}
        events={events}
        dropped={run.dropped}
        connection={run.connection}
        error={run.error}
        onReconnect={run.reconnect}
      />
      {stopped && onDismiss && (
        <div className="actions">
          <button type="button" onClick={onDismiss}>
            <X size={16} />
            Close this run
          </button>
        </div>
      )}
    </div>
  );
}
