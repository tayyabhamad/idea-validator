// Typed mock data that follows ivcommon/schemas.py. Used by the component tests and by the
// development mock gateway (mock/plugin.ts). Never imported by code that ships.

import { DIMENSIONS } from '../api/types.ts';
import type {
  ApprovalPrompt,
  BudgetState,
  ChallengeResult,
  CompareCell,
  CompareResult,
  CompareSide,
  Dimension,
  DiscoverIdea,
  EvidenceItem,
  IdeaSummary,
  IdeaVersion,
  LatestVerdict,
  Question,
  RunEvent,
  RunStatus,
  StudentProfile,
  TraceRecord,
  Verdict,
} from '../api/types.ts';
import { borderlineGo, challenged, insufficient, noGoHours, stableGoV2 } from './verdicts.ts';

export * from './verdicts.ts';

export const profile: StudentProfile = {
  user_id: 'u-demo',
  skills: ['python', 'react', 'sql'],
  hours_per_week: 10,
  weeks_available: 12,
  team_size: 2,
  compute: 'laptop',
  goal: 'portfolio',
  interests: ['developer tools', 'education'],
  version: 3,
};

function item(evidence_id: string, source: string, card_name: string, quote: string, kind = 'product'): EvidenceItem {
  const card_id = evidence_id.split('#')[0] ?? evidence_id;
  return {
    evidence_id,
    card_id,
    quote,
    source,
    url: `https://example.org/${source}/${card_id}`,
    retrieved_at: '2026-12-01T09:30:00Z',
    card_name,
    kind,
    published_at: '2026-08-14',
    rank_score: 0.82,
  };
}

/** Every evidence id the verdict fixtures cite. */
export const evidence: EvidenceItem[] = [
  item('hn-4411#c0', 'hackernews', 'Ask: how do you run office hours?', 'We lose track of who asked first, every single week.', 'complaint'),
  item('gh-9021#c2', 'github', 'queue-bot issues', 'Students keep asking for a way to see their place in line.', 'complaint'),
  item('yc-310#c1', 'yc', 'DeskLine', 'Course staff told us the spreadsheet queue breaks past thirty students.'),
  item('yc-310#c0', 'yc', 'DeskLine', 'DeskLine is a help-desk queue for university courses.'),
  item('ph-778#c1', 'producthunt', 'StudyBuddy', 'StudyBuddy matches students with tutors and books sessions.'),
  item('ph-778#c3', 'producthunt', 'StudyBuddy', 'There is no view for staff to triage questions by topic.'),
  item('gh-9021#c0', 'github', 'queue-bot', 'A chat bot that keeps a first-come queue. No topic grouping.'),
  item('gh-1200#c1', 'github', 'realtime-starter', 'A websocket queue with auth took our team about five weeks.'),
  item('hn-5120#c0', 'hackernews', 'Chat API pricing change', 'The free tier of the chat API was cut without notice last year.', 'complaint'),
  item('gh-1200#c0', 'github', 'realtime-starter', 'Covers websockets, auth and a small vector index.'),
];

export const questions: Question[] = [
  {
    id: 'q1',
    text: 'Who is the first user: students, teaching assistants or instructors?',
    why: 'The duplicate gate compares products built for the same user.',
  },
  {
    id: 'q2',
    text: 'Does the first version need accounts from a university login system?',
    why: 'It changes the build effort, which the feasibility gate compares with your hours.',
  },
];

export const approval: ApprovalPrompt = {
  action: 'deep_search',
  message: 'The knowledge base has 4 evidence items for this idea and 6 are needed. A deep search can look for more.',
  estimate_cost_usd: 0.02,
  estimate_pages: 12,
};

export function budget(run_id: string, tokens: number, pages: number, cost_usd: number): BudgetState {
  return {
    run_id,
    tokens,
    pages,
    steps: 0,
    cost_usd,
    caps: { tokens: 80000, pages: 25, steps: 120, cost_usd: 0.05 },
    exceeded: [],
  };
}

export function runStatus(overrides: Partial<RunStatus> = {}): RunStatus {
  return {
    run_id: 'run-validate-1',
    kind: 'validate',
    user_id: 'u-demo',
    status: 'running',
    state: 'INTAKE',
    questions: [],
    approval: null,
    result: null,
    spend: null,
    error: null,
    ...overrides,
  };
}

export function event(type: RunEvent['type'], agent: string, message: string, data: Record<string, unknown> = {}): RunEvent {
  return { type, agent, message, data, ts: '2026-12-04T10:00:00Z' };
}

