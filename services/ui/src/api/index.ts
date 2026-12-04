// Every call the browser makes to the gateway (docs/architecture.md section 4) is in this
// module, so a mismatch with the gateway is fixed in one place.

import { request, setSession } from './client';
import { normalizeEvidence, normalizeVerdict, readVerdictResult } from './results';
import type {
  AuthResponse,
  ChallengeRequest,
  CompareResult,
  CompareSide,
  DiscoverStarted,
  EvidenceItem,
  IdeaSummary,
  IdeaVersion,
  RunStarted,
  RunStatus,
  StudentProfile,
  TraceRecord,
  ValidateRequest,
  ValidateStarted,
  WhatIfRequest,
} from './types';

export * from './types';
export { ApiError, errorMessage, getSession, isAbort, setSession, subscribeSession, takeNotice } from './client';
export type { Session } from './client';
export { readChallengeResult, readDiscoverResult, readVerdictResult } from './results';
export { streamRunEvents } from './sse';

const id = encodeURIComponent;

/** Some list endpoints may wrap their rows as `{items: [...]}`. Accept both. */
function rows(body: unknown): unknown[] {
  if (Array.isArray(body)) return body;
  if (typeof body === 'object' && body !== null && Array.isArray((body as { items?: unknown }).items)) {
    return (body as { items: unknown[] }).items;
  }
  return [];
}

// ---------------------------------------------------------------- auth

async function authenticate(path: string, email: string, password: string): Promise<void> {
  const body = await request<AuthResponse>('POST', path, { body: { email, password }, auth: false });
  setSession({ token: body.token, user_id: body.user_id, email });
}

export function register(email: string, password: string): Promise<void> {
  return authenticate('/auth/register', email, password);
}

export function login(email: string, password: string): Promise<void> {
  return authenticate('/auth/login', email, password);
}

export function logout(): void {
  setSession(null);
}

// ---------------------------------------------------------------- profile

export function getProfile(signal?: AbortSignal): Promise<StudentProfile> {
  return request<StudentProfile>('GET', '/profile', { signal });
}

/** Returns the stored profile, with the version the server bumped it to. */
export function saveProfile(profile: StudentProfile): Promise<StudentProfile> {
  return request<StudentProfile>('PUT', '/profile', { body: profile });
}

// ---------------------------------------------------------------- runs

export function startDiscover(wish: string): Promise<DiscoverStarted> {
  const trimmed = wish.trim();
  return request<DiscoverStarted>('POST', '/discover', { body: trimmed ? { wish: trimmed } : {} });
}

export function startValidate(body: ValidateRequest): Promise<ValidateStarted> {
  return request<ValidateStarted>('POST', '/validate', { body });
}

export function getRun(runId: string, signal?: AbortSignal): Promise<RunStatus> {
  return request<RunStatus>('GET', `/runs/${id(runId)}`, { signal });
}

export function answerRun(runId: string, answers: Record<string, string>): Promise<RunStatus> {
  return request<RunStatus>('POST', `/runs/${id(runId)}/answer`, { body: { answers } });
}

export function approveRun(runId: string, approve: boolean): Promise<RunStatus> {
  return request<RunStatus>('POST', `/runs/${id(runId)}/approve`, { body: { approve } });
}

export async function getTrace(runId: string, signal?: AbortSignal): Promise<TraceRecord[]> {
  return rows(await request<unknown>('GET', `/runs/${id(runId)}/trace`, { signal })) as TraceRecord[];
}

// ---------------------------------------------------------------- ideas

export function challenge(ideaId: string, body: ChallengeRequest): Promise<RunStarted> {
  return request<RunStarted>('POST', `/ideas/${id(ideaId)}/challenge`, { body });
}

/** Starts a what-if run. The gateway creates the next version of the idea. */
export function whatIf(ideaId: string, body: WhatIfRequest): Promise<RunStarted> {
  return request<RunStarted>('POST', `/ideas/${id(ideaId)}/whatif`, { body });
}

export async function listIdeas(signal?: AbortSignal): Promise<IdeaSummary[]> {
  return rows(await request<unknown>('GET', '/ideas', { signal })) as IdeaSummary[];
}

export async function listVersions(ideaId: string, signal?: AbortSignal): Promise<IdeaVersion[]> {
  const body = rows(await request<unknown>('GET', `/ideas/${id(ideaId)}/versions`, { signal })) as IdeaVersion[];
  return body
    .map((version) => ({
      ...version,
      verdict: normalizeVerdict(version.verdict),
      evidence: version.evidence ? normalizeEvidence(version.evidence) : undefined,
    }))
    .sort((a, b) => a.version - b.version);
}

/**
 * The evidence a stored verdict cites. Uses the version's own `evidence` when the gateway
 * sends it, otherwise the result of the run that produced the verdict. Never fails the card:
 * without evidence the ids are shown unlinked.
 */
export async function evidenceFor(version: IdeaVersion, signal?: AbortSignal): Promise<EvidenceItem[]> {
  if (version.evidence) return version.evidence;
  const runId = version.verdict?.run_id;
  if (!runId) return [];
  try {
    return readVerdictResult((await getRun(runId, signal)).result)?.evidence ?? [];
  } catch {
    return [];
  }
}

function normalizeSide(side: CompareSide): CompareSide {
  const verdict = normalizeVerdict(side.verdict);
  if (!verdict) throw new Error('The comparison is missing a verdict for one of the ideas.');
  return { ...side, verdict };
}

export async function compare(a: string, b: string, signal?: AbortSignal): Promise<CompareResult> {
  const body = await request<CompareResult>('GET', `/compare?a=${id(a)}&b=${id(b)}`, { signal });
  return { a: normalizeSide(body.a), b: normalizeSide(body.b) };
}
