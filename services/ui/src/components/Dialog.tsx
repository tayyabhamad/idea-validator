import { X } from 'lucide-react';
import { useEffect, useId, useRef } from 'react';
import type { KeyboardEvent, ReactNode } from 'react';
import { createPortal } from 'react-dom';

const FOCUSABLE =
  'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

interface DialogProps {
  title: string;
  /** `alertdialog` for a prompt that needs an answer before work can continue. */
  role?: 'dialog' | 'alertdialog';
  /** Called on Escape. Leave out for a prompt that must be answered with one of its buttons. */
  onEscape?: () => void;
  /** A small icon tile shown before the title. */
  icon?: ReactNode;
  /** `drawer` slides in from the right, with a close button that calls onEscape. */
  variant?: 'dialog' | 'drawer';
  children: ReactNode;
}

/**
 * A modal dialog: focus moves in when it opens, Tab stays inside, the page behind is inert,
 * and focus returns to where it was when the dialog closes.
 */
export function Dialog({ title, role = 'dialog', onEscape, icon, variant = 'dialog', children }: DialogProps) {
  const ref = useRef<HTMLDivElement>(null);
  const titleId = useId();
  const bodyId = useId();

  useEffect(() => {
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const node = ref.current;
    const target = node?.querySelector<HTMLElement>('[data-autofocus]') ?? node?.querySelector<HTMLElement>(FOCUSABLE) ?? node;
    target?.focus();

    const root = document.getElementById('root');
    root?.setAttribute('inert', '');
    const overflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      root?.removeAttribute('inert');
      document.body.style.overflow = overflow;
      if (previous && document.contains(previous)) previous.focus();
    };
  }, []);

  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === 'Escape' && onEscape) {
      event.stopPropagation();
      onEscape();
      return;
    }
    if (event.key !== 'Tab' || !ref.current) return;
    const items = Array.from(ref.current.querySelectorAll<HTMLElement>(FOCUSABLE));
    const first = items[0];
    const last = items[items.length - 1];
    if (!first || !last) {
      event.preventDefault();
      return;
    }
    const active = document.activeElement;
    if (event.shiftKey && (active === first || active === ref.current)) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && active === last) {
      event.preventDefault();
      first.focus();
    }
  }

  const heading = (
    <div className="dialog-title">
      {icon}
      <h2 id={titleId}>{title}</h2>
    </div>
  );

  if (variant === 'drawer') {
    return createPortal(
      <>
        <div className="drawer-backdrop" aria-hidden="true" onClick={onEscape} />
        <div ref={ref} className="drawer" role={role} aria-modal="true" aria-labelledby={titleId} tabIndex={-1} onKeyDown={onKeyDown}>
          <div className="drawer-head">
            {heading}
            {onEscape && (
              <button type="button" className="icon-btn" onClick={onEscape} aria-label="Close">
                <X size={18} />
              </button>
            )}
          </div>
          <div id={bodyId} className="drawer-body">
            {children}
          </div>
        </div>
      </>,
      document.body,
    );
  }

  return createPortal(
    <div className="dialog-backdrop">
      <div
        ref={ref}
        className="dialog"
        role={role}
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={bodyId}
        tabIndex={-1}
        onKeyDown={onKeyDown}
      >
        {heading}
        <div id={bodyId}>{children}</div>
      </div>
    </div>,
    document.body,
  );
}
