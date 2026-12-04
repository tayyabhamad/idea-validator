import { CircleAlert, Inbox, RefreshCw } from 'lucide-react';
import type { ReactNode } from 'react';

const SKELETON_WIDTHS = ['92%', '78%', '85%', '60%', '70%'];

/** A placeholder with the shape of the content that is on its way. */
export function Loading({ label = 'Loading', lines = 3 }: { label?: string; lines?: number }) {
  return (
    <div className="state state-loading" role="status">
      <p className="loading-label">
        <span className="spinner" aria-hidden="true" />
        {label}…
      </p>
      <div className="skeleton wide" aria-hidden="true" style={{ width: '45%' }} />
      {SKELETON_WIDTHS.slice(0, lines).map((width) => (
        <div key={width} className="skeleton" aria-hidden="true" style={{ width }} />
      ))}
    </div>
  );
}

export function ErrorMessage({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="state state-error" role="alert">
      <span className="state-icon" aria-hidden="true">
        <CircleAlert size={22} />
      </span>
      <p>
        <strong>Something went wrong.</strong> {message}
      </p>
      {onRetry && (
        <button type="button" onClick={onRetry}>
          <RefreshCw size={16} />
          Try again
        </button>
      )}
    </div>
  );
}

export function Empty({ title, icon, children }: { title: string; icon?: ReactNode; children?: ReactNode }) {
  return (
    <div className="state state-empty">
      <span className="state-icon" aria-hidden="true">
        {icon ?? <Inbox size={22} />}
      </span>
      <p className="state-title">{title}</p>
      {children}
    </div>
  );
}
