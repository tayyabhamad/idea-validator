"""What every connector shares: month slicing, the page budget, pacing and link normalising."""

from __future__ import annotations

import re
from collections.abc import AsyncGenerator, AsyncIterator
from datetime import UTC, date, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

from ivcommon.schemas import FetchResponse, RawItem

from ..config import ScoutsConfig
from ..toolbox import SourceError, ToolClient

_GITHUB_NOT_OWNER = frozenset(
    {"orgs", "topics", "sponsors", "features", "marketplace", "about", "collections", "trending", "search", "apps",
     "settings", "login", "pricing", "enterprise"}
)


# --------------------------------------------------------------------------- time


def month_windows(months: int, today: date) -> list[tuple[date, date]]:
    """Month slices as (first day, day after the last day), newest first.

    The current month so far comes first, then `months` complete months before it.
    """
    start = today.replace(day=1)
    windows = [(start, today + timedelta(days=1))]
    for _ in range(max(0, months)):
        end = start
        start = (start - timedelta(days=1)).replace(day=1)
        windows.append((start, end))
    return windows


def epoch(day: date) -> int:
    """Unix seconds at 00:00 UTC of that day."""
    return int(datetime(day.year, day.month, day.day, tzinfo=UTC).timestamp())


def to_date(value: Any) -> date | None:
    """A date from Unix seconds or an ISO timestamp. None when the value is neither."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int | float):
        try:
            return datetime.fromtimestamp(float(value), tz=UTC).date()
        except (OverflowError, OSError, ValueError):
            return None
    text = str(value).strip()
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
    except ValueError:
        return None


# --------------------------------------------------------------------------- text and links


def one_line(value: Any) -> str:
    return " ".join(str(value or "").split())


def body_text(value: Any, limit: int) -> str:
    return str(value or "").strip()[:limit]


def number(value: Any) -> int:
    return int(value) if isinstance(value, int | float) and not isinstance(value, bool) else 0


def repo_of(url: str) -> str | None:
    """`owner/repo` in lower case when the URL points into a GitHub repository."""
    try:
        parts = urlsplit(url.strip() if "://" in url else f"https://{url.strip()}")
    except ValueError:
        return None
    if (parts.hostname or "").lower() not in ("github.com", "www.github.com"):
        return None
    segments = [segment for segment in parts.path.split("/") if segment]
    if len(segments) < 2 or segments[0].lower() in _GITHUB_NOT_OWNER:
        return None
    return f"{segments[0]}/{segments[1].removesuffix('.git')}".lower()


def website_host(url: str, shared_hosts: frozenset[str]) -> str | None:
    """Normalised host of a product website: lower case, no `www.`. None for hosts many products share."""
    try:
        host = (urlsplit(url.strip() if "://" in url else f"https://{url.strip()}").hostname or "").lower().rstrip(".")
    except ValueError:
        return None
    host = host.removeprefix("www.")
    if "." not in host or any(host == shared or host.endswith("." + shared) for shared in shared_hosts):
        return None
    return host


def product_link(url: Any, shared_hosts: frozenset[str]) -> dict[str, str]:
    """The `extra` fields ingestion uses to recognise one product on several platforms.

    `website` is the product's own page (or its repository), `website_host` its normalised
    host, `repo` is `owner/repo`. A link to a shared host (a video, a store page) identifies
    nothing, so it is kept only as `link`.
    """
    link = str(url or "").strip()
    if not link:
        return {}
    repo = repo_of(link)
    if repo:
        return {"website": link, "repo": repo}
    host = website_host(link, shared_hosts)
    if host:
        return {"website": link, "website_host": host}
    return {"link": link}


def as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def unique(values: list[str]) -> list[str]:
    return list(dict.fromkeys(value for value in values if value))


_YC_BATCH = re.compile(r"\((?:YC\s+)?([WSFX]\d{2})\)", re.IGNORECASE)


def yc_batch_in(title: str) -> str | None:
    found = _YC_BATCH.search(title)
    return found.group(1).upper() if found else None


# --------------------------------------------------------------------------- connector


class _PageLimit(Exception):
    """The page budget of this run is used up. Ends the collection quietly."""


class Connector:
    """One source. `collect` yields RawItems; every request goes through the tool layer.

    A failed request is noted in `errors` and the source goes on with its next slice. It stops
    (SourceError with `fatal`) when the refusal would repeat, or after several failures in a row.
    """

    name = ""
    searchable = False  # can it search by keywords for POST /scout?

    def __init__(self, cfg: ScoutsConfig, tools: ToolClient, today: date | None = None) -> None:
        self.cfg = cfg
        self.tools = tools
        self.today = today or datetime.now(UTC).date()
        self.opts: dict[str, Any] = cfg.source(self.name)
        self.pages = 0
        self.errors: list[str] = []
        self._max_pages = 0
        self._run_id = ""
        self._parent_step: int | None = None
        self._streak = 0
        self._pause = False

    async def collect(
        self,
        *,
        months: int,
        max_pages: int | None = None,
        run_id: str = "",
        query: str | None = None,
        parent_step: int | None = None,
    ) -> AsyncGenerator[RawItem, None]:
        self._max_pages = max_pages if max_pages is not None else int(self.opts.get("max_pages", 50))
        self._run_id, self._parent_step = run_id, parent_step
        stream = self.search(query, months) if query else self.bulk(months)
        try:
            async for item in stream:
                yield item
        except _PageLimit:
            return

    def bulk(self, months: int) -> AsyncIterator[RawItem]:
        raise NotImplementedError

    def search(self, query: str, months: int) -> AsyncIterator[RawItem]:
        raise NotImplementedError

    async def fetch(
        self, url: str, *, method: str = "GET", body: Any = None, ok: tuple[int, ...] = (200,)
    ) -> FetchResponse | None:
        """One page. None means this request failed and the next slice may still work."""
        if self.pages >= self._max_pages:
            raise _PageLimit
        if self._pause:  # be polite between requests that really went out
            await self.tools.sleep(float(self.opts.get("delay_s", 1.0)))
        self.pages += 1
        self._pause = True
        try:
            response = await self.tools.fetch(
                self.name, url, run_id=self._run_id, method=method, body=body,
                max_bytes=int(self.opts.get("max_bytes", 800_000)), ok=ok, parent_step=self._parent_step,
            )
        except SourceError as exc:
            if exc.fatal:
                raise
            self.errors.append(exc.reason)
            self._streak += 1
            if self._streak >= self.cfg.max_consecutive_errors:
                raise SourceError(f"stopped after {self._streak} failed requests in a row: {exc.reason}", fatal=True) from exc
            return None
        self._streak = 0
        self._pause = not response.cache_hit
        return response
