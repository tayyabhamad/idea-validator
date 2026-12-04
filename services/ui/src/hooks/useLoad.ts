import { useCallback, useEffect, useEffectEvent, useState } from 'react';

import { errorMessage, isAbort } from '../api';

export type Loaded<T> =
  | { status: 'loading'; data: null; error: null }
  | { status: 'ready'; data: T; error: null }
  | { status: 'error'; data: null; error: string };

const LOADING: Loaded<never> = { status: 'loading', data: null, error: null };

/**
 * Load data for a page. `key` names what is loaded: when it changes the previous result is
 * dropped and the loader runs again. `key = null` skips loading. `reload` runs the loader
 * again for the same key and keeps showing the data it already has until the new data arrives.
 */
export function useLoad<T>(
  key: string | null,
  load: (signal: AbortSignal) => Promise<T>,
): Loaded<T> & { reload: () => void } {
  const [attempt, setAttempt] = useState(0);
  const [result, setResult] = useState<{ key: string; attempt: number; value: Loaded<T> } | null>(null);
  const run = useEffectEvent(load);

  useEffect(() => {
    if (key === null) return;
    const controller = new AbortController();
    run(controller.signal).then(
      (data) => {
        if (!controller.signal.aborted) setResult({ key, attempt, value: { status: 'ready', data, error: null } });
      },
      (error: unknown) => {
        if (controller.signal.aborted || isAbort(error)) return;
        setResult({ key, attempt, value: { status: 'error', data: null, error: errorMessage(error) } });
      },
    );
    return () => controller.abort();
  }, [key, attempt]);

  const reload = useCallback(() => setAttempt((value) => value + 1), []);
  let current: Loaded<T> = LOADING;
  if (result && result.key === key && (result.attempt === attempt || result.value.status === 'ready')) {
    current = result.value;
  }
  return { ...current, reload };
}
