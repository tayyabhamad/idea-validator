// Test helpers: a fake gateway behind `fetch`, including an SSE body that can be split into
// arbitrary chunks. No network is used.

import { vi } from 'vitest';

import type { RunEvent } from '../api/types';

export interface Call {
  method: string;
  path: string;
  headers: Record<string, string>;
  body: unknown;
}

export type Handler = (call: Call, signal: AbortSignal | undefined) => Response | Promise<Response> | undefined;

export function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
}

/** One SSE frame for a run event, as the gateway writes it. */
export function frame(id: string | number | null, event: RunEvent): string {
  return `${id === null ? '' : `id: ${id}\n`}data: ${JSON.stringify(event)}\n\n`;
}

/** Cut text into pieces of `size` characters, to imitate network chunking. */
export function split(text: string, size: number): string[] {
  const parts: string[] = [];
  for (let index = 0; index < text.length; index += size) parts.push(text.slice(index, index + size));
  return parts;
}

/**
 * An event-stream response. With `close: false` it stays open, like a run that is waiting,
 * until the request is aborted.
 */
export function eventStream(chunks: string[], options: { close?: boolean; signal?: AbortSignal; onEnd?: () => void } = {}): Response {
  const encoder = new TextEncoder();
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(encoder.encode(chunk));
      options.onEnd?.();
      if (options.close !== false) {
        controller.close();
        return;
      }
      options.signal?.addEventListener('abort', () => {
        controller.error(Object.assign(new Error('aborted'), { name: 'AbortError' }));
      });
    },
  });
  return new Response(body, { status: 200, headers: { 'Content-Type': 'text/event-stream' } });
}

/** Replace `fetch` with a router over the fake gateway. Returns the list of calls made. */
export function mockGateway(handler: Handler): Call[] {
  const calls: Call[] = [];
  const fake = vi.fn((input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = new URL(typeof input === 'string' ? input : input instanceof URL ? input.href : input.url, 'http://test');
    const call: Call = {
      method: init.method ?? 'GET',
      path: url.pathname.replace(/^\/api/, '') + url.search,
      headers: Object.fromEntries(new Headers(init.headers).entries()),
      body: typeof init.body === 'string' ? (JSON.parse(init.body) as unknown) : undefined,
    };
    calls.push(call);
    const response = handler(call, init.signal ?? undefined);
    return Promise.resolve(response ?? json({ detail: `no handler for ${call.method} ${call.path}` }, 404));
  });
  vi.stubGlobal('fetch', fake);
  return calls;
}
