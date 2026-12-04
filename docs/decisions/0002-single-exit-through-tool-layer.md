# 0002. Every outbound call, hosted model calls included, goes through the tool layer

Status: accepted (2026-12-04)

## Context

The brief requires a NetworkPolicy under which only the tool layer (M5) can reach the internet.
The agents still need a hosted model for ideation, judging and fallback scoring, and the scouts need
public APIs. Scheduled jobs (CronJobs) are pods like any other and are blocked too.

## Options

1. Give each agent pod its own egress rule for the model provider.
2. Run an egress proxy sidecar next to every agent.
3. Add a model endpoint to M5 and send every hosted-model call through it.

## Decision

Option 3. M5 exposes `POST /fetch` for web and API requests and `POST /llm` for hosted-model calls.
Only the M5 pods carry the label `app: tool-layer`, which is the only label the egress policy allows out.
Agents call `ivcommon.clients.llm_json`, which posts to M5. The scouts and the ingestion job call
M5 `/fetch` and never open a connection of their own. The fine-tuned scorer runs inside the cluster
(llama.cpp server) and needs no egress; its model file is loaded from a volume, not downloaded by the pod.

## Consequences

- One place holds the provider key, the domain allow-list, rate limits, robots.txt checks, the response
  cache, the prompt-injection sanitiser, token and page budgets, and the `llm_call` trace records.
- The NetworkPolicy stays four short rules and can be shown working with one failing and one passing request.
- M5 is a single point of failure and adds one hop to every model call. It runs with a readiness probe
  and callers use bounded retries and timeouts.
- Anything run outside the cluster (the fine-tuning dataset builder on the laptop) calls the provider
  directly and says so in its README.
