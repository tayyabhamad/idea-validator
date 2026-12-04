// Server-Sent Events over fetch. EventSource cannot send an Authorization header, so the
// stream is read with a ReadableStream reader and the frames are parsed here.

import { apiBaseUrl } from '../config';
import { ApiError, authHeaders, errorFrom, expireSession, isAbort } from './client';
import type { RunEvent } from './types';

export interface SseMessage {
  /** The id this frame carried, or an empty string when it had no `id:` line. */
  id: string;
  /** The last event id seen so far, as the SSE specification defines it. Empty when none. */
  lastEventId: string;
  event: string;
  data: string;
}

export interface SseParser {
  /** Feed decoded text. Chunks may split a frame, a line or a line ending anywhere. */
  feed(text: string): void;
  /** The id to send as Last-Event-ID when reconnecting. */
  readonly lastEventId: string;
}

export interface SseHandlers {
  onMessage: (message: SseMessage) => void;
  /** The server asked for a reconnection delay in milliseconds (`retry:` field). */
  onRetry?: (ms: number) => void;
}

export function createSseParser(handlers: SseHandlers): SseParser {
  let buffer = '';
  let lastEventId = '';
  let frameId = '';
  let event = '';
  let data: string[] = [];
  let first = true;

  function dispatch(): void {
    // A frame without data only updates the last event id (already done) and resets the rest.
    if (data.length > 0) {
      handlers.onMessage({ id: frameId, lastEventId, event: event || 'message', data: data.join('\n') });
    }
    frameId = '';
    event = '';
    data = [];
  }

  function handleLine(line: string): void {
    if (line === '') {
      dispatch();
      return;
    }
    if (line.startsWith(':')) return; // comment, used as a keep-alive
    const colon = line.indexOf(':');
    const field = colon === -1 ? line : line.slice(0, colon);
    let value = colon === -1 ? '' : line.slice(colon + 1);
    if (value.startsWith(' ')) value = value.slice(1);
    switch (field) {
      case 'data':
        data.push(value);
        break;
      case 'event':
        event = value;
        break;
      case 'id':
        if (!value.includes('\0')) {
          lastEventId = value;
          frameId = value;
        }
        break;
      case 'retry':
        if (/^\d+$/.test(value)) handlers.onRetry?.(Number(value));
        break;
      default:
        break;
    }
  }

  return {
    feed(text: string): void {
      buffer += text;
      if (first && buffer.length > 0) {
        first = false;
        if (buffer.charCodeAt(0) === 0xfeff) buffer = buffer.slice(1);
      }
      let start = 0;
      for (;;) {
        let end = start;
        while (end < buffer.length && buffer[end] !== '\n' && buffer[end] !== '\r') end += 1;
        if (end >= buffer.length) break; // no complete line yet
        if (buffer[end] === '\r') {
          // A lone CR ends a line and CRLF ends one line. Wait for the next chunk to tell them apart.
          if (end + 1 >= buffer.length) break;
          handleLine(buffer.slice(start, end));
          start = buffer[end + 1] === '\n' ? end + 2 : end + 1;
        } else {
          handleLine(buffer.slice(start, end));
          start = end + 1;
        }
      }
      buffer = buffer.slice(start);
    },
    get lastEventId(): string {
      return lastEventId;
    },
  };
}

function toRunEvent(raw: string): RunEvent | null {
  let value: unknown;
  try {
    value = JSON.parse(raw);
  } catch {
    return null;
  }
  if (typeof value !== 'object' || value === null) return null;
  const record = value as Record<string, unknown>;
  if (typeof record.type !== 'string') return null;
  return {
    type: record.type as RunEvent['type'],
    agent: typeof record.agent === 'string' ? record.agent : '',
    message: typeof record.message === 'string' ? record.message : '',
    data: typeof record.data === 'object' && record.data !== null ? (record.data as Record<string, unknown>) : {},
    ts: typeof record.ts === 'string' ? record.ts : null,
  };
}

export interface StreamOptions {
  /** Sent as Last-Event-ID so the gateway replays only what was missed. */
  lastEventId?: string;
  signal?: AbortSignal;
  onOpen?: () => void;
  /** `id` is the event's own stream id, or an empty string when the server sent none. */
  onEvent: (event: RunEvent, id: string) => void;
  onRetry?: (ms: number) => void;
}

/**
 * Read `GET /runs/{id}/events` until the server closes the stream. Resolves on a clean end,
 * rejects on a network or HTTP error. The caller decides whether to reconnect.
 */
export async function streamRunEvents(runId: string, options: StreamOptions): Promise<void> {
  const headers: Record<string, string> = { Accept: 'text/event-stream', ...authHeaders() };
  if (options.lastEventId) headers['Last-Event-ID'] = options.lastEventId;

  let response: Response;
  try {
    response = await fetch(`${apiBaseUrl()}/runs/${encodeURIComponent(runId)}/events`, {
      method: 'GET',
      headers,
      cache: 'no-store',
      signal: options.signal,
    });
  } catch (error) {
    if (isAbort(error) || !(error instanceof TypeError)) throw error;
    throw new ApiError(0, 'The live stream could not be reached.');
  }
  if (response.status === 401) {
    expireSession();
    throw new ApiError(401, 'Your session has ended. Log in again.');
  }
  if (!response.ok) throw await errorFrom(response);
  if (!response.body) throw new ApiError(0, 'The live stream returned no body.');
  options.onOpen?.();

  const parser = createSseParser({
    onMessage: (message) => {
      const event = toRunEvent(message.data);
      if (event) options.onEvent(event, message.id);
    },
    onRetry: options.onRetry,
  });

  const reader = response.body.getReader();
  const decoder = new TextDecoder('utf-8');
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      parser.feed(decoder.decode(value, { stream: true }));
    }
    parser.feed(decoder.decode());
  } finally {
    reader.releaseLock();
  }
}
