"""Prometheus metrics of the tool layer."""

from __future__ import annotations

from prometheus_client import Counter

FETCHES = Counter("iv_fetch_total", "Fetch requests by allow-listed domain and outcome", ["domain", "outcome"])
BLOCKED_INJECTIONS = Counter(
    "iv_blocked_injections_total", "Pieces of text aimed at a language model that the sanitiser removed", ["rule"]
)
LLM_CALLS = Counter("iv_llm_calls_total", "Hosted model calls", ["tier", "outcome"])
LLM_TOKENS = Counter("iv_llm_tokens_total", "Tokens used by hosted model calls", ["direction"])
LLM_COST = Counter("iv_llm_cost_usd_total", "Cost of hosted model calls in USD")
LLM_FALLBACKS = Counter("iv_llm_fallbacks_total", "Calls answered by a model other than the first choice", ["tier"])
BUDGET_REFUSALS = Counter("iv_budget_refusals_total", "Calls refused because a run budget would be exceeded", ["field"])
