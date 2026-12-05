import { describe, expect, it } from 'vitest';

import { json, mockGateway } from '../test/gateway';
import { ApiError, getSession, request, setSession, takeNotice } from './client';
import { login, startDiscover } from './index';

describe('api client', () => {
  it('uses the runtime API base and sends the bearer token', async () => {
    window.__CONFIG__ = { API_BASE_URL: 'https://gateway.example.test/' };
    setSession({ token: 'tok-9', user_id: 'u-demo', email: '' });
    const fake = mockGateway(() => json({ ok: true }));
    await request('GET', '/profile');
    expect(fake[0]?.headers.authorization).toBe('Bearer tok-9');
    expect(fetch).toHaveBeenCalledWith('https://gateway.example.test/profile', expect.anything());
  });

  it('fails clearly when config.js did not set the API address', async () => {
    window.__CONFIG__ = {};
    await expect(request('GET', '/profile')).rejects.toThrow(/API_BASE_URL/);
  });

  it('drops the session on a 401 so the user is sent to the login page', async () => {
    setSession({ token: 'old', user_id: 'u-demo', email: '' });
    mockGateway(() => json({ detail: 'token expired' }, 401));
    await expect(request('GET', '/ideas')).rejects.toMatchObject({ status: 401 });
    expect(getSession()).toBeNull();
    expect(window.sessionStorage.getItem('iv.session')).toBeNull();
    expect(takeNotice()).toMatch(/session has ended/i);
  });

  it('keeps the token in memory and in sessionStorage after login', async () => {
    const calls = mockGateway((call) => (call.path === '/auth/login' ? json({ token: 'tok-2', user_id: 'u-7' }) : undefined));
    await login('student@example.test', 'correct horse');
    expect(calls[0]).toMatchObject({ method: 'POST', body: { email: 'student@example.test', password: 'correct horse' } });
    expect(calls[0]?.headers).not.toHaveProperty('authorization');
    expect(getSession()).toMatchObject({ token: 'tok-2', user_id: 'u-7' });
    expect(window.sessionStorage.getItem('iv.session')).toContain('tok-2');
  });

  it('reports wrong credentials without treating them as an expired session', async () => {
    mockGateway(() => json({ detail: 'invalid email or password' }, 401));
    await expect(login('student@example.test', 'wrong')).rejects.toThrow('invalid email or password');
    expect(takeNotice()).toBeNull();
  });

  it('starts Discover with the wish and the mixing flag, and leaves out an empty wish', async () => {
    setSession({ token: 't', user_id: 'u', email: '' });
    const calls = mockGateway(() => json({ run_id: 'run-1' }));
    await startDiscover('  Music and audio ');
    await startDiscover('', false);
    await startDiscover('   ', true);
    expect(calls.map((call) => [call.method, call.path, call.body])).toEqual([
      ['POST', '/discover', { wish: 'Music and audio', explore: true }],
      ['POST', '/discover', { explore: false }],
      ['POST', '/discover', { explore: true }],
    ]);
  });

  it('turns FastAPI validation errors into one readable message', async () => {
    setSession({ token: 't', user_id: 'u', email: '' });
    mockGateway(() => json({ detail: [{ loc: ['body', 'text'], msg: 'String should have at least 20 characters' }] }, 422));
    const error: unknown = await request('POST', '/validate', { body: {} }).catch((failure: unknown) => failure);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).message).toBe('text: String should have at least 20 characters');
  });
});