/** A short validate run as the orchestrator and the tracer would emit it. */
export const validateEvents: RunEvent[] = [
  event('state', 'orchestrator', 'INTAKE', { state: 'INTAKE' }),
  event('state', 'orchestrator', 'EVIDENCE', { state: 'EVIDENCE' }),
  event('agent_start', 'demand_pain', 'started'),
  event('tool_call', 'demand_pain', 'kb.search', {
    step_id: 3,
    tool: 'kb.search',
    model: null,
    tokens_in: 0,
    tokens_out: 0,
    cost_usd: 0,
    latency_ms: 84,
    cache_hit: true,
    error: null,
  }),
  event('llm_call', 'demand_pain', 'llm_call', {
    step_id: 4,
    tool: null,
    model: 'scorer-ft-v1',
    tokens_in: 1200,
    tokens_out: 180,
    cost_usd: 0.0021,
    latency_ms: 950,
    cache_hit: false,
    error: null,
  }),
  event('spend', 'orchestrator', 'spend', { tokens: 1380, pages: 2, cost_usd: 0.0021 }),
  event('agent_end', 'demand_pain', 'finished'),
  event('state', 'orchestrator', 'VERDICT', { state: 'VERDICT' }),
];

export const trace: TraceRecord[] = [
  {
    run_id: 'run-validate-1',
    step_id: 1,
    parent_step: null,
    agent: 'orchestrator',
    kind: 'decision',
    tool: null,
    input: 'INTAKE',
    output: 'EVIDENCE',
    tokens_in: 0,
    tokens_out: 0,
    cost_usd: 0,
    latency_ms: 12,
    retries: 0,
    model: null,
    cache_hit: false,
    error: null,
    ts: '2026-12-04T10:00:00Z',
  },
  {
    run_id: 'run-validate-1',
    step_id: 2,
    parent_step: 1,
    agent: 'demand_pain',
    kind: 'tool_call',
    tool: 'kb.search',
    input: { query: 'office hours queue' },
    output: { items: 8 },
    tokens_in: 0,
    tokens_out: 0,
    cost_usd: 0,
    latency_ms: 84,
    retries: 0,
    model: null,
    cache_hit: true,
    error: null,
    ts: '2026-12-04T10:00:01Z',
  },
  {
    run_id: 'run-validate-1',
    step_id: 3,
    parent_step: 1,
    agent: 'demand_pain',
    kind: 'llm_call',
    tool: null,
    input: null,
    output: null,
    tokens_in: 1200,
    tokens_out: 180,
    cost_usd: 0.0021,
    latency_ms: 950,
    retries: 0,
    model: 'scorer-ft-v1',
    cache_hit: false,
    error: null,
    ts: '2026-12-04T10:00:02Z',
  },
  {
    run_id: 'run-validate-1',
    step_id: 4,
    parent_step: 1,
    agent: 'risk',
    kind: 'tool_call',
    tool: 'tools.fetch',
    input: { url: 'https://example.org/terms' },
    output: null,
    tokens_in: 0,
    tokens_out: 0,
    cost_usd: 0,
    latency_ms: 30000,
    retries: 2,
    model: null,
    cache_hit: false,
    error: 'TimeoutError: fetch timed out after 30 s',
    ts: '2026-12-04T10:00:33Z',
  },
];

/** The short form of a verdict that `GET /ideas` carries for each idea. */
export function latestVerdict(verdict: Verdict): LatestVerdict {
  const { version, verdict: label, stability, score, confidence } = verdict;
  return { version, verdict: label, stability, score, confidence };
}

/** Rows of `GET /ideas`. The text of an idea is not in this list: it is on its versions. */
export const ideas: IdeaSummary[] = [
  {
    id: 'idea-1',
    title: 'Office hours queue for course staff',
    source: 'own',
    created_at: '2026-12-02T14:05:00Z',
    latest_version: 2,
    latest_verdict: latestVerdict(stableGoV2),
  },
  {
    id: 'idea-2',
    title: 'Lab equipment booking with usage forecasts',
    source: 'generated',
    created_at: '2026-12-03T09:40:00Z',
    latest_version: 1,
    latest_verdict: latestVerdict(insufficient),
  },
  {
    id: 'idea-3',
    title: 'Campus-wide tutoring marketplace',
    source: 'own',
    created_at: '2026-12-03T16:20:00Z',
    latest_version: 1,
    latest_verdict: latestVerdict(noGoHours),
  },
];

