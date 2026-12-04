"""Product Hunt API v2 (GraphQL). Research note 02, section 4.

The source runs only when the tool layer holds a token. `makers` and `user` are never asked for.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

from ivcommon.schemas import RawItem

from .base import (
    Connector,
    as_dict,
    as_list,
    body_text,
    month_windows,
    number,
    one_line,
    product_link,
    to_date,
    unique,
)

POSTS_QUERY = (
    "query Posts($first: Int!, $after: String, $postedAfter: DateTime, $postedBefore: DateTime) { "
    "posts(first: $first, after: $after, postedAfter: $postedAfter, postedBefore: $postedBefore, order: VOTES) { "
    "pageInfo { hasNextPage endCursor } "
    "edges { node { id name tagline description slug url website votesCount commentsCount createdAt featuredAt "
    "topics(first: 5) { edges { node { name } } } } } } }"
)


def post_item(node: dict[str, Any], shared_hosts: frozenset[str], max_chars: int = 3000) -> RawItem | None:
    post_id = str(node.get("id") or "").strip()
    name = one_line(node.get("name"))
    url = str(node.get("url") or "").split("?")[0].strip()  # without the tracking query
    if not post_id or not name or not url:
        return None
    tagline = one_line(node.get("tagline"))
    tags = [
        str(edge["node"].get("name", "")).lower()
        for edge in as_list(as_dict(node.get("topics")).get("edges"))
        if isinstance(edge, dict) and isinstance(edge.get("node"), dict)
    ]
    extra: dict[str, Any] = {
        "votes": number(node.get("votesCount")),
        "comments": number(node.get("commentsCount")),
        "tagline": tagline,
        **product_link(node.get("website"), shared_hosts),
    }
    if node.get("featuredAt"):
        extra["featured_at"] = str(node["featuredAt"])
    return RawItem(
        source="producthunt",
        external_id=post_id,
        url=url,
        title=name,
        text="\n\n".join(part for part in (tagline, body_text(node.get("description"), max_chars)) if part),
        tags=unique(tags),
        published_at=to_date(node.get("createdAt")),
        kind="product",
        extra={key: value for key, value in extra.items() if value not in ("", None)},
    )


class ProductHuntConnector(Connector):
    name = "producthunt"

    async def bulk(self, months: int) -> AsyncIterator[RawItem]:
        opts = self.opts
        max_chars = int(opts.get("max_text_chars", 3000))
        for start, end in month_windows(months, self.today):
            cursor: str | None = None
            for _ in range(int(opts.get("pages_per_month", 1))):
                variables = {
                    "first": int(opts.get("page_size", 20)),
                    "after": cursor,
                    "postedAfter": f"{start.isoformat()}T00:00:00Z",
                    "postedBefore": f"{end.isoformat()}T00:00:00Z",
                }
                response = await self.fetch(str(opts["url"]), method="POST", body={"query": POSTS_QUERY, "variables": variables})
                if response is None:
                    break
                payload = as_dict(response.data)
                posts = as_dict(payload.get("data")).get("posts")
                if not isinstance(posts, dict):
                    self.errors.append("graphql_error" if payload.get("errors") else "unexpected_payload")
                    break
                for edge in as_list(posts.get("edges")):
                    node = edge.get("node") if isinstance(edge, dict) else None
                    item = post_item(node, self.cfg.shared_hosts, max_chars) if isinstance(node, dict) else None
                    if item is not None:
                        yield item
                page_info = as_dict(posts.get("pageInfo"))
                cursor = page_info.get("endCursor")
                if not page_info.get("hasNextPage") or not cursor:
                    break
