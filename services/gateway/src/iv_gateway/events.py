"""Live progress: the Redis Stream `events:<run_id>` relayed as Server-Sent Events.

The stream entry id is the SSE `id`, so a browser that joins late replays from the start, and
one that reconnects sends `Last-Event-ID` and continues after it. Both are the same code path.
"""

from __future__ import annotations

import logging
import re
from collections.abc import AsyncIterator
from typing import Any

from fastapi.sse import ServerSentEvent
from pydantic import ValidationError
from redis.exceptions import RedisError

from ivcommon.schemas import RunEvent

log = logging.getLogger("iv_gateway.events")

TERMINAL = frozenset({"result", "error"})
STREAM_ID = re.compile(r"^\d{1,20}(-\d{1,20})?$")
START = "0-0"


def start_after(last_event_id: str | None) -> str:
    """Where to resume. Anything that is not a stream id means: from the beginning."""
    candidate = (last_event_id or "").strip()
    return candidate if STREAM_ID.match(candidate) else START


def closing_event(run: dict[str, Any]) -> RunEvent | None:
    """For a run that is already over: the event that ends its stream, built from the stored status.

    Its data is the run's result itself, exactly as in the `result` event the orchestrator sent live.
    """
    if run.get("status") == "done":
        result = run.get("result")
        return RunEvent(type="result", message="run finished", data=result if isinstance(result, dict) else {})
    if run.get("status") == "failed":
        return RunEvent(type="error", message=str(run.get("error") or "run failed"))
    return None


def _entries(reply: Any) -> list[tuple[str, dict[str, Any]]]:
    """The entries of the one stream that was read. redis-py shapes the reply differently per protocol version."""
    if not reply:
        return []
    entries = next(iter(reply.values())) if isinstance(reply, dict) else reply[0][1]
    if entries and isinstance(entries[0], list):  # RESP3 wraps the entry list once more
        entries = entries[0]
    return list(entries)


def _parse(fields: dict[str, Any]) -> RunEvent | None:
    try:
        return RunEvent.model_validate_json(fields["data"])
    except (KeyError, TypeError, ValidationError):
        return None  # not a RunEvent: never forwarded


async def stream_events(
    redis: Any,
    run_id: str,
    last_event_id: str | None,
    *,
    keepalive_seconds: float,
    batch: int,
    finished: RunEvent | None = None,
) -> AsyncIterator[ServerSentEvent]:
    """Yield the run's events after `last_event_id`, then wait for new ones.

    Ends after a `result` or `error` event. While the run is quiet a comment line is sent every
    `keepalive_seconds`, so proxies keep the connection open. `finished` is set when the run was
    already over at connect time: once the stored events are replayed the stream is closed with it
    instead of waiting for events that will never come.
    """
    key = f"events:{run_id}"
    cursor = start_after(last_event_id)
    wait_ms = max(1, int(keepalive_seconds * 1000))
    block: int | None = None  # the first read only replays what is already stored
    while True:
        try:
            reply = await redis.xread({key: cursor}, count=batch, block=block)
        except RedisError as exc:
            # End the response. The client reconnects with Last-Event-ID and misses nothing.
            log.warning("event stream of run %s interrupted: %s", run_id, type(exc).__name__)
            return
        entries = _entries(reply)
        for entry_id, fields in entries:
            cursor = entry_id
            event = _parse(fields)
            if event is None:
                continue
            yield ServerSentEvent(raw_data=event.model_dump_json(), id=entry_id)
            if event.type in TERMINAL:
                return
        if not entries:
            if finished is not None:
                yield ServerSentEvent(raw_data=finished.model_dump_json())
                return
            if block is not None:
                yield ServerSentEvent(comment="keep-alive")
        # Keep reading without waiting while there is more to replay, or when no new event can come.
        block = None if (len(entries) >= batch or finished is not None) else wait_ms