export const ideaTexts: Record<string, string> = {
  'idea-1':
    'A shared queue for course office hours that groups student questions by topic, so teaching assistants answer one topic at a time.',
  // Written the way Discover stores a generated idea: labelled parts and evidence references.
  'idea-2':
    'Book shared lab equipment and see busy weeks before they happen [card_3f9a21c0#c1]. ' +
    'Target user: lab managers and research students. ' +
    'Core features: calendar booking per instrument; usage forecast from past bookings; reminders before a slot [card_3f9a21c0#c4]. ' +
    'Complaints it answers: double bookings on shared machines [card_3f9a21c0#c1]; no way to plan around busy weeks. ' +
    'Estimated build effort: about 90 hours.',
  'idea-3': 'A marketplace with payments, scheduling, video calls and reviews for every course on campus.',
};

function version(idea: IdeaSummary, verdict: Verdict | null, change_note = '', created_at = idea.created_at): IdeaVersion {
  return {
    idea_id: idea.id,
    version: verdict?.version ?? 1,
    title: idea.title,
    text: ideaTexts[idea.id] ?? '',
    change_note,
    created_at,
    verdict,
  };
}

const [ideaOne, ideaTwo, ideaThree] = ideas as [IdeaSummary, IdeaSummary, IdeaSummary];

/** Rows of `GET /ideas/{id}/versions`. The evidence of a verdict is in the result of its run. */
export const versions: Record<string, IdeaVersion[]> = {
  'idea-1': [
    version(ideaOne, borderlineGo),
    version(ideaOne, stableGoV2, 'What-if applied: competition 2 to 3', '2026-12-02T15:10:00Z'),
  ],
  'idea-2': [version(ideaTwo, insufficient)],
  'idea-3': [version(ideaThree, noGoHours)],
};

function compareSide(idea: IdeaSummary, verdict: Verdict | null): CompareSide {
  const short = verdict ? latestVerdict(verdict) : { version: null, verdict: null, stability: null, score: null, confidence: null };
  return { idea_id: idea.id, title: idea.title, ...short };
}

function compareCell(verdict: Verdict | null, dimension: Dimension): CompareCell {
  const score = verdict?.scores.find((item) => item.dimension === dimension && !item.abstained);
  return score ? { score: score.score, confidence: score.confidence } : { score: null, confidence: null };
}

/** `GET /compare` as the gateway builds it from the latest verdict of each idea. */
export function comparison(a: IdeaSummary, verdictA: Verdict | null, b: IdeaSummary, verdictB: Verdict | null): CompareResult {
  return {
    a: compareSide(a, verdictA),
    b: compareSide(b, verdictB),
    dimensions: DIMENSIONS.map((dimension) => {
      const left = compareCell(verdictA, dimension);
      const right = compareCell(verdictB, dimension);
      const delta = left.score !== null && right.score !== null ? right.score - left.score : null;
      return { dimension, a: left, b: right, delta };
    }),
  };
}

export const compareResult: CompareResult = comparison(ideaOne, stableGoV2, ideaThree, noGoHours);

export const discoverIdeas: DiscoverIdea[] = [
  {
    idea_id: 'idea-1',
    rank: 1,
    title: ideaOne.title,
    pitch: 'Group office-hour questions by topic so staff answer each topic once.',
    verdict: 'GO',
    stability: 'BORDERLINE',
    score: 70.5,
    reason: 'Strong feasibility and learning value. Competition is the weakest dimension.',
  },
  {
    idea_id: 'idea-3',
    rank: 2,
    title: ideaThree.title,
    pitch: 'One marketplace for tutoring in every course.',
    verdict: 'NO-GO',
    stability: 'STABLE',
    score: null,
    reason: 'Feasibility gate failed: needs about 420 h, 240 h available.',
  },
  {
    idea_id: 'idea-2',
    rank: 3,
    title: ideaTwo.title,
    pitch: 'Booking plus a forecast of busy weeks [card_3f9a21c0#c1].',
    verdict: 'INSUFFICIENT_EVIDENCE',
    stability: 'STABLE',
    score: null,
    reason: 'Only 2 independent sources on 1 platform.',
  },
];

export const challengeResult: ChallengeResult = {
  idea_id: 'idea-1',
  title: ideaOne.title,
  verdict: challenged,
  evidence,
  dimension: 'demand_pain',
  claims: [
    {
      id: 'c1',
      text: 'Fourteen complaints across three platforms describe the same pain.',
      evidence_ids: ['hn-4411#c0', 'gh-9021#c2'],
      dimension: 'demand_pain',
      supported: true,
      reason: 'Both cited items describe losing track of the queue.',
      missing_ids: [],
    },
    {
      id: 'c2',
      text: 'The complaints come from course staff, the target user.',
      evidence_ids: ['yc-310#c1'],
      dimension: 'demand_pain',
      supported: false,
      reason: 'Two of the complaints are from students, a different user group.',
      missing_ids: [],
    },
  ],
};
