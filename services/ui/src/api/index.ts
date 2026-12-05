// Every call the browser makes to the gateway (docs/architecture.md section 4) is in this
// module, so a mismatch with the gateway is fixed in one place.

import { request, setSession } from './client';
import { normalizeVerdict, readEvidence } from './results';
import type {
  AuthResponse,
  ChallengeRequest,
  CompareResult,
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

/**
 * Starts a Discover run. An empty wish is left out, so the agents use the profile alone.
 * `explore` asks them to mix in a few niches from fields outside the profile's interests.
 */
export function startDiscover(wish: string, explore = true): Promise<DiscoverStarted> {
  const trimmed = wish.trim();
  return request<DiscoverStarted>('POST', '/discover', { body: trimmed ? { wish: trimmed, explore } : { explore } });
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

/**
 * Starts a what-if run. The run itself stores the outcome as the next version of the idea (the
 * orchestrator's APPLY_CHANGE step), so the versions list has it once the run is done.
 */
export function whatIf(ideaId: string, body: WhatIfRequest): Promise<RunStarted> {
  return request<RunStarted>('POST', `/ideas/${id(ideaId)}/whatif`, { body });
}

export async function listIdeas(signal?: AbortSignal): Promise<IdeaSummary[]> {
  return rows(await request<unknown>('GET', '/ideas', { signal })) as IdeaSummary[];
}

export async function listVersions(ideaId: string, signal?: AbortSignal): Promise<IdeaVersion[]> {
  const body = rows(await request<unknown>('GET', `/ideas/${id(ideaId)}/versions`, { signal })) as IdeaVersion[];
  return body
    .map((version) => ({ ...version, change_note: version.change_note ?? '', verdict: normalizeVerdict(version.verdict) }))
    .sort((a, b) => a.version - b.version);
}

/**
 * The evidence a stored verdict cites. The versions list does not carry it: it is in the result
 * of the run that produced the verdict (a validate, what-if, challenge or discover run).
 * Never fails the card: without evidence the ids are shown unlinked.
 */
export async function evidenceFor(version: IdeaVersion, signal?: AbortSignal): Promise<EvidenceItem[]> {
  const runId = version.verdict?.run_id;
  if (!runId) return [];
  try {
    return readEvidence((await getRun(runId, signal)).result, version.idea_id);
  } catch {
    return [];
  }
}

/** The latest verdicts of two ideas, side by side. A side without a verdict has null fields. */
export async function compare(a: string, b: string, signal?: AbortSignal): Promise<CompareResult> {
  const body = await request<CompareResult>('GET', `/compare?a=${id(a)}&b=${id(b)}`, { signal });
  return { a: body.a, b: body.b, dimensions: Array.isArray(body.dimensions) ? body.dimensions : [] };
}
