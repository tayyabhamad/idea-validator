# 0004. The orchestrator is a hand-written state machine, not an agent framework

Status: accepted (2026-12-04)

## Context

The orchestrator (M3) runs two workflows, Discover and Validate. The brief asks for testable state
machines, parallel agents, retries and timeouts, a stop at the budget that asks the user, and a what-if
that re-runs only what changed. Each agent already lives in its own service behind an HTTP endpoint.

## Options

1. An agent framework that owns the graph, the memory and the model calls.
2. A workflow engine deployed as one more stateful component.
3. A small state machine written in the service: a pure transition function and one handler per state.

## Decision

Option 3.

- `next_state(kind, state, context)` has no I/O and is unit-tested for every transition.
- Each state has one async handler. Its output is stored as a run step in Postgres (through M2) together
  with a hash of its inputs. Before a handler runs, the stored hash is compared, and a match reuses the
  stored output. A what-if run therefore repeats only the steps whose inputs changed.
- Waiting for the user (a clarifying answer or a budget approval) is a stored state, not a blocked task,
  so a run survives a pod restart while it waits.
- The four scorers run with `asyncio.gather`, each with its own timeout and retry limit. A scorer that
  fails contributes abstained scores instead of stopping the run.
- Every outgoing call goes through one function that records the request and the response, which is what
  makes `python -m iv_orchestrator.replay <run_id>` possible.

## Consequences

- Transitions, retries, budget stops and step reuse are covered by ordinary unit tests with mocked services.
- There is no framework to pin, learn or work around, and the image stays small.
- We wrote and maintain the run loop ourselves, including persistence and the event stream.
- Adding a workflow means adding states and handlers by hand.
