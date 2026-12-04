// TypeScript mirror of libs/common/ivcommon/schemas.py. Field names and literals match the
// Pydantic models one for one. Dates arrive as ISO strings.
//
// The second half of this file ("Assumed shapes") holds everything the contract in
// docs/architecture.md section 4 leaves open. If the gateway disagrees, fix it there.

export const DIMENSIONS = [
  'demand_pain',
  'competition',
  'differentiation',
  'feasibility',
  'risk',
  'learning',
] as const;
export type Dimension = (typeof DIMENSIONS)[number];

/** The floor applies to the first five dimensions only. */
export const FLOOR_DIMENSIONS: readonly Dimension[] = DIMENSIONS.slice(0, 5);

export const GATES = ['evidence', 'feasibility', 'risk', 'duplicate'] as const;
export type GateName = (typeof GATES)[number];

export type Goal = 'startup' | 'portfolio' | 'course_project';
export type Compute = 'laptop' | 'free_gpu' | 'paid';
export type VerdictLabel = 'GO' | 'PIVOT' | 'NO-GO' | 'INSUFFICIENT_EVIDENCE';
export type Stability = 'STABLE' | 'BORDERLINE';

// ---------------------------------------------------------------- profile

export interface StudentProfile {
  user_id: string;
  skills: string[];
  hours_per_week: number;
  weeks_available: number;
  team_size: number;
  compute: Compute;
  goal: Goal;
  interests: string[];
  /** Bumped by the server on every edit. */
  version: number;
}

// ---------------------------------------------------------------- evidence, scores, verdict

export interface EvidenceItem {
  /** "<card_id>#c<chunk index>" */
  evidence_id: string;
  card_id: string;
  quote: string;
  source: string;
  url: string;
  retrieved_at: string | null;
  card_name: string;
  kind: string;
  published_at: string | null;
  rank_score: number | null;
}

export interface DimensionScore {
  dimension: Dimension;
  score: number | null;
  confidence: number;
  evidence_ids: string[];
  features: Record<string, unknown>;
  reason: string;
  rubric_version: string;
  model: string;
  /** A scorer abstains instead of scoring when it has no evidence id to cite. */
  abstained: boolean;
}

export interface WhatIfChange {
  dimension?: Dimension | null;
  new_score?: number | null;
  effort_hours?: number | null;
  hours_per_week?: number | null;
  weeks_available?: number | null;
  team_size?: number | null;
  note?: string;
}

export interface GoOption {
  change: string;
  kind: 'score' | 'hours' | 'evidence' | 'risk' | 'duplicate';
  dimension: string | null;
  from_score: number | null;
  to_score: number | null;
  new_score: number | null;
  /** A verdict label, or "UNKNOWN" when the engine cannot compute the outcome. */
  new_verdict: string;
  new_stability: string;
}

export interface Flip {
  change: string;
  score: number;
  verdict: string;
}

export interface Sensitivity {
  runs: number;
  flipped: number;
  flips: Flip[];
}

export interface Verdict {
  idea_id: string;
  version: number;
  run_id: string;
  verdict: VerdictLabel;
  stability: Stability;
  score: number | null;
  confidence: number | null;
  /** Gate name to "pass", "fail" or "not_checked". */
  gates: Record<string, string>;
  gate_details: Record<string, string>;
  weights: Record<string, number>;
  /** Keys: T_go, T_no, floor. */
  thresholds: Record<string, number>;
  scores: DimensionScore[];
  weakest_dimension: string | null;
  what_would_make_go: GoOption[];
  sensitivity: Sensitivity;
  versions: Record<string, string>;
  reasons: string[];
  missing: string[];
}

export interface Claim {
  id: string;
  text: string;
  evidence_ids: string[];
  dimension: string | null;
}

export interface ClaimResult {
  id: string;
  supported: boolean;
  reason: string;
  missing_ids: string[];
}

// ---------------------------------------------------------------- runs, events, traces

export interface BudgetState {
  run_id: string;
  tokens: number;
  pages: number;
  steps: number;
  cost_usd: number;
  caps: Record<string, number>;
  exceeded: string[];
}

