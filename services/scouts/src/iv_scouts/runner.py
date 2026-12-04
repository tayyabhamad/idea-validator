"""Runs the chosen sources side by side, hands their items to the knowledge base, starts ingestion.

One source failing, timing out or finding nothing never stops the others: each source runs
in its own task and its error is recorded under its own name.
"""

from __future__ import annotations

import asyncio
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from ivcommon import clients
from ivcommon.clients import ServiceError
from ivcommon.schemas import RawItem
from ivcommon.settings import settings
from ivcommon.trace import Tracer

from .config import ScoutsConfig, load_config
from .connectors import CONNECTORS, Connector
from .toolbox import Sleep, SourceError, ToolClient

ALL_SOURCES: tuple[str, ...] = tuple(CONNECTORS)


@dataclass
class SourceResult:
    name: str
    items: int = 0  # raw items the knowledge base accepted
    error: str = ""
    status: str = "ok"  # ok | failed | skipped


@dataclass
class Summary:
    results: list[SourceResult] = field(default_factory=list)
    ingestion: dict[str, Any] | None = None
    ingest_error: str = ""

    @property
    def items(self) -> int:
        return sum(result.items for result in self.results)

    @property
    def by_source(self) -> dict[str, int]:
        return {result.name: result.items for result in self.results}

    @property
    def errors(self) -> dict[str, str]:
        errors = {result.name: result.error for result in self.results if result.error}
        if self.ingest_error:
            errors["ingest"] = self.ingest_error
        return errors

    @property
    def all_failed(self) -> bool:
        """True when at least one source was tried and none of the tried ones worked."""
        tried = [result for result in self.results if result.status != "skipped"]
        return bool(tried) and all(result.status == "failed" for result in tried)

    def public(self) -> dict[str, Any]:
        return {"items": self.items, "by_source": self.by_source, "errors": self.errors}


