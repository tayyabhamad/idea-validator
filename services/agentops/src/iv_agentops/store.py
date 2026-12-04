"""Trace files: one JSON line per record in `<trace_dir>/<run_id>.jsonl`. Append only."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Iterator
from pathlib import Path

from pydantic import ValidationError

from ivcommon.schemas import TraceRecord

log = logging.getLogger("iv_agentops.store")
_UNSAFE = re.compile(r"[^A-Za-z0-9_.-]")


def file_name(run_id: str) -> str:
    """A run id as a file name: anything that could leave the trace folder becomes `_`."""
    return (_UNSAFE.sub("_", run_id)[:150] or "_") + ".jsonl"


class TraceStore:
    def __init__(self, trace_dir: str | Path) -> None:
        self.dir = Path(trace_dir)

    def path(self, run_id: str) -> Path:
        return self.dir / file_name(run_id)

    def append(self, records: list[TraceRecord]) -> None:
        """Write each record to the end of its run's file. Raises OSError if the folder cannot be written."""
        lines: dict[str, list[str]] = {}
        for record in records:
            lines.setdefault(record.run_id, []).append(record.model_dump_json())
        self.dir.mkdir(parents=True, exist_ok=True)
        for run_id, run_lines in lines.items():
            with self.path(run_id).open("a", encoding="utf-8", newline="\n") as file:
                file.write("\n".join(run_lines) + "\n")

    def read(self, run_id: str) -> list[TraceRecord] | None:
        """The run's records in step order, or None when nothing was stored for it."""
        path = self.path(run_id)
        if not path.is_file():
            return None
        # Two run ids can share a file name once unsafe characters are replaced, so the id is checked too.
        records = [record for record in _records(path) if record.run_id == run_id]
        return sorted(records, key=lambda record: record.step_id) if records else None

    def everything(self) -> Iterator[TraceRecord]:
        """Every stored record, oldest file first. Used once at start to rebuild the numbers in memory."""
        if not self.dir.is_dir():
            return
        for path in sorted(self.dir.glob("*.jsonl"), key=lambda item: item.stat().st_mtime):
            yield from _records(path)

    def writable(self) -> bool:
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            probe = self.dir / ".write-probe"
            probe.write_text("", encoding="utf-8")
            probe.unlink()
        except OSError:
            return False
        return True


def _records(path: Path) -> Iterator[TraceRecord]:
    with path.open(encoding="utf-8") as file:
        for number, line in enumerate(file, 1):
            if not line.strip():
                continue
            try:
                yield TraceRecord.model_validate(json.loads(line))
            except (ValueError, ValidationError) as exc:  # a half-written line must not hide the rest of the file
                log.warning("skipped line %d of %s: %s", number, path.name, str(exc)[:120])
