// Development only: an in-memory stand-in for the gateway, mounted on /api by the Vite dev
// server when API_PROXY_TARGET is not set. It answers with the shapes the real gateway returns
// (docs/architecture.md section 4, src/api/types.ts), so the interface can be used without it.
// It is never part of the build.

import { randomUUID } from 'node:crypto';
import type { IncomingMessage, ServerResponse } from 'node:http';

import type { Plugin } from 'vite';

import type {
  DiscoverIdea,
  IdeaSummary,
  IdeaVersion,
  RunEvent,
  RunStatus,
  StudentProfile,
  TraceRecord,
  Verdict,
} from '../src/api/types.ts';
import * as fx from '../src/mocks/fixtures.ts';

type Json = Record<string, unknown>;

interface Step {
  /** Milliseconds to wait before this step. */
  wait?: number;
  event?: RunEvent;
  /** Stop here until the user answers or decides. */
  pause?: 'answer' | 'approval';
  /** Runs when the step is reached, for example to store the result. */
  run?: (run: Run) => void;
}

interface Run {
  status: RunStatus;
  events: { id: number; event: RunEvent }[];
  listeners: Set<() => void>;
  steps: Step[];
  next: number;
  approved: boolean | null;
}

const token = `mock-${randomUUID()}`;
const runs = new Map<string, Run>();
const ideas = new Map<string, IdeaSummary>(fx.ideas.map((idea) => [idea.id, { ...idea }]));
const texts = new Map<string, string>(Object.entries(fx.ideaTexts));
const versions = new Map<string, IdeaVersion[]>(Object.entries(fx.versions).map(([id, list]) => [id, [...list]]));
let profile: StudentProfile = { ...fx.profile };
let counter = 100;

function nextId(prefix: string): string {
  counter += 1;
  return `${prefix}-${counter}`;
}

function emit(run: Run, event: RunEvent): void {
  run.events.push({ id: run.events.length + 1, event: { ...event, ts: new Date().toISOString() } });
  if (event.type === 'state' && typeof event.data.state === 'string') run.status.state = event.data.state;
  run.listeners.forEach((listener) => listener());
}

function advance(run: Run): void {
  const step = run.steps[run.next];
  if (!step) return;
  setTimeout(() => {
    run.next += 1;
    step.run?.(run);
    if (step.event) emit(run, step.event);
    if (step.pause) {
      run.status.status = step.pause === 'answer' ? 'waiting_answer' : 'waiting_approval';
      run.listeners.forEach((listener) => listener());
      return;
    }
    advance(run);
  }, step.wait ?? 350);
}

function startRun(kind: string, steps: Step[]): Run {
  const run: Run = {
    status: fx.runStatus({ run_id: nextId(`run-${kind}`), kind, status: 'running', state: '' }),
    events: [],
    listeners: new Set(),
    steps,
    next: 0,
    approved: null,
  };
  runs.set(run.status.run_id, run);
  advance(run);
  return run;
}

// ---------------------------------------------------------------- scripted steps

const state = (name: string): Step => ({ event: fx.event('state', 'orchestrator', name, { state: name }) });
const agentStart = (agent: string): Step => ({ wait: 150, event: fx.event('agent_start', agent, 'started') });
const agentEnd = (agent: string): Step => ({ wait: 150, event: fx.event('agent_end', agent, 'finished') });

function toolCall(agent: string, tool: string, latency_ms: number, cache_hit = false): Step {
  return {
    event: fx.event('tool_call', agent, tool, {
      tool,
      model: null,
      tokens_in: 0,
      tokens_out: 0,
      cost_usd: 0,
      latency_ms,
      cache_hit,
      error: null,
    }),
  };
}

const SCORERS = ['demand_pain', 'competition_differentiation', 'feasibility_learning', 'risk'];

