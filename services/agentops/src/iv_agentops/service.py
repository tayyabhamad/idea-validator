"""The AgenticOps service object: trace intake, the run index, the summary, the registry and drift reports."""

from __future__ import annotations

import asyncio
import logging
import os
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ivcommon import clients
from ivcommon.clients import ServiceError
from ivcommon.schemas import TraceRecord
from ivcommon.settings import settings

from . import drift, registry
from .config import OpsConfig, load_config, registry_dirs
from .index import IndexUnavailable, InMemoryTraceIndex, PostgresTraceIndex, RunRow, TraceIndex, newest_first
from .ledger import Ledger
from .store import TraceStore
from .summary import summarise

log = logging.getLogger("iv_agentops")
SOURCE_TIMEOUT_S = 15.0


def default_index() -> TraceIndex:
    """Postgres when `DATABASE_URL` is set (it is on Kubernetes), otherwise rows are kept in memory."""
    url = os.getenv("DATABASE_URL", "").strip()
    return PostgresTraceIndex(url) if url else InMemoryTraceIndex()


class OpsService:
    def __init__(
        self,
        *,
        trace_dir: str | Path | None = None,
        index: TraceIndex | None = None,
        config: OpsConfig | None = None,
        dirs: dict[str, Path] | None = None,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.config = config or load_config()
        self.store = TraceStore(trace_dir if trace_dir is not None else settings.trace_dir)
        self.index: TraceIndex = index if index is not None else default_index()
        self.ledger = Ledger(self.config.max_runs_in_memory)
        self.dirs = dirs if dirs is not None else registry_dirs()
        self.clock = clock or (lambda: datetime.now(UTC))
        # The brief's place for reports, then a folder on the trace volume in case the first is read-only.
        self.report_dirs = [self.store.dir.parent / "eval" / "results", self.store.dir / "drift"]
        self._loaded = False
        self._dirty: set[str] = set()
        self._retry: set[str] = set()  # runs whose rows the index refused
        self._flusher: asyncio.Task[None] | None = None
        self._summary: tuple[int, dict[str, Any]] | None = None
        self._drift: dict[str, Any] | None = None

    # ------------------------------------------------------------------ traces

    def load(self) -> None:
        """Read the stored trace files once, so the numbers survive a restart."""
        if self._loaded:
            return
        self._loaded = True
        self._dirty |= self.ledger.add(self.store.everything())
        if self.ledger.runs:
            log.info("rebuilt %d runs from %s", len(self.ledger.runs), self.store.dir)

    async def ingest(self, records: list[TraceRecord]) -> int:
        """Append the records to their runs' files, count them, and update the index in the background."""
        self.load()
        now = self.clock()
        for record in records:
            record.ts = record.ts or now
        self.store.append(records)
        self._dirty |= self.ledger.add(records)
        if self._flusher is None or self._flusher.done():
            self._flusher = asyncio.create_task(self._flush())
        return len(records)

    async def _flush(self) -> None:
        """Write the rows of the runs that changed. Records arriving meanwhile are picked up by the loop."""
        self._dirty |= self._retry
        self._retry = set()
        while self._dirty:
            run_ids, self._dirty = self._dirty, set()
            try:
                await self.index.upsert(self.ledger.rows(sorted(run_ids)))
            except IndexUnavailable as exc:  # the trace files hold the data; these rows are tried again later
                log.warning("run index not updated for %d runs: %s", len(run_ids), exc)
                self._retry |= run_ids
                return

    async def flushed(self) -> None:
        """Wait until the index has been offered every record received so far."""
        self.load()
        if self._flusher is not None and not self._flusher.done():
            await self._flusher
        if self._dirty or self._retry:
            await self._flush()

    def trace(self, run_id: str) -> list[TraceRecord] | None:
        return self.store.read(run_id)

    async def runs(self, limit: int) -> list[RunRow]:
        await self.flushed()
        try:
            return await self.index.recent(limit)
        except IndexUnavailable as exc:
            log.warning("run index not read, answering from memory: %s", exc)
            return newest_first(self.ledger.rows())[:limit]

    def summary(self) -> dict[str, Any]:
        self.load()
        if self._summary is None or self._summary[0] != self.ledger.version:
            numbers = summarise(self.ledger.runs.values(), self.config.recent_runs, self.clock())
            self._summary = (self.ledger.version, numbers)
        return self._summary[1]

    # ------------------------------------------------------------------ registry

    def registry(self) -> dict[str, Any]:
        files = registry.scan(self.dirs)
        return {
            "generated_at": self.clock().isoformat(),
            "rubrics_version": settings.rubrics_version,
            "prompts_version": settings.prompts_version,
            "counts": dict(sorted(Counter(entry["kind"] for entry in files).items())),
            "files": files,
        }

    # ------------------------------------------------------------------ drift

    async def _fetch(self, name: str, url: str, errors: dict[str, str]) -> Any:
        try:
            return await clients.get(url, timeout=SOURCE_TIMEOUT_S, retries=1)
        except ServiceError as exc:
            errors[name] = str(exc)[:200]
            return None

    async def run_drift(self) -> dict[str, Any]:
        """Build a report, compare it with the previous one, and keep it in memory, on disk and in the index."""
        self.load()
        now = self.clock()
        errors: dict[str, str] = {}
        previous = await self.latest_drift()
        stats, niches = await asyncio.gather(
            self._fetch("kb", f"{settings.kb_url}/stats", errors),
            self._fetch("analyst", f"{settings.analyst_url}/niches", errors),
        )
        if stats is not None and not isinstance(stats, dict):
            stats, errors["kb"] = None, "GET /stats did not return an object"
        if niches is not None and not isinstance(niches, list):
            niches, errors["analyst"] = None, "GET /niches did not return a list"
        kb = drift.kb_section(stats, now) if stats is not None else None
        report = drift.build_report(
            now=now, limits=self.config.drift, config_version=self.config.version, kb=kb,
            niches=drift.niche_section(niches, kb["product_cards"] if kb else None) if niches is not None else None,
            verdicts=drift.verdict_section(self.ledger.newest(), self.config.drift.recent_runs),
            errors=dict(sorted(errors.items())), previous=previous,
        )
        report["saved_to"] = await asyncio.to_thread(drift.write_report, self.report_dirs, report)
        if report["saved_to"] is None:
            log.warning("drift report %s could not be written to %s", report["id"], self.report_dirs)
        self._drift = report
        try:
            await self.index.save_drift(report)
        except IndexUnavailable as exc:
            log.warning("drift report %s not stored in the index: %s", report["id"], exc)
        return report

    async def latest_drift(self) -> dict[str, Any] | None:
        """This process's last report, else the index's, else the newest file (after a restart)."""
        if self._drift is None:
            try:
                self._drift = await self.index.latest_drift()
            except IndexUnavailable as exc:
                log.warning("latest drift report not read from the index: %s", exc)
            if self._drift is None:
                self._drift = await asyncio.to_thread(drift.newest_report, self.report_dirs)
        return self._drift

    # ------------------------------------------------------------------ readiness

    async def ready(self) -> bool:
        """Ready when traces can be written. A missing index does not stop intake, so it is not required."""
        return await asyncio.to_thread(self.store.writable)