class Scouts:
    def __init__(
        self,
        cfg: ScoutsConfig | None = None,
        tracer: Tracer | None = None,
        sleep: Sleep = asyncio.sleep,
        today: date | None = None,
    ) -> None:
        self.cfg = cfg or load_config()
        self.tracer = tracer or Tracer("scouts")
        self.tools = ToolClient(self.cfg, self.tracer, sleep)
        self.today = today

    # ------------------------------------------------------------------ knowledge base
    async def _push(self, name: str, batch: list[RawItem], run_id: str, parent_step: int | None) -> int:
        async with self.tracer.step(
            run_id, f"scout.{name}", "tool_call", tool="kb.raw", input={"items": len(batch)}, parent_step=parent_step
        ) as span:
            body = {"items": [item.model_dump(mode="json") for item in batch]}
            reply = await clients.post(
                f"{settings.kb_url}/raw", body, timeout=self.cfg.kb_timeout_s, retries=self.cfg.kb_retries
            )
            accepted = reply.get("accepted") if isinstance(reply, dict) else None
            count = int(accepted) if isinstance(accepted, int) else len(batch)
            span.set(output={"accepted": count})
            return count

    async def _ingest(self, summary: Summary, run_id: str, parent_step: int | None) -> None:
        try:
            async with self.tracer.step(
                run_id, "scouts", "tool_call", tool="kb.ingest", input={}, parent_step=parent_step
            ) as span:
                reply = await clients.post(
                    f"{settings.kb_url}/ingest/run", {}, timeout=self.cfg.ingest_timeout_s, retries=0
                )
                summary.ingestion = reply if isinstance(reply, dict) else None
                span.set(output=summary.ingestion)
        except ServiceError as exc:
            summary.ingest_error = f"kb ingest failed: {exc}"[:300]

    # ------------------------------------------------------------------ one source
    async def _collect(
        self, connector: Connector, result: SourceResult, *, months: int, max_pages: int | None,
        query: str | None, run_id: str, parent_step: int | None, timeout_s: float,
    ) -> None:
        seen: set[str] = set()
        batch: list[RawItem] = []
        stream = connector.collect(
            months=months, max_pages=max_pages, run_id=run_id, query=query, parent_step=parent_step
        )
        try:
            async with asyncio.timeout(timeout_s):
                async for item in stream:
                    if item.external_id in seen:
                        continue  # the same record found by two queries
                    seen.add(item.external_id)
                    batch.append(item)
                    if len(batch) >= self.cfg.batch_size:
                        result.items += await self._push(connector.name, batch, run_id, parent_step)
                        batch = []
        except TimeoutError:
            result.error = f"timed out after {timeout_s:g}s"
        except SourceError as exc:
            result.error = exc.reason
        finally:
            await stream.aclose()
            if batch:  # what was collected before a failure is still worth keeping
                result.items += await self._push(connector.name, batch, run_id, parent_step)

    async def _run_source(
        self, name: str, *, months: int, max_pages: int | None, query: str | None, run_id: str,
        parent_step: int | None, timeout_s: float,
    ) -> SourceResult:
        result = SourceResult(name)
        try:
            if name not in CONNECTORS:
                result.status, result.error = "failed", "unknown source"
                return result
            connector = CONNECTORS[name](self.cfg, self.tools, self.today)
            if query and not connector.searchable:
                result.status, result.error = "skipped", "skipped: no keyword search for this source"
                return result
            token_host = str(connector.opts.get("token_host") or "")
            if token_host and not await self.tools.token_configured(token_host):
                result.status, result.error = "skipped", "skipped: no token"
                return result
            await self._collect(connector, result, months=months, max_pages=max_pages, query=query,
                                run_id=run_id, parent_step=parent_step, timeout_s=timeout_s)
            stopped = bool(result.error)
            if connector.errors:
                reason, _ = Counter(connector.errors).most_common(1)[0]
                note = f"{len(connector.errors)} of {connector.pages} requests failed ({reason})"
                result.error = f"{result.error}; {note}" if result.error else note
            # A source failed when it was stopped, or when requests failed and it brought nothing.
            if (stopped or connector.errors) and result.items == 0:
                result.status = "failed"
        except ServiceError as exc:  # the knowledge base did not take the items
            result.status, result.error = "failed", f"kb: {exc}"[:300]
        except Exception as exc:  # a bug in one connector must not take the other sources down
            result.status, result.error = "failed", f"{type(exc).__name__}: {exc}"[:300]
        return result

    # ------------------------------------------------------------------ a whole run
    async def run(
        self,
        sources: list[str],
        *,
        months: int | None = None,
        pages_per_source: int | None = None,
        pages_total: int | None = None,
        query: str | None = None,
        run_id: str = "",
        parent_step: int | None = None,
        ingest: bool | None = None,
        on_demand: bool = False,
    ) -> Summary:
        """Collect from `sources`. `pages_total` is shared out evenly; `pages_per_source` applies to each."""
        names = list(dict.fromkeys(sources))
        if months is None:
            months = self.cfg.on_demand_months if on_demand else self.cfg.months
        timeout_s = self.cfg.on_demand_timeout_s if on_demand else self.cfg.source_timeout_s
        shares: dict[str, int | None] = dict.fromkeys(names, pages_per_source)
        if pages_total is not None and names:
            base, rest = divmod(max(pages_total, 0), len(names))
            shares = {name: base + (1 if index < rest else 0) for index, name in enumerate(names)}
        results = await asyncio.gather(
            *(
                self._run_source(name, months=months, max_pages=shares[name], query=query, run_id=run_id,
                                 parent_step=parent_step, timeout_s=timeout_s)
                for name in names
            )
        )
        summary = Summary(results=list(results))
        wanted = self.cfg.ingest if ingest is None else ingest
        if wanted and any(result.status == "ok" for result in results):
            await self._ingest(summary, run_id, parent_step)
        return summary