function llmCall(agent: string, tokens_in: number, tokens_out: number, cost_usd: number): Step {
  return {
    wait: 500,
    event: fx.event('llm_call', agent, 'llm_call', {
      tool: null,
      model: SCORERS.includes(agent) ? 'scorer-ft-v1' : 'agent-tier',
      tokens_in,
      tokens_out,
      cost_usd,
      latency_ms: 900,
      cache_hit: false,
      error: null,
    }),
  };
}

function spend(tokens: number, pages: number, cost_usd: number): Step {
  return {
    wait: 50,
    run: (run) => {
      run.status.spend = fx.budget(run.status.run_id, tokens, pages, cost_usd);
    },
    event: fx.event('spend', 'orchestrator', 'spend', { ...fx.budget('', tokens, pages, cost_usd) }),
  };
}

function finish(result: (run: Run) => Json): Step[] {
  return [
    state('DONE'),
    {
      wait: 100,
      run: (run) => {
        run.status.status = 'done';
        run.status.result = result(run);
      },
      event: fx.event('result', 'orchestrator', 'The run finished.'),
    },
  ];
}

function scoring(): Step[] {
  return [
    state('SCORE'),
    ...SCORERS.map(agentStart),
    ...SCORERS.flatMap((agent, index) => [toolCall(agent, 'kb.search', 70 + index * 15, index % 2 === 0), llmCall(agent, 1100, 170, 0.002)]),
    spend(9800, 2, 0.011),
    ...SCORERS.map(agentEnd),
    state('VERDICT'),
    toolCall('orchestrator', 'verdict', 6),
    state('CHALLENGE'),
    agentStart('skeptic'),
    llmCall('skeptic', 1500, 260, 0.003),
    agentEnd('skeptic'),
    toolCall('critic', 'critic.check', 320),
    spend(12400, 2, 0.015),
    state('CARD'),
  ];
}

function storeVerdict(ideaId: string, verdict: Verdict, change_note: string): void {
  const idea = ideas.get(ideaId);
  if (!idea) return;
  const list = versions.get(ideaId) ?? [];
  const entry: IdeaVersion = {
    idea_id: ideaId,
    version: verdict.version,
    title: idea.title,
    text: texts.get(ideaId) ?? '',
    change_note,
    created_at: new Date().toISOString(),
    verdict,
  };
  versions.set(ideaId, [...list.filter((item) => item.version !== verdict.version), entry]);
  idea.latest_version = Math.max(idea.latest_version, verdict.version);
  idea.latest_verdict = fx.latestVerdict(verdict);
}

/** A run that finished before this server started: the stored verdict and the evidence it cites. */
function storedRun(runId: string): RunStatus | null {
  for (const list of versions.values()) {
    const hit = list.find((item) => item.verdict?.run_id === runId);
    if (!hit?.verdict) continue;
    const result = { idea_id: hit.idea_id, title: hit.title, version: hit.version, verdict: hit.verdict, evidence: fx.evidence };
    return fx.runStatus({ run_id: runId, status: 'done', state: 'DONE', result });
  }
  return null;
}

function validateSteps(ideaId: string): Step[] {
  const idea = ideas.get(ideaId);
  const title = idea?.title ?? 'Idea';
  return [
    state('INTAKE'),
    toolCall('orchestrator', 'critic.guard_input', 40),
    {
      pause: 'answer',
      run: (run) => {
        run.status.questions = fx.questions;
      },
      event: fx.event('question', 'orchestrator', 'Two questions would change a gate or a score.'),
    },
    state('EVIDENCE'),
    toolCall('orchestrator', 'kb.search', 95),
    spend(900, 0, 0.001),
    {
      pause: 'approval',
      run: (run) => {
        run.status.approval = fx.approval;
      },
      event: fx.event('approval_request', 'orchestrator', fx.approval.message),
    },
    {
      wait: 100,
      run: (run) => {
        // After a decline the run goes on with thin evidence and ends as INSUFFICIENT_EVIDENCE.
        if (run.approved) {
          run.steps.splice(run.next, 0, agentStart('scout'), toolCall('scout', 'tools.fetch', 640), toolCall('scout', 'tools.fetch', 580), spend(2100, 2, 0.004), agentEnd('scout'));
        }
      },
      event: fx.event('info', 'orchestrator', 'Decision recorded.'),
    },
    ...scoring(),
    ...finish((run) => {
      const base = run.approved ? fx.borderlineGo : fx.insufficient;
      const verdict: Verdict = { ...base, idea_id: ideaId, version: 1, run_id: run.status.run_id };
      storeVerdict(ideaId, verdict, '');
      return { idea_id: ideaId, title, verdict, evidence: fx.evidence };
    }),
  ];
}

