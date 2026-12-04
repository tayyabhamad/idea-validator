import { describe, expect, it, vi } from 'vitest';

import { event, validateEvents } from '../mocks/fixtures';
import { eventStream, frame, mockGateway, split } from '../test/gateway';
import { setSession } from './client';
import { createSseParser, streamRunEvents } from './sse';
import type { SseMessage } from './sse';
import type { RunEvent } from './types';

function collect() {
  const messages: SseMessage[] = [];
  const retries: number[] = [];
  const parser = createSseParser({ onMessage: (message) => messages.push(message), onRetry: (ms) => retries.push(ms) });
  return { parser, messages, retries };
}

describe('createSseParser', () => {
  it('parses a frame with id, event and data', () => {
    const { parser, messages } = collect();
    parser.feed('id: 7\nevent: run\ndata: {"a":1}\n\n');
    expect(messages).toEqual([{ id: '7', lastEventId: '7', event: 'run', data: '{"a":1}' }]);
  });

  it('gives the same messages however the text is split into chunks', () => {
    const text = validateEvents.map((item, index) => frame(index + 1, item)).join('');
    const whole = collect();
    whole.parser.feed(text);
    expect(whole.messages).toHaveLength(validateEvents.length);

    for (const size of [1, 2, 3, 7, 64]) {
      const parts = collect();
      for (const chunk of split(text, size)) parts.parser.feed(chunk);
      expect(parts.messages).toEqual(whole.messages);
    }
  });

  it('does not dispatch until the blank line arrives', () => {
    const { parser, messages } = collect();
    parser.feed('id: 1\ndata: {"type":"state"');
    parser.feed(',"message":"INTAKE"}\n');
    expect(messages).toHaveLength(0);
    parser.feed('\n');
    expect(messages).toHaveLength(1);
    expect(messages[0]?.data).toBe('{"type":"state","message":"INTAKE"}');
  });

  it('handles CRLF and lone CR line endings, also when a chunk ends between CR and LF', () => {
    const { parser, messages } = collect();
    parser.feed('id: 1\r\ndata: one\r');
    parser.feed('\n\r');
    parser.feed('\ndata: two\r\rdata: three\n\n');
    expect(messages.map((message) => message.data)).toEqual(['one', 'two', 'three']);
  });

  it('joins several data lines with a newline and strips one leading space only', () => {
    const { parser, messages } = collect();
    parser.feed('data: first\ndata:  second\ndata:third\n\n');
    expect(messages[0]?.data).toBe('first\n second\nthird');
  });

  it('ignores comments and unknown fields, and reports retry', () => {
    const { parser, messages, retries } = collect();
    parser.feed(': keep-alive\n\nretry: 2500\nfoo: bar\ndata: x\n\n');
    expect(messages.map((message) => message.data)).toEqual(['x']);
    expect(retries).toEqual([2500]);
  });

  it('keeps the last event id across frames, for Last-Event-ID on reconnect', () => {
    const { parser, messages } = collect();
    parser.feed('id: 41\ndata: a\n\n');
    parser.feed('data: b\n\n');
    expect(messages[1]).toMatchObject({ id: '', lastEventId: '41', data: 'b' });
    expect(parser.lastEventId).toBe('41');

    // A frame with an id and no data still moves the last event id forward.
    parser.feed('id: 42\n\n');
    expect(messages).toHaveLength(2);
    expect(parser.lastEventId).toBe('42');
  });

  it('strips a leading byte order mark', () => {
    const { parser, messages } = collect();
    parser.feed('﻿data: x\n\n');
    expect(messages[0]?.data).toBe('x');
  });
});

describe('streamRunEvents', () => {
  it('sends the bearer token and Last-Event-ID, and yields run events with their ids in order', async () => {
    setSession({ token: 'tok-1', user_id: 'u-demo', email: '' });
    const text = frame('5-0', event('state', 'orchestrator', 'SCORE', { state: 'SCORE' })) + frame('6-0', event('info', 'critic', 'checked'));
    const calls = mockGateway((call) => (call.path === '/runs/run-1/events' ? eventStream(split(text, 5)) : undefined));

    const seen: { id: string; event: RunEvent }[] = [];
    const onOpen = vi.fn();
    await streamRunEvents('run-1', { lastEventId: '4-0', onOpen, onEvent: (item, id) => seen.push({ id, event: item }) });

    expect(calls[0]?.headers).toMatchObject({
      authorization: 'Bearer tok-1',
      accept: 'text/event-stream',
      'last-event-id': '4-0',
    });
    expect(onOpen).toHaveBeenCalledOnce();
    expect(seen.map((item) => [item.id, item.event.type, item.event.message])).toEqual([
      ['5-0', 'state', 'SCORE'],
      ['6-0', 'info', 'checked'],
    ]);
  });

  it('sends no Last-Event-ID on the first connection and skips frames that are not run events', async () => {
    setSession({ token: 'tok-1', user_id: 'u-demo', email: '' });
    const calls = mockGateway(() => eventStream(['data: not json\n\n', 'data: {"no":"type"}\n\n', frame(1, event('info', '', 'ok'))]));
    const seen: string[] = [];
    await streamRunEvents('run-1', { onEvent: (item) => seen.push(item.message) });
    expect(calls[0]?.headers).not.toHaveProperty('last-event-id');
    expect(seen).toEqual(['ok']);
  });

  it('rejects with the HTTP status when the stream cannot be opened', async () => {
    setSession({ token: 'tok-1', user_id: 'u-demo', email: '' });
    mockGateway(() => new Response(JSON.stringify({ detail: 'run not found' }), { status: 404 }));
    await expect(streamRunEvents('nope', { onEvent: () => undefined })).rejects.toMatchObject({ status: 404, message: 'run not found' });
  });
});
