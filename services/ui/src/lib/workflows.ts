// The orchestrator's state machines (docs/architecture.md section 5), used to show progress.

export interface WorkflowStep {
  state: string;
  label: string;
  hint: string;
}

const VALIDATE: WorkflowStep[] = [
  { state: 'INTAKE', label: 'Intake', hint: 'Input check and clarifying questions' },
  { state: 'EVIDENCE', label: 'Evidence', hint: 'Knowledge-base search, deep search if approved' },
  { state: 'SCORE', label: 'Score', hint: 'Four scorers in parallel' },
  { state: 'VERDICT', label: 'Verdict', hint: 'Gates, weighted score and sensitivity' },
  { state: 'CHALLENGE', label: 'Challenge', hint: 'Skeptic objects, critic keeps what is backed' },
  { state: 'CARD', label: 'Card', hint: 'Store and publish the result' },
  { state: 'DONE', label: 'Done', hint: '' },
];

const DISCOVER: WorkflowStep[] = [
  { state: 'REQUEST', label: 'Request', hint: 'Profile and wish' },
  { state: 'NICHES', label: 'Niches', hint: 'Matching niches and gaps' },
  { state: 'IDEATE', label: 'Ideate', hint: 'Up to three rounds of ideas' },
  { state: 'GAP_ANALYSIS', label: 'Gap analysis', hint: 'Complaints and missing features' },
  { state: 'SKEPTIC', label: 'Skeptic', hint: 'Arguments against each idea' },
  { state: 'CRITIC', label: 'Critic', hint: 'Ideas with a fatal, backed objection are dropped' },
  { state: 'VALIDATE_SURVIVORS', label: 'Validate survivors', hint: 'Evidence, scores and verdict for each' },
  { state: 'RANK', label: 'Rank', hint: 'Order by verdict and score' },
  { state: 'DONE', label: 'Done', hint: '' },
];

// A what-if is a Validate run with one step in front: the change becomes the next version of the idea.
const WHATIF: WorkflowStep[] = [
  { state: 'APPLY_CHANGE', label: 'Apply change', hint: 'The change becomes the next version of the idea' },
  ...VALIDATE,
];

const CHALLENGE: WorkflowStep[] = [
  { state: 'LOAD_VERDICT', label: 'Load verdict', hint: 'The stored verdict and its evidence' },
  { state: 'CHALLENGE', label: 'Challenge', hint: 'Skeptic objects, critic keeps what is backed, the engine recomputes' },
  { state: 'CARD', label: 'Card', hint: 'Store and publish the result' },
  { state: 'DONE', label: 'Done', hint: '' },
];

const WORKFLOWS: Record<string, WorkflowStep[]> = { validate: VALIDATE, discover: DISCOVER, whatif: WHATIF, challenge: CHALLENGE };

/** The steps for a run kind, or an empty list for a kind this page does not know. */
export function workflowSteps(kind: string): WorkflowStep[] {
  return WORKFLOWS[kind] ?? [];
}

export const RUN_KIND_LABELS: Record<string, string> = {
  discover: 'Discover',
  validate: 'Validate',
  challenge: 'Challenge',
  whatif: 'What-if',
};

export const RUN_STATUS_LABELS: Record<string, string> = {
  queued: 'Queued',
  running: 'Running',
  waiting_answer: 'Waiting for your answers',
  waiting_approval: 'Waiting for your approval',
  done: 'Done',
  failed: 'Failed',
};