function discoverSteps(): Step[] {
  const result: DiscoverIdea[] = fx.discoverIdeas;
  return [
    state('REQUEST'),
    state('NICHES'),
    toolCall('analyst', 'analyst.match', 110),
    state('IDEATE'),
    agentStart('ideator'),
    llmCall('ideator', 2400, 900, 0.006),
    agentEnd('ideator'),
    state('GAP_ANALYSIS'),
    llmCall('gap_analyst', 2100, 500, 0.005),
    spend(5900, 0, 0.011),
    state('SKEPTIC'),
    llmCall('skeptic', 1900, 420, 0.004),
    state('CRITIC'),
    toolCall('critic', 'critic.check', 300),
    { event: fx.event('info', 'critic', 'Two of five ideas dropped: each had an evidence-backed fatal objection.') },
    state('VALIDATE_SURVIVORS'),
    ...scoring().filter((step) => step.event?.type !== 'state'),
    spend(31000, 4, 0.041),
    state('RANK'),
    ...finish(() => ({ ideas: result })),
  ];
}

/** The verdict after one "what would make this GO" option. Only score options are worked out. */
function applyOption(base: Verdict | null | undefined, optionIndex: unknown): Verdict {
  const option = typeof optionIndex === 'number' ? base?.what_would_make_go[optionIndex] : undefined;
  if (!base || !option || option.kind !== 'score' || option.to_score === null || option.new_score === null) {
    return fx.stableGoV2;
  }
  const score = option.new_score;
  const toScore = option.to_score;
  return {
    ...fx.stableGoV2,
    score,
    scores: base.scores.map((item) => (item.dimension === option.dimension ? { ...item, score: toScore } : item)),
    reasons: fx.stableGoV2.reasons.map((reason) => reason.replace(String(fx.stableGoV2.score), String(score))),
  };
}

function followUpSteps(kind: 'whatif' | 'challenge', ideaId: string, optionIndex?: unknown): Step[] {
  const idea = ideas.get(ideaId);
  const latest = (versions.get(ideaId) ?? []).at(-1);
  const version = latest?.version ?? 1;
  if (kind === 'whatif') {
    return [
      state('APPLY_CHANGE'),
      state('INTAKE'),
      state('EVIDENCE'),
      state('SCORE'),
      agentStart('competition_differentiation'),
      toolCall('competition_differentiation', 'kb.search', 80, true),
      llmCall('competition_differentiation', 1100, 170, 0.002),
      agentEnd('competition_differentiation'),
      spend(1270, 0, 0.002),
      state('VERDICT'),
      toolCall('orchestrator', 'verdict', 5),
      state('CHALLENGE'),
      state('CARD'),
      ...finish((run) => {
        const next = applyOption(latest?.verdict, optionIndex);
        const verdict: Verdict = { ...next, idea_id: ideaId, version: version + 1, run_id: run.status.run_id };
        storeVerdict(ideaId, verdict, 'What-if applied');
        return { idea_id: ideaId, title: idea?.title ?? '', verdict, evidence: fx.evidence };
      }),
    ];
  }
  return [
    state('LOAD_VERDICT'),
    state('CHALLENGE'),
    agentStart('skeptic'),
    llmCall('skeptic', 1500, 260, 0.003),
    agentEnd('skeptic'),
    toolCall('critic', 'critic.check', 320),
    spend(1760, 0, 0.003),
    toolCall('orchestrator', 'verdict', 6),
    state('CARD'),
    ...finish((run) => {
      const verdict: Verdict = { ...fx.challenged, idea_id: ideaId, version, run_id: run.status.run_id };
      storeVerdict(ideaId, verdict, 'Recomputed after a challenge');
      return { ...fx.challengeResult, idea_id: ideaId, title: idea?.title ?? '', verdict };
    }),
  ];
}

