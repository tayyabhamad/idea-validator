"""Hacker News through the HN Search API (Algolia). Field mapping: research note 02, section 1b.

Products: Show HN and Launch HN stories, one month at a time. Complaints: comments that match
a complaint phrase, and Ask HN stories in keyword searches. The `author` field is never kept.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import date
from typing import Any
from urllib.parse import urlencode

from ivcommon.schemas import RawItem

from .base import Connector, body_text, epoch, month_windows, number, one_line, product_link, to_date, yc_batch_in

ITEM_URL = "https://news.ycombinator.com/item?id={id}"


def _post_type(title: str, tags: list[Any]) -> str | None:
    lower = title.lower()
    if lower.startswith("show hn"):
        return "show_hn"
    if lower.startswith("launch hn"):
        return "launch_hn"
    if lower.startswith("ask hn") or "ask_hn" in tags:
        return "ask_hn"
    return None


def story_item(hit: dict[str, Any], shared_hosts: frozenset[str], max_chars: int = 4000) -> RawItem | None:
    """A Show HN or Launch HN story as a product item; an Ask HN story as a complaint item."""
    object_id = str(hit.get("objectID") or "").strip()
    title = one_line(hit.get("title"))
    post = _post_type(title, hit.get("_tags") or [])
    if not object_id or not title or post is None:
        return None
    text = body_text(hit.get("story_text"), max_chars)
    link = str(hit.get("url") or "").strip()
    if not text and not link:
        return None  # nothing to build a card from
    extra: dict[str, Any] = {
        "post_type": post,
        "points": number(hit.get("points")),
        "num_comments": number(hit.get("num_comments")),
        **product_link(link, shared_hosts),
    }
    batch = yc_batch_in(title)
    if batch:
        extra["yc_batch"] = batch
    return RawItem(
        source="hn",
        external_id=object_id,
        url=ITEM_URL.format(id=object_id),
        title=title,
        text=text,
        tags=[post],
        published_at=to_date(hit.get("created_at_i")) or to_date(hit.get("created_at")),
        kind="complaint" if post == "ask_hn" else "product",
        extra=extra,
    )


def comment_item(hit: dict[str, Any], phrase: str = "", min_chars: int = 80, max_chars: int = 4000) -> RawItem | None:
    """A comment as a complaint item. Too short to say anything: dropped."""
    object_id = str(hit.get("objectID") or "").strip()
    text = body_text(hit.get("comment_text"), max_chars)
    if not object_id or len(text) < min_chars:
        return None
    story_title = one_line(hit.get("story_title"))
    extra: dict[str, Any] = {"post_type": "comment"}
    if hit.get("story_id"):
        extra["story_id"] = str(hit["story_id"])
    if phrase:
        extra["phrase"] = phrase.strip('"')
    return RawItem(
        source="hn",
        external_id=object_id,
        url=ITEM_URL.format(id=object_id),
        title=story_title or one_line(text)[:120],
        text=text,
        tags=["hn_comment"],
        published_at=to_date(hit.get("created_at_i")) or to_date(hit.get("created_at")),
        kind="complaint",
        extra=extra,
    )


class HNConnector(Connector):
    name = "hn"
    searchable = True

    def _url(self, endpoint: str, **params: Any) -> str:
        return f"{str(self.opts['base_url']).rstrip('/')}/{endpoint}?{urlencode(params)}"

    @staticmethod
    def _window(start: date, end: date, *more: str) -> str:
        return ",".join([f"created_at_i>={epoch(start)}", f"created_at_i<{epoch(end)}", *more])

    async def _hits(self, url: str) -> tuple[list[dict[str, Any]], int]:
        response = await self.fetch(url)
        data = response.data if response is not None else None
        if not isinstance(data, dict):
            if response is not None:
                self.errors.append("unexpected_payload")
            return [], 0
        hits = [hit for hit in data.get("hits") or [] if isinstance(hit, dict)]
        return hits, number(data.get("nbPages"))

    async def _stories(self, max_pages: int, **params: Any) -> AsyncIterator[dict[str, Any]]:
        for page in range(max_pages):
            hits, pages = await self._hits(self._url("search_by_date", page=page, **params))
            for hit in hits:
                yield hit
            if not hits or page + 1 >= pages:
                break

    async def bulk(self, months: int) -> AsyncIterator[RawItem]:
        opts, shared = self.opts, self.cfg.shared_hosts
        max_chars = int(opts.get("max_text_chars", 4000))
        per_page = int(opts.get("hits_per_page", 100))
        for start, end in month_windows(months, self.today):
            # Show HN has its own tag, so the month and the points floor are the whole query.
            show = self._stories(
                int(opts.get("show_pages_per_month", 1)), tags="show_hn", hitsPerPage=per_page,
                numericFilters=self._window(start, end, f"points>={int(opts.get('show_min_points', 5))}"),
            )
            # There is no launch_hn tag: Launch HN posts are found by their title.
            launch = self._stories(
                1, query='"Launch HN"', tags="story", restrictSearchableAttributes="title", hitsPerPage=per_page,
                numericFilters=self._window(start, end, f"points>={int(opts.get('launch_min_points', 1))}"),
            )
            for stories, wanted in ((show, "show_hn"), (launch, "launch_hn")):
                async for hit in stories:
                    item = story_item(hit, shared, max_chars)
                    if item is not None and item.extra["post_type"] == wanted:
                        yield item
            for phrase in opts.get("complaint_phrases") or []:
                hits, _ = await self._hits(self._url(
                    "search_by_date", query=phrase, tags="comment", page=0,
                    hitsPerPage=int(opts.get("complaint_hits_per_page", 50)), numericFilters=self._window(start, end),
                ))
                for hit in hits:
                    complaint = comment_item(hit, str(phrase), int(opts.get("min_comment_chars", 80)), max_chars)
                    if complaint is not None:
                        yield complaint

    async def search(self, query: str, months: int) -> AsyncIterator[RawItem]:
        """Keyword search about one idea: launches and questions first, then comments, page by page."""
        opts, shared = self.opts, self.cfg.shared_hosts
        max_chars = int(opts.get("max_text_chars", 4000))
        since = f"created_at_i>={epoch(month_windows(months, self.today)[-1][0])}"
        common = {"query": query, "hitsPerPage": int(opts.get("complaint_hits_per_page", 50)), "numericFilters": since}
        more_stories = more_comments = True
        for page in range(10):  # a query cannot page past its first 1,000 hits
            if not (more_stories or more_comments):
                break
            if more_stories:
                hits, pages = await self._hits(self._url("search", tags="(show_hn,ask_hn)", page=page, **common))
                more_stories = bool(hits) and page + 1 < pages
                for hit in hits:
                    item = story_item(hit, shared, max_chars)
                    if item is not None:
                        yield item
            if more_comments:
                hits, pages = await self._hits(self._url("search", tags="comment", page=page, **common))
                more_comments = bool(hits) and page + 1 < pages
                for hit in hits:
                    complaint = comment_item(hit, "", int(opts.get("min_comment_chars", 80)), max_chars)
                    if complaint is not None:
                        yield complaint
