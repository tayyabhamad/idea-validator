import { useCallback, useEffect, useReducer, useRef, useState } from 'react';

import { ApiError, getRun, isAbort, streamRunEvents } from '../api';
import type { RunEvent, RunStatus } from '../api';

export interface LiveEvent extends RunEvent {
  /** The stream id when the server sent one, otherwise a local sequence key. */
  key: string;
}

export type Connection = 'connecting' | 'live' | 'reconnecting' | 'closed' | 'lost';

export interface RunView {
  status: RunStatus | null;
  events: LiveEvent[];
  /** Events dropped from the start of the list to keep it bounded. */
  dropped: number;
  connection: Connection;
  error: string | null;
}

const MAX_EVENTS = 1000;
const MAX_FAILURES = 5;
const MAX_DELAY_MS = 10_000;
const CLOSE_GRACE_MS = 1_500;
/** Event types after which the run's status may have changed. */
const REFRESH_ON = new Set<string>(['state', 'question', 'approval_request', 'result', 'error']);

interface State extends RunView {
  token: string;
}

type Action = { token: string } & (
  | { type: 'status'; status: RunStatus }
  | { type: 'event'; event: LiveEvent }
  | { type: 'connection'; connection: Connection; error?: string }
);

function initial(token: string): State {
  return { token, status: null, events: [], dropped: 0, connection: 'connecting', error: null };
}

function reducer(state: State, action: Action): State {
  // An action for another run (or another attempt) starts from a clean slate.
  const base = state.token === action.token ? state : initial(action.token);
  switch (action.type) {
    case 'status':
      return { ...base, status: action.status };
    case 'event': {
      const events = [...base.events, action.event];
      const over = events.length - MAX_EVENTS;
      return over > 0 ? { ...base, events: events.slice(over), dropped: base.dropped + over } : { ...base, events };
    }
    case 'connection':
      return { ...base, connection: action.connection, error: action.error ?? null };
  }
}

export function isTerminal(status: RunStatus | null): boolean {
  return status?.status === 'done' || status?.status === 'failed';
}

function sleep(ms: number, signal: AbortSignal, onWake: (wake: () => void) => void): Promise<void> {
  return new Promise((resolve) => {
    const finish = () => {
      clearTimeout(timer);
      signal.removeEventListener('abort', finish);
      resolve();
    };
    const timer = setTimeout(finish, ms);
    signal.addEventListener('abort', finish);
    onWake(finish);
  });
}

/**
 * Follow one run: its status from `GET /runs/{id}` and its live events from the SSE stream.
 * The stream is reopened with Last-Event-ID until the run is done or failed.
 */
export function useRun(runId: string): RunView & { setStatus: (status: RunStatus) => void; reconnect: () => void } {
  const [attempt, setAttempt] = useState(0);
  const token = `${runId}#${attempt}`;
  const [state, dispatch] = useReducer(reducer, token, initial);
  const wakeRef = useRef<(() => void) | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    const seen = new Set<string>();
    let lastId = '';
    let count = 0;
    let latestRequest = 0;
    let finished = false;
    let stream: AbortController | null = null;

    const loadStatus = async (): Promise<RunStatus | null> => {
      latestRequest += 1;
      const mine = latestRequest;
      const status = await getRun(runId, signal);
      if (signal.aborted) return null;
      if (mine === latestRequest) dispatch({ token, type: 'status', status });
      if (isTerminal(status) && !finished) {
        finished = true;
        // Let the server finish sending, then stop reading if it keeps the stream open.
        const open = stream;
        setTimeout(() => open?.abort(), CLOSE_GRACE_MS);
      }
      return status;
    };

    const follow = async (): Promise<void> => {
      let failures = 0;
      let idleCloses = 0;
      let retryMs = 1000;
      let first = true;

      try {
        await loadStatus();
      } catch (error) {
        if (signal.aborted) return;
        if (error instanceof ApiError && [401, 403, 404].includes(error.status)) {
          dispatch({ token, type: 'connection', connection: 'lost', error: error.message });
          return;
        }
      }

      while (!signal.aborted) {
        if (!first) dispatch({ token, type: 'connection', connection: 'reconnecting' });
        first = false;
        let received = false;
        let failed = false;
        const current = new AbortController();
        stream = current;
        const abortStream = () => current.abort();
        signal.addEventListener('abort', abortStream);
        try {
          await streamRunEvents(runId, {
            lastEventId: lastId,
            signal: current.signal,
            onOpen: () => dispatch({ token, type: 'connection', connection: 'live' }),
            onRetry: (ms) => {
              retryMs = Math.min(Math.max(ms, 250), MAX_DELAY_MS);
            },
            onEvent: (event, id) => {
              if (id) {
                if (seen.has(id)) return; // replayed after a reconnect
                seen.add(id);
                lastId = id;
              }
              received = true;
              count += 1;
              dispatch({ token, type: 'event', event: { ...event, key: id || `local-${count}` } });
              if (REFRESH_ON.has(event.type)) void loadStatus().catch(() => undefined);
            },
          });
        } catch (error) {
          if (signal.aborted) return;
          if (!isAbort(error)) failed = true;
          if (error instanceof ApiError && [401, 403, 404].includes(error.status)) {
            dispatch({ token, type: 'connection', connection: 'lost', error: error.message });
            return;
          }
        } finally {
          signal.removeEventListener('abort', abortStream);
        }
        if (signal.aborted) return;

        // The stream ended. The status says whether the run is over or the stream must be reopened.
        let status: RunStatus | null = null;
        if (!finished) {
          try {
            status = await loadStatus();
          } catch {
            failed = true;
          }
          if (signal.aborted) return;
        }
        if (finished || isTerminal(status)) {
          dispatch({ token, type: 'connection', connection: 'closed' });
          return;
        }

        if (received) {
          failures = 0;
          idleCloses = 0;
        } else if (failed) {
          failures += 1;
        } else {
          idleCloses += 1;
        }
        if (failures >= MAX_FAILURES) {
          dispatch({
            token,
            type: 'connection',
            connection: 'lost',
            error: 'The live stream stopped and could not be reopened.',
          });
          return;
        }
        const delay = Math.min(retryMs * 2 ** Math.max(0, failures + idleCloses - 1), MAX_DELAY_MS);
        await sleep(delay, signal, (wake) => {
          wakeRef.current = wake;
        });
        wakeRef.current = null;
      }
    };

    void follow();
    return () => {
      controller.abort();
      wakeRef.current = null;
    };
  }, [runId, token]);

  /** Use the status an answer or approval call returned, and reopen the stream at once. */
  const setStatus = useCallback(
    (status: RunStatus) => {
      dispatch({ token, type: 'status', status });
      wakeRef.current?.();
    },
    [token],
  );
  const reconnect = useCallback(() => setAttempt((value) => value + 1), []);

  const view = state.token === token ? state : initial(token);
  return { status: view.status, events: view.events, dropped: view.dropped, connection: view.connection, error: view.error, setStatus, reconnect };
}