// ---------------------------------------------------------------- HTTP

function send(res: ServerResponse, status: number, body: unknown): void {
  res.writeHead(status, { 'Content-Type': 'application/json', 'Cache-Control': 'no-store' });
  res.end(JSON.stringify(body));
}

async function readBody(req: IncomingMessage): Promise<Json> {
  const chunks: Buffer[] = [];
  for await (const chunk of req) chunks.push(chunk as Buffer);
  if (chunks.length === 0) return {};
  try {
    const value: unknown = JSON.parse(Buffer.concat(chunks).toString('utf8'));
    return typeof value === 'object' && value !== null ? (value as Json) : {};
  } catch {
    return {};
  }
}

function streamEvents(req: IncomingMessage, res: ServerResponse, run: Run): void {
  res.writeHead(200, { 'Content-Type': 'text/event-stream', 'Cache-Control': 'no-store', Connection: 'keep-alive' });
  res.write('retry: 1000\n\n');
  let sent = Number(req.headers['last-event-id']) || 0;
  const flush = () => {
    for (const { id, event } of run.events) {
      if (id <= sent) continue;
      res.write(`id: ${id}\ndata: ${JSON.stringify(event)}\n\n`);
      sent = id;
    }
    if (run.status.status === 'done' || run.status.status === 'failed') {
      run.listeners.delete(flush);
      clearInterval(heartbeat);
      res.end();
    }
  };
  const heartbeat = setInterval(() => res.write(': keep-alive\n\n'), 15000);
  run.listeners.add(flush);
  req.on('close', () => {
    run.listeners.delete(flush);
    clearInterval(heartbeat);
  });
  flush();
}

function traceOf(run: Run): TraceRecord[] {
  return run.events
    .filter(({ event }) => event.type === 'tool_call' || event.type === 'llm_call')
    .map(({ event }, index) => {
      const data = event.data as Partial<TraceRecord>;
      return {
        run_id: run.status.run_id,
        step_id: index + 1,
        parent_step: null,
        agent: event.agent,
        kind: event.type === 'llm_call' ? 'llm_call' : 'tool_call',
        tool: data.tool ?? null,
        input: null,
        output: null,
        tokens_in: data.tokens_in ?? 0,
        tokens_out: data.tokens_out ?? 0,
        cost_usd: data.cost_usd ?? 0,
        latency_ms: data.latency_ms ?? 0,
        retries: 0,
        model: data.model ?? null,
        cache_hit: data.cache_hit ?? false,
        error: null,
        ts: event.ts,
      };
    });
}