export interface TraceRecord {
  run_id: string;
  step_id: number;
  parent_step: number | null;
  agent: string;
  kind: 'tool_call' | 'llm_call' | 'decision';
  tool: string | null;
  input: unknown;
  output: unknown;
  tokens_in: number;
  tokens_out: number;
  cost_usd: number;
  latency_ms: number;
  retries: number;
  model: string | null;
  cache_hit: boolean;
  error: string | null;
  ts: string | null;
}

export type RunEventType =
  | 'state'
  | 'agent_start'
  | 'agent_end'
  | 'tool_call'
  | 'llm_call'
  | 'spend'
  | 'question'
  | 'approval_request'
  | 'result'
  | 'error'
  | 'info';

export interface RunEvent {
  type: RunEventType;
  agent: string;
  message: string;
  data: Record<string, unknown>;
  ts: string | null;
}

export interface Question {
  id: string;
  text: string;
  /** Which gate or score the answer changes. */
  why: string;
}

export interface ApprovalPrompt {
  action: string;
  message: string;
  estimate_cost_usd: number;
  estimate_pages: number;
}

export type RunKind = 'discover' | 'validate' | 'challenge' | 'whatif';
export type RunState = 'queued' | 'running' | 'waiting_answer' | 'waiting_approval' | 'done' | 'failed';

export interface RunStatus {
  run_id: string;
  kind: string;
  user_id: string;
  status: RunState;
  state: string;
  questions: Question[];
  approval: ApprovalPrompt | null;
  result: Record<string, unknown> | null;
  spend: BudgetState | null;
  error: string | null;
}

// ---------------------------------------------------------------- public API bodies (architecture.md section 4)

export interface AuthResponse {
  token: string;
  user_id: string;
}

export interface DiscoverStarted {
  run_id: string;
}

export interface ValidateStarted {
  run_id: string;
  idea_id: string;
}

export interface RunStarted {
  run_id: string;
}

export type ValidateRequest = { title: string; text: string } | { idea_id: string };
export type WhatIfRequest = { option_index: number } | WhatIfChange;

export interface ChallengeRequest {
  dimension: Dimension;
  claim?: string;
}

// ================================================================ Assumed shapes
// The contract names these endpoints and results but does not define their bodies.

/** One row of `GET /ideas`. */
export interface IdeaSummary {
  id: string;
  title: string;
  text: string;
  source: 'own' | 'generated';
  created_at: string | null;
  latest_version: number;
}

/** One row of `GET /ideas/{id}/versions`: "each with its verdict if it has one". */
export interface IdeaVersion {
  idea_id: string;
  version: number;
  title: string;
  text: string;
  /** What changed against the previous version, for example the what-if that was applied. */
  note: string;
  created_at: string | null;
  verdict: Verdict | null;
  /** The evidence the verdict cites. When absent the card falls back to the run result. */
  evidence?: EvidenceItem[];
}

export interface CompareSide {
  idea_id: string;
  title: string;
  version: number;
  verdict: Verdict;
}

/** `GET /compare?a=&b=` */
export interface CompareResult {
  a: CompareSide;
  b: CompareSide;
}

/** `RunStatus.result` of a validate or what-if run. */
export interface VerdictResult {
  idea_id: string;
  title: string;
  verdict: Verdict;
  evidence: EvidenceItem[];
}

/** One claim of a challenge, with the critic's decision: supported means it was defended. */
export type ChallengedClaim = Claim & ClaimResult;

/** `RunStatus.result` of a challenge run: the recomputed verdict plus what happened to each claim. */
export interface ChallengeResult extends VerdictResult {
  dimension: string;
  claims: ChallengedClaim[];
}

/** One ranked idea in `RunStatus.result.ideas` of a discover run. */
export interface DiscoverIdea {
  idea_id: string;
  rank: number;
  title: string;
  pitch: string;
  verdict: VerdictLabel;
  stability: Stability;
  score: number | null;
  reason: string;
}

/** `RunStatus.result` of a discover run. */
export interface DiscoverResult {
  ideas: DiscoverIdea[];
}
