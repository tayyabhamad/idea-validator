"""YC companies from the community `yc-oss` JSON mirror. Research note 02, section 3.

No page on ycombinator.com is requested. Only company-level public fields are copied; the
`partners` field and everything else in the record are left behind.
"""

from __future__ import annotations

import re
from collections.abc import AsyncIterator
from datetime import date
from typing import Any

from ivcommon.schemas import RawItem

from .base import Connector, as_list, body_text, number, one_line, product_link, to_date, unique

_SEASON_MONTH = {"winter": 1, "spring": 4, "summer": 7, "fall": 10, "w": 1, "x": 4, "s": 7, "f": 10}
_BATCH = re.compile(r"^\s*(winter|spring|summer|fall|[wsfx])\s*-?\s*(\d{2,4})\s*$", re.IGNORECASE)


def batch_date(batch: Any) -> date | None:
    """`Fall 2026`, `fall-2026` or `F26` as the first day of that season."""
    found = _BATCH.match(str(batch or ""))
    if not found:
        return None
    year = int(found.group(2))
    return date(year + 2000 if year < 100 else year, _SEASON_MONTH[found.group(1).lower()], 1)


def batch_slugs(months: int, today: date, seasons: list[str]) -> list[str]:
    """Batch file names for the calendar years the window covers, newest first."""
    years = max(1, round(months / 12))
    slugs = [f"{season}-{year}" for year in range(today.year - years + 1, today.year + 1) for season in seasons]
    if today.month >= 10 and seasons:  # the next winter batch is announced before the year ends
        slugs.append(f"{seasons[0]}-{today.year + 1}")
    return slugs[::-1]


def company_item(company: dict[str, Any], shared_hosts: frozenset[str], max_chars: int = 4000) -> RawItem | None:
    name = one_line(company.get("name"))
    url = str(company.get("url") or "").strip()
    if not name or not url:
        return None
    one_liner = one_line(company.get("one_liner"))
    description = body_text(company.get("long_description"), max_chars)
    batch = one_line(company.get("batch"))
    industries = as_list(company.get("industries")) or [company.get("industry")]
    tags = [str(tag).lower() for tag in [*as_list(company.get("tags")), *industries] if tag]
    extra: dict[str, Any] = {
        "batch": batch,
        "status": one_line(company.get("status")),
        "stage": one_line(company.get("stage")),
        "one_liner": one_liner,
        **product_link(company.get("website"), shared_hosts),
    }
    if number(company.get("team_size")):
        extra["team_size"] = number(company.get("team_size"))
    if company.get("industry"):
        extra["industry"] = one_line(company.get("industry"))
    return RawItem(
        source="yc",
        external_id=str(company.get("slug") or company.get("id") or name).strip(),
        url=url,
        title=name,
        text="\n\n".join(part for part in (one_liner, description) if part),
        tags=unique(tags),
        published_at=to_date(company.get("launched_at")) or batch_date(batch),
        kind="product",
        extra={key: value for key, value in extra.items() if value not in ("", None)},
    )


class YCConnector(Connector):
    name = "yc"

    async def bulk(self, months: int) -> AsyncIterator[RawItem]:
        base = str(self.opts["base_url"]).rstrip("/")
        seasons = [str(season).lower() for season in self.opts.get("seasons") or ["winter", "spring", "summer", "fall"]]
        max_chars = int(self.opts.get("max_text_chars", 4000))
        for slug in batch_slugs(months, self.today, seasons):
            response = await self.fetch(f"{base}/batches/{slug}.json", ok=(200, 404))
            if response is None or response.status == 404:
                continue  # a failed request, or a batch that does not exist (yet)
            if not isinstance(response.data, list):
                self.errors.append("unexpected_payload")
                continue
            for company in response.data:
                item = company_item(company, self.cfg.shared_hosts, max_chars) if isinstance(company, dict) else None
                if item is not None:
                    yield item
