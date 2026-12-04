// HTTP plumbing for the gateway: the session (bearer token), JSON requests and errors.

import { apiBaseUrl } from '../config';

export interface Session {
  token: string;
  user_id: string;
  email: string;
}

export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

const STORAGE_KEY = 'iv.session';
const SESSION_ENDED = 'Your session has ended. Log in again.';

function readStored(): Session | null {
  try {
    const raw = window.sessionStorage.getItem(STORAGE_KEY);
    if (!raw) return null;
    const value: unknown = JSON.parse(raw);
    if (typeof value !== 'object' || value === null) return null;
    const { token, user_id, email } = value as Record<string, unknown>;
    if (typeof token !== 'string' || typeof user_id !== 'string') return null;
    return { token, user_id, email: typeof email === 'string' ? email : '' };
  } catch {
    return null;
  }
}

// The token lives in memory and in sessionStorage, so it survives a reload but not the tab.
let session: Session | null = readStored();
let notice: string | null = null;
const listeners = new Set<() => void>();

export function getSession(): Session | null {
  return session;
}

export function subscribeSession(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function setSession(next: Session | null): void {
  session = next;
  try {
    if (next) window.sessionStorage.setItem(STORAGE_KEY, JSON.stringify(next));
    else window.sessionStorage.removeItem(STORAGE_KEY);
  } catch {
    // Storage can be unavailable (private mode). The in-memory copy still works.
  }
  listeners.forEach((listener) => listener());
}

/** A 401 from the gateway: drop the session. Route guards then send the user to the login page. */
export function expireSession(): void {
  notice = SESSION_ENDED;
  setSession(null);
}

/** The message to show once on the login page after the session was dropped. */
export function takeNotice(): string | null {
  const value = notice;
  notice = null;
  return value;
}

export function authHeaders(): Record<string, string> {
  return session ? { Authorization: `Bearer ${session.token}` } : {};
}

function describeDetail(detail: unknown): string | null {
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail)) {
    // FastAPI validation errors: [{loc: [...], msg: "..."}]
    const parts = detail
      .map((item: unknown) => {
        if (typeof item !== 'object' || item === null) return null;
        const { loc, msg } = item as { loc?: unknown; msg?: unknown };
        if (typeof msg !== 'string') return null;
        const field = Array.isArray(loc) ? loc.filter((part) => part !== 'body').join('.') : '';
        return field ? `${field}: ${msg}` : msg;
      })
      .filter((part): part is string => part !== null);
    return parts.length ? parts.join('; ') : null;
  }
  return null;
}

/** Turn a failed response into an ApiError with the most specific message available. */
export async function errorFrom(response: Response): Promise<ApiError> {
  let message: string | null = null;
  try {
    const body: unknown = await response.json();
    if (typeof body === 'object' && body !== null) {
      message = describeDetail((body as { detail?: unknown }).detail);
    }
  } catch {
    // Not JSON: fall through to the generic message.
  }
  return new ApiError(response.status, message ?? `The request failed (HTTP ${response.status}).`);
}

export function isAbort(error: unknown): boolean {
  // By name, not by class: the error may come from another realm's DOMException.
  return typeof error === 'object' && error !== null && (error as { name?: unknown }).name === 'AbortError';
}

export function errorMessage(error: unknown): string {
  if (error instanceof Error && error.message) return error.message;
  return 'Something went wrong.';
}

export interface RequestOptions {
  body?: unknown;
  /** False for the two auth endpoints: no token is sent and a 401 does not end a session. */
  auth?: boolean;
  signal?: AbortSignal;
}

export async function request<T>(method: string, path: string, options: RequestOptions = {}): Promise<T> {
  const useAuth = options.auth !== false;
  const headers: Record<string, string> = { Accept: 'application/json', ...(useAuth ? authHeaders() : {}) };
  if (options.body !== undefined) headers['Content-Type'] = 'application/json';

  let response: Response;
  try {
    response = await fetch(apiBaseUrl() + path, {
      method,
      headers,
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
      signal: options.signal,
    });
  } catch (error) {
    if (isAbort(error) || !(error instanceof TypeError)) throw error;
    throw new ApiError(0, 'The server could not be reached. Check the connection and try again.');
  }

  if (response.status === 401 && useAuth) {
    expireSession();
    throw new ApiError(401, SESSION_ENDED);
  }
  if (!response.ok) throw await errorFrom(response);
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}
