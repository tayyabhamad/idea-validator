// The orchestrator's state machines (docs/architecture.md section 5), used to show progress.

export interface WorkflowStep {
  state: string;
  /** Short name for the stepper. */
  label: string;
  /** What the run is doing in this state, in plain words, for the activity feed. */
  activity: string;
  hint: string;
}

const VALIDATE: WorkflowStep[] = [
  { state: 'INTAKE', label: 'Intake', activity: 'Checking your idea', hint: 'Input check and clarifying questions' },
  { state: 'EVIDENCE', label: 'Evidence', activity: 'Gathering evidence', hint: 'Knowledge-base search, deep search if approved' },
  { state: 'SCORE', label: 'Score', activity: 'Scoring six dimensions', hint: 'Four scorers in parallel' },
  { state: 'VERDICT', label: 'Verdict', activity: 'Applying the verdict rules', hint: 'Gates, weighted score and sensitivity' },
  { state: 'CHALLENGE', label: 'Challenge', activity: 'Challenging the result', hint: 'Skeptic objects, critic keeps what is backed' },
  { state: 'CARD', label: 'Card', activity: 'Preparing the verdict card', hint: 'Store and publish the result' },
  { state: 'DONE', label: 'Done', activity: 'Finished', hint: '' },
];

const DISCOVER: WorkflowStep[] = [
  { state: 'REQUEST', label: 'Request', activity: 'Reading your profile and wish', hint: 'Profile and wish' },
  { state: 'NICHES', label: 'Niches', activity: 'Finding niches that fit you', hint: 'Matching niches and gaps' },
  { state: 'IDEATE', label: 'Ideate', activity: 'Generating ideas', hint: 'Up to three rounds of ideas' },
  { state: 'GAP_ANALYSIS', label: 'Gap analysis', activity: 'Looking for gaps', hint: 'Complaints and missing features' },
  { state: 'SKEPTIC', label: 'Skeptic', activity: 'Arguing against each idea', hint: 'Arguments against each idea' },
  { state: 'CRITIC', label: 'Critic', activity: 'Checking the objections', hint: 'Ideas with a fatal, backed objection are dropped' },
  {
    state: 'VALIDATE_SURVIVORS',
    label: 'Validate survivors',
    activity: 'Validating the surviving ideas',
    hint: 'Evidence, scores and verdict for each',
  },
  { state: 'RANK', label: 'Rank', activity: 'Ranking the results', hint: 'Order by verdict and score' },
  { state: 'DONE', label: 'Done', activity: 'Finished', hint: '' },
];

// A what-if is a Validate run with one step in front: the change becomes the next version of the idea.
const WHATIF: WorkflowStep[] = [
  {
    state: 'APPLY_CHANGE',
    label: 'Apply change',
    activity: 'Applying your change',
    hint: 'The change becomes the next version of the idea',
  },
  ...VALIDATE,
];

const CHALLENGE: WorkflowStep[] = [
  { state: 'LOAD_VERDICT', label: 'Load verdict', activity: 'Loading the stored verdict', hint: 'The stored verdict and its evidence' },
  {
    state: 'CHALLENGE',
    label: 'Challenge',
    activity: 'Challenging the score',
    hint: 'Skeptic objects, critic keeps what is backed, the engine recomputes',
  },
  { state: 'CARD', label: 'Card', activity: 'Preparing the verdict card', hint: 'Store and publish the result' },
  { state: 'DONE', label: 'Done', activity: 'Finished', hint: '' },
];

const WORKFLOWS: Record<string, WorkflowStep[]> = { validate: VALIDATE, discover: DISCOVER, whatif: WHATIF, challenge: CHALLENGE };

/** The steps for a run kind, or an empty list for a kind this page does not know. */
export function workflowSteps(kind: string): WorkflowStep[] {
  return WORKFLOWS[kind] ?? [];
}

/** The step of any workflow that has this state name. The run kind is tried first. */
export function findStep(state: string, kind = ''): WorkflowStep | undefined {
  const own = workflowSteps(kind).find((step) => step.state === state);
  if (own) return own;
  for (const steps of Object.values(WORKFLOWS)) {
    const hit = steps.find((step) => step.state === state);
    if (hit) return hit;
  }
  return undefined;
}

export const RUN_KIND_LABELS: Record<string, string> = {
  discover: 'Discover',
  validate: 'Validate',
  challenge: 'Challenge',
  whatif: 'What-if',
};

/** The heading of the live panel for each run kind. */
export const RUN_KIND_TITLES: Record<string, string> = {
  discover: 'Discovering ideas',
  validate: 'Validating your idea',
  challenge: 'Challenging a score',
  whatif: 'Applying a what-if',
};

export const RUN_STATUS_LABELS: Record<string, string> = {
  queued: 'Queued',
  running: 'Running',
  waiting_answer: 'Waiting for your answers',
  waiting_approval: 'Waiting for your approval',
  done: 'Done',
  failed: 'Failed',
};