async function handle(req: IncomingMessage, res: ServerResponse): Promise<void> {
  const url = new URL(req.url ?? '/', 'http://mock');
  const method = req.method ?? 'GET';
  const parts = url.pathname.split('/').filter(Boolean).map(decodeURIComponent);
  const route = `${method} /${parts.join('/')}`;

  if (route === 'POST /auth/register' || route === 'POST /auth/login') {
    const body = await readBody(req);
    if (typeof body.email !== 'string' || typeof body.password !== 'string' || !body.password) {
      return send(res, 422, { detail: 'email and password are required' });
    }
    return send(res, 200, { token, user_id: profile.user_id });
  }
  if (req.headers.authorization !== `Bearer ${token}`) return send(res, 401, { detail: 'not authenticated' });

  if (route === 'GET /profile') return send(res, 200, profile);
  if (route === 'PUT /profile') {
    profile = { ...profile, ...((await readBody(req)) as Partial<StudentProfile>), user_id: profile.user_id, version: profile.version + 1 };
    return send(res, 200, profile);
  }
  if (route === 'POST /discover') return send(res, 200, { run_id: startRun('discover', discoverSteps()).status.run_id });
  if (route === 'POST /validate') {
    const body = await readBody(req);
    let ideaId = typeof body.idea_id === 'string' ? body.idea_id : '';
    if (!ideaId) {
      if (typeof body.title !== 'string' || typeof body.text !== 'string' || body.text.length < 20 || body.text.length > 2000) {
        return send(res, 422, { detail: [{ loc: ['body', 'text'], msg: 'text must be 20 to 2000 characters' }] });
      }
      ideaId = nextId('idea');
      ideas.set(ideaId, { id: ideaId, title: body.title, source: 'own', created_at: new Date().toISOString(), latest_version: 1, latest_verdict: null });
      texts.set(ideaId, body.text);
    } else if (!ideas.has(ideaId)) {
      return send(res, 404, { detail: 'idea not found' });
    }
    return send(res, 200, { run_id: startRun('validate', validateSteps(ideaId)).status.run_id, idea_id: ideaId });
  }
  if (route === 'GET /ideas') return send(res, 200, [...ideas.values()]);
  if (route === 'GET /compare') {
    // Like the gateway: the latest verdict of each idea, and null fields for an idea without one.
    const [a, b] = ['a', 'b'].map((key) => {
      const idea = ideas.get(url.searchParams.get(key) ?? '');
      const latest = idea ? (versions.get(idea.id) ?? []).filter((item) => item.verdict).at(-1) : undefined;
      return idea ? { idea, verdict: latest?.verdict ?? null } : null;
    });
    if (!a || !b) return send(res, 404, { detail: 'idea not found' });
    return send(res, 200, fx.comparison(a.idea, a.verdict, b.idea, b.verdict));
  }

  const [scope, id, action] = parts;
  if (scope === 'ideas' && id) {
    if (!ideas.has(id)) return send(res, 404, { detail: 'idea not found' });
    if (route.startsWith('GET') && action === 'versions') return send(res, 200, versions.get(id) ?? []);
    if (route.startsWith('POST') && (action === 'whatif' || action === 'challenge')) {
      const body = await readBody(req);
      return send(res, 200, { run_id: startRun(action, followUpSteps(action, id, body.option_index)).status.run_id });
    }
  }
  if (scope === 'runs' && id) {
    const run = runs.get(id);
    if (!run) {
      // A run from before this server started: its stored status, and the sample trace for its records.
      if (method === 'GET' && action === 'trace' && storedRun(id)) return send(res, 200, fx.trace.map((record) => ({ ...record, run_id: id })));
      const stored = method === 'GET' && !action ? storedRun(id) : null;
      return stored ? send(res, 200, stored) : send(res, 404, { detail: 'run not found' });
    }
    if (method === 'GET' && !action) return send(res, 200, run.status);
    if (method === 'GET' && action === 'events') return streamEvents(req, res, run);
    if (method === 'GET' && action === 'trace') return send(res, 200, traceOf(run));
    if (method === 'POST' && (action === 'answer' || action === 'approve')) {
      const body = await readBody(req);
      const waitingFor = action === 'answer' ? 'waiting_answer' : 'waiting_approval';
      if (run.status.status !== waitingFor) return send(res, 409, { detail: `the run is not ${waitingFor}` });
      if (action === 'approve') run.approved = body.approve === true;
      run.status = { ...run.status, status: 'running', questions: [], approval: null };
      advance(run);
      return send(res, 200, run.status);
    }
  }
  return send(res, 404, { detail: `no mock for ${route}` });
}

export function mockGateway(): Plugin {
  return {
    name: 'mock-gateway',
    apply: 'serve',
    configureServer(server) {
      server.config.logger.info('  mock gateway on /api (API_PROXY_TARGET is not set)');
      server.middlewares.use('/api', (req, res) => {
        handle(req, res).catch((error: unknown) => send(res, 500, { detail: String(error) }));
      });
    },
  };
}
