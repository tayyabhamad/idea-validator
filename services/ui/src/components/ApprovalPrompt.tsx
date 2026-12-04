import { CircleAlert, Telescope } from 'lucide-react';

import type { ApprovalPrompt as Prompt } from '../api';
import { formatInt, formatUsd, humanize } from '../lib/labels';
import type { Spend } from '../lib/runSummary';
import { Dialog } from './Dialog';

interface ApprovalPromptProps {
  prompt: Prompt;
  /** What the run has spent so far, shown for context when known. */
  spend?: Spend | null;
  busy?: boolean;
  error?: string | null;
  onDecide: (approve: boolean) => void;
}

/** The run is waiting for approval of a costly step: state what it is and what it costs. */
export function ApprovalPrompt({ prompt, spend, busy = false, error, onDecide }: ApprovalPromptProps) {
  return (
    <Dialog
      title="Approve this step?"
      role="alertdialog"
      icon={
        <span className="icon-tile tone-warn" aria-hidden="true">
          <Telescope size={18} />
        </span>
      }
    >
      <p>{prompt.message || 'The run needs your approval before it spends more.'}</p>
      <dl className="approval-costs">
        <div>
          <dt className="eyebrow">Action</dt>
          <dd>{humanize(prompt.action)}</dd>
        </div>
        <div>
          <dt className="eyebrow">Estimated cost</dt>
          <dd>{formatUsd(prompt.estimate_cost_usd)}</dd>
        </div>
        <div>
          <dt className="eyebrow">Pages to fetch</dt>
          <dd>{formatInt(prompt.estimate_pages)}</dd>
        </div>
        {spend && (
          <div>
            <dt className="eyebrow">Spent so far</dt>
            <dd>
              {formatUsd(spend.cost_usd)}, {formatInt(spend.pages)} pages
            </dd>
          </div>
        )}
      </dl>
      <p className="hint">If you decline, nothing more is spent on this step and the run continues with what it has.</p>
      {error && (
        <p className="field-error" role="alert">
          <CircleAlert size={16} />
          {error}
        </p>
      )}
      <div className="actions">
        <button type="button" data-autofocus onClick={() => onDecide(false)} disabled={busy}>
          Decline
        </button>
        <button type="button" className="primary" onClick={() => onDecide(true)} disabled={busy}>
          Approve
        </button>
      </div>
    </Dialog>
  );
}
