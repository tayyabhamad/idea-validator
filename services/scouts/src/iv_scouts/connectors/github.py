"""GitHub REST search. Field mapping: research note 02, sections 2d and 2f.

Products: repositories created in a month with enough stars. Complaints: feature-request
issues. A search never returns more than its first 1,000 results, so each query is one
`created:` month and no page past result 1,000 is requested. `owner` and `user` are dropped.
"""

from __future__ import annotations

import re
from collections.abc import AsyncIterator
from datetime import date, timedelta
from typing import Any
from urllib.parse import urlencode

from ivcommon.schemas import RawItem

from .base import Connector, as_dict, body_text, month_windows, number, one_line, product_link, to_date, unique

RESULT_CAP = 1000


def repo_item(repo: dict[str, Any], shared_hosts: frozenset[str], max_chars: int = 3000) -> RawItem | None:
    full_name = str(repo.get("full_name") or "").strip()
    url = str(repo.get("html_url") or "").strip()
    description = body_text(repo.get("description"), max_chars)
    if not full_name or not url or not description or repo.get("fork") is True:
        return None
    language = one_line(repo.get("language"))
    licence = repo.get("license")
    extra: dict[str, Any] = {
        "repo": full_name.lower(),
        "stars": number(repo.get("stargazers_count")),
        "forks": number(repo.get("forks_count")),
        "open_issues": number(repo.get("open_issues_count")),
        "archived": repo.get("archived") is True,
    }
    if language:
        extra["language"] = language
    if isinstance(licence, dict) and licence.get("spdx_id"):
        extra["license"] = str(licence["spdx_id"])
    if repo.get("pushed_at"):
        extra["pushed_at"] = str(repo["pushed_at"])
    homepage = product_link(repo.get("homepage"), shared_hosts)
    # The repository itself is the identity; a homepage on its own host is the product website.
    extra.update({key: value for key, value in homepage.items() if key != "repo"})
    return RawItem(
        source="github",
        external_id=full_name,
        url=url,
        title=one_line(repo.get("name")) or full_name,
        text=description,
        tags=unique([str(topic).lower() for topic in repo.get("topics") or []] + [language.lower()]),
        published_at=to_date(repo.get("created_at")),
        kind="product",
        extra=extra,
    )


def issue_item(issue: dict[str, Any], max_chars: int = 3000) -> RawItem | None:
    url = str(issue.get("html_url") or "").strip()
    title = one_line(issue.get("title"))
    if not url or not title or issue.get("pull_request"):
        return None
    repo = "/".join(str(issue.get("repository_url") or "").rstrip("/").split("/")[-2:]).lower()
    reactions = as_dict(issue.get("reactions"))
    labels = [str(label.get("name", "")).lower() for label in issue.get("labels") or [] if isinstance(label, dict)]
    return RawItem(
        source="github",
        external_id=f"{repo}#{issue.get('number')}" if repo and issue.get("number") else url,
        url=url,
        title=title,
        text=body_text(issue.get("body"), max_chars),
        tags=unique(labels)[:8],
        published_at=to_date(issue.get("created_at")),
        kind="complaint",
        extra={
            "repo": repo,
            "upvotes": number(reactions.get("+1")),
            "reactions": number(reactions.get("total_count")),
            "comments": number(issue.get("comments")),
            "state": str(issue.get("state") or ""),
        },
    )


def keywords(query: str) -> str:
    """Free text for the `q` parameter: no qualifiers, no quotes, at most 200 characters."""
    return " ".join(re.sub(r"[^\w\s+#.-]", " ", query).split())[:200]


class GitHubConnector(Connector):
    name = "github"
    searchable = True

    def _url(self, endpoint: str, q: str, **params: Any) -> str:
        return f"{str(self.opts['base_url']).rstrip('/')}/search/{endpoint}?{urlencode({'q': q, **params})}"

    @staticmethod
    def _created(start: date, end: date) -> str:
        return f"created:{start.isoformat()}..{(end - timedelta(days=1)).isoformat()}"

    async def _items(self, url: str) -> tuple[list[dict[str, Any]], int]:
        response = await self.fetch(url)
        data = response.data if response is not None else None
        if not isinstance(data, dict):
            if response is not None:
                self.errors.append("unexpected_payload")
            return [], 0
        return [item for item in data.get("items") or [] if isinstance(item, dict)], number(data.get("total_count"))

    async def _repos(self, q: str, max_pages: int) -> AsyncIterator[RawItem]:
        per_page = min(100, int(self.opts.get("per_page", 100)))
        max_chars = int(self.opts.get("max_text_chars", 3000))
        for page in range(1, max_pages + 1):
            if (page - 1) * per_page >= RESULT_CAP:
                break  # results past the first 1,000 do not exist for the API
            items, total = await self._items(self._url("repositories", q, sort="stars", order="desc", per_page=per_page, page=page))
            for raw in items:
                item = repo_item(raw, self.cfg.shared_hosts, max_chars)
                if item is not None:
                    yield item
            if not items or page * per_page >= min(total, RESULT_CAP):
                break

    async def bulk(self, months: int) -> AsyncIterator[RawItem]:
        opts = self.opts
        max_chars = int(opts.get("max_text_chars", 3000))
        for start, end in month_windows(months, self.today):
            created = self._created(start, end)
            repos = self._repos(f"{created} stars:>={int(opts.get('min_stars', 50))}", int(opts.get("repo_pages_per_month", 1)))
            async for item in repos:
                yield item
            for issue_query in opts.get("issue_queries") or []:
                url = self._url("issues", f"{issue_query} {created}", sort="reactions-+1", order="desc",
                                per_page=min(100, int(opts.get("issues_per_page", 50))), page=1)
                items, _ = await self._items(url)
                for raw in items:
                    complaint = issue_item(raw, max_chars)
                    if complaint is not None:
                        yield complaint

    async def search(self, query: str, months: int) -> AsyncIterator[RawItem]:
        """Repositories that match the keywords of one idea, most starred first."""
        since = month_windows(months, self.today)[-1][0]
        q = f"{keywords(query)} in:name,description,topics stars:>={int(self.opts.get('on_demand_min_stars', 5))} created:>={since.isoformat()}"
        async for item in self._repos(q, 10):
            yield item
