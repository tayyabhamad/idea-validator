"""Field mapping for each source from a small recorded-shape fixture, and the month slicing."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from iv_scouts.config import load_config
from iv_scouts.connectors.base import epoch, month_windows, product_link, repo_of, website_host
from iv_scouts.connectors.github import issue_item, keywords, repo_item
from iv_scouts.connectors.hn import comment_item, story_item
from iv_scouts.connectors.producthunt import post_item
from iv_scouts.connectors.yc import batch_date, batch_slugs, company_item

from ivcommon.schemas import RawItem

FIXTURES = Path(__file__).parent / "fixtures"
SHARED = load_config().shared_hosts


def load(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def dump(items: list[RawItem | None]) -> str:
    return json.dumps([item.model_dump(mode="json") for item in items if item is not None])


# --------------------------------------------------------------------------- month slicing


def test_month_windows_cover_the_current_month_and_n_complete_months() -> None:
    windows = month_windows(24, date(2026, 12, 4))
    assert len(windows) == 25
    assert windows[0] == (date(2026, 12, 1), date(2026, 12, 5))  # the current month so far, today included
    assert windows[1] == (date(2026, 11, 1), date(2026, 12, 1))
    assert windows[11] == (date(2026, 1, 1), date(2026, 2, 1))
    assert windows[12] == (date(2025, 12, 1), date(2026, 1, 1))  # across the year boundary
    assert windows[-1] == (date(2024, 12, 1), date(2025, 1, 1))
    for (start, _), (_, older_end) in zip(windows, windows[1:], strict=False):
        assert older_end == start  # no gap and no overlap between neighbouring slices
    assert all(start.day == 1 for start, _ in windows)


def test_month_windows_edge_cases() -> None:
    assert month_windows(0, date(2026, 12, 4)) == [(date(2026, 12, 1), date(2026, 12, 5))]
    assert month_windows(2, date(2026, 3, 31)) == [
        (date(2026, 3, 1), date(2026, 4, 1)),
        (date(2026, 2, 1), date(2026, 3, 1)),  # February: 28 days, no day-31 arithmetic
        (date(2026, 1, 1), date(2026, 2, 1)),
    ]
    assert month_windows(1, date(2024, 3, 1))[1] == (date(2024, 2, 1), date(2024, 3, 1))  # leap year
    assert epoch(date(2026, 11, 1)) == 1793491200 and epoch(date(2026, 12, 1)) == 1796083200


# --------------------------------------------------------------------------- links


def test_product_links_are_normalised_for_deduplication() -> None:
    assert product_link("https://www.Ledgerly.app/?utm_source=hn", SHARED) == {
        "website": "https://www.Ledgerly.app/?utm_source=hn", "website_host": "ledgerly.app",
    }
    assert product_link("https://github.com/Acme-Labs/kubecost-lite/tree/main", SHARED) == {
        "website": "https://github.com/Acme-Labs/kubecost-lite/tree/main", "repo": "acme-labs/kubecost-lite",
    }
    # A link to a host many products share identifies nothing.
    assert product_link("https://www.youtube.com/watch?v=abc123", SHARED) == {"link": "https://www.youtube.com/watch?v=abc123"}
    assert product_link("https://github.com/topics/finops", SHARED) == {"link": "https://github.com/topics/finops"}
    assert product_link("", SHARED) == {} and product_link(None, SHARED) == {}
    assert repo_of("github.com/Owner/Repo.git") == "owner/repo" and repo_of("https://gitlab.com/a/b") is None
    assert website_host("https://docs.foo.dev/start", SHARED) == "docs.foo.dev"
    assert website_host("not a url", SHARED) is None and website_host("https://apps.apple.com/app/x", SHARED) is None


# --------------------------------------------------------------------------- Hacker News


def test_hn_stories_become_product_items() -> None:
    hits = load("hn_show.json")["hits"]
    items = [story_item(hit, SHARED) for hit in hits]

    first = items[0]
    assert first is not None
    assert first.model_dump() == {
        "source": "hn",
        "external_id": "48100001",
        "url": "https://news.ycombinator.com/item?id=48100001",
        "title": "Show HN: Ledgerly – invoice reminders for freelancers",
        "text": "I built Ledgerly because chasing late invoices was eating a day of my month.\n\n"
                "It connects to your bank feed and sends reminders for you.",
        "tags": ["show_hn"],
        "published_at": date(2026, 11, 3),
        "kind": "product",
        "extra": {
            "post_type": "show_hn", "points": 212, "num_comments": 57,
            "website": "https://www.Ledgerly.app/?utm_source=hn", "website_host": "ledgerly.app",
        },
    }
    repo, text_only, video, empty = items[1:]
    assert repo is not None and repo.extra["repo"] == "acme-labs/kubecost-lite" and "website_host" not in repo.extra
    assert text_only is not None and text_only.text.startswith("A tiny habit tracker") and "website" not in text_only.extra
    assert video is not None and video.extra["link"].startswith("https://www.youtube.com/") and "website" not in video.extra
    assert empty is None  # neither a link nor a text: nothing to build a card from
    # No usernames: the author and the author tag are left behind.
    assert all(name not in dump(items) for name in ("pat_builds", "ops_sam", "quiet_dev", "demo_dan", "author"))


def test_launch_hn_carries_the_batch_and_other_stories_are_dropped() -> None:
    launch, article = (story_item(hit, SHARED) for hit in load("hn_launch.json")["hits"])
    assert launch is not None and launch.kind == "product" and launch.tags == ["launch_hn"]
    assert launch.extra == {
        "post_type": "launch_hn", "points": 143, "num_comments": 88, "website": "https://studypal.io",
        "website_host": "studypal.io", "yc_batch": "F26",
    }
    assert launch.published_at == date(2026, 11, 18)
    assert article is None  # mentions Launch HN in its title but is not a launch


def test_ask_hn_story_is_pain_evidence() -> None:
    hit = {"objectID": "7", "title": "Ask HN: Why is invoicing still painful?", "story_text": "It takes me a day a month.",
           "created_at_i": 1795019400, "points": 40, "_tags": ["story", "ask_hn"], "author": "someone"}
    item = story_item(hit, SHARED)
    assert item is not None and item.kind == "complaint" and item.tags == ["ask_hn"] and "someone" not in item.model_dump_json()


def test_hn_comments_become_complaint_items() -> None:
    long_one, short_one = (comment_item(hit, '"I wish there was"') for hit in load("hn_comments.json")["hits"])
    assert long_one is not None
    assert long_one.model_dump() == {
        "source": "hn",
        "external_id": "48300001",
        "url": "https://news.ycombinator.com/item?id=48300001",
        "title": "Ask HN: How do freelancers keep track of invoices?",
        "text": "I wish there was a simple tool that tracked overdue invoices across clients. "
                "Every month I rebuild the same spreadsheet and still miss one.",
        "tags": ["hn_comment"],
        "published_at": date(2026, 11, 27),
        "kind": "complaint",
        "extra": {"post_type": "comment", "story_id": "48000900", "phrase": "I wish there was"},
    }
    assert short_one is None  # too short to carry a complaint
    assert "tired_tess" not in long_one.model_dump_json()


# --------------------------------------------------------------------------- GitHub


def test_github_repositories_become_product_items() -> None:
    items = [repo_item(repo, SHARED) for repo in load("github_repos.json")["items"]]
    first, second, fork, no_description = items
    assert first is not None
    assert first.model_dump() == {
        "source": "github",
        "external_id": "Acme-Labs/kubecost-lite",
        "url": "https://github.com/Acme-Labs/kubecost-lite",
        "title": "kubecost-lite",
        "text": "A lightweight Kubernetes cost dashboard for small platform teams.",
        "tags": ["kubernetes", "finops", "cost", "go"],
        "published_at": date(2026, 11, 2),
        "kind": "product",
        "extra": {
            "repo": "acme-labs/kubecost-lite", "stars": 1420, "forks": 61, "open_issues": 17, "archived": False,
            "language": "Go", "license": "Apache-2.0", "pushed_at": "2026-12-02T18:22:10Z",
            "website": "https://kubecost-lite.dev", "website_host": "kubecost-lite.dev",
        },
    }
    assert second is not None and second.tags == [] and second.extra == {
        "repo": "sam-rivers/plainbudget", "stars": 310, "forks": 9, "open_issues": 2, "archived": False,
        "pushed_at": "2026-11-30T09:00:00Z",
    }
    assert fork is None and no_description is None
    # The owner object is dropped; the account name survives only inside the repository's own name.
    assert all(field not in dump(items) for field in ("owner", "avatar", "5550001", "site_admin"))


def test_github_issues_become_complaint_items() -> None:
    issue, pull_request = (issue_item(raw) for raw in load("github_issues.json")["items"])
    assert issue is not None
    assert issue.model_dump() == {
        "source": "github",
        "external_id": "acme-labs/kubecost-lite#42",
        "url": "https://github.com/Acme-Labs/kubecost-lite/issues/42",
        "title": "Feature request: export cost per team as CSV",
        "text": "Our finance team asks for a monthly CSV. Today we copy numbers out of the dashboard by hand, "
                "which is slow and error-prone.",
        "tags": ["enhancement", "good first issue"],
        "published_at": date(2026, 11, 5),
        "kind": "complaint",
        "extra": {"repo": "acme-labs/kubecost-lite", "upvotes": 27, "reactions": 31, "comments": 14, "state": "open"},
    }
    assert pull_request is None
    assert all(name not in issue.model_dump_json() for name in ("jane-roe", "maintainer-max", "avatar"))


def test_keywords_cannot_smuggle_search_qualifiers() -> None:
    assert keywords('invoice  "reminders" user:torvalds stars:>9000 (freelancers)') == "invoice reminders user torvalds stars 9000 freelancers"
    assert len(keywords("word " * 200)) <= 200


# --------------------------------------------------------------------------- YC


def test_yc_companies_keep_only_company_level_fields() -> None:
    items = [company_item(company, SHARED) for company in load("yc_batch.json")]
    first, second, nameless = items
    assert first is not None
    assert first.model_dump() == {
        "source": "yc",
        "external_id": "studypal",
        "url": "https://www.ycombinator.com/companies/studypal",
        "title": "StudyPal",
        "text": "Revision plans that adapt to your week\n\nStudyPal builds revision plans that adapt when a student "
                "falls behind. It reads the syllabus and the calendar and replans every evening.",
        "tags": ["education", "ai", "consumer"],
        "published_at": date(2026, 10, 28),  # launched_at
        "kind": "product",
        "extra": {
            "batch": "Fall 2026", "status": "Active", "stage": "Early", "one_liner": "Revision plans that adapt to your week",
            "website": "https://www.studypal.io/", "website_host": "studypal.io", "team_size": 4, "industry": "Education",
        },
    }
    assert second is not None
    assert second.published_at == date(2026, 10, 1)  # no launched_at: the batch season
    assert second.tags == ["saas", "healthcare", "healthcare it"] and second.text == "Email triage for small clinics"
    assert "website" not in second.extra and "team_size" not in second.extra and second.extra["status"] == "Inactive"
    assert nameless is None
    assert all(field not in dump(items) for field in ("partners", "Dana Example", "Lee Sample", "regions", "isHiring"))


def test_yc_batch_names() -> None:
    assert batch_date("Fall 2026") == date(2026, 10, 1) and batch_date("winter-2025") == date(2025, 1, 1)
    assert batch_date("S24") == date(2024, 7, 1) and batch_date("Unspecified") is None
    seasons = ["winter", "spring", "summer", "fall"]
    assert batch_slugs(24, date(2026, 12, 4), seasons) == [
        "winter-2027", "fall-2026", "summer-2026", "spring-2026", "winter-2026",
        "fall-2025", "summer-2025", "spring-2025", "winter-2025",
    ]
    assert batch_slugs(12, date(2026, 5, 1), seasons) == ["fall-2026", "summer-2026", "spring-2026", "winter-2026"]


# --------------------------------------------------------------------------- Product Hunt


def test_producthunt_posts_become_product_items() -> None:
    edges = load("producthunt_posts.json")["data"]["posts"]["edges"]
    first, second = (post_item(edge["node"], SHARED) for edge in edges)
    assert first is not None
    assert first.model_dump() == {
        "source": "producthunt",
        "external_id": "771001",
        "url": "https://www.producthunt.com/posts/ledgerly",  # without the tracking query
        "title": "Ledgerly",
        "text": "Invoice reminders that send themselves\n\nConnect your bank feed and Ledgerly chases late invoices for you.",
        "tags": ["fintech", "productivity"],
        "published_at": date(2026, 11, 4),
        "kind": "product",
        "extra": {
            "votes": 412, "comments": 38, "tagline": "Invoice reminders that send themselves",
            "link": "https://www.producthunt.com/r/ABCDEF123?utm_campaign=producthunt-api",  # a redirect, not a website
            "featured_at": "2026-11-04T08:01:00Z",
        },
    }
    assert second is not None and second.text == "A habit tracker for the terminal" and second.tags == []
    assert second.extra["website_host"] == "termhabit.dev" and "featured_at" not in second.extra


@pytest.mark.parametrize("record", [{}, {"id": "1"}, {"name": "x"}, {"objectID": "", "title": "Show HN: x", "url": "https://x.dev"}])
def test_broken_records_are_dropped_not_raised(record: dict[str, Any]) -> None:
    assert story_item(record, SHARED) is None and comment_item(record) is None
    assert repo_item(record, SHARED) is None and issue_item(record) is None
    assert company_item(record, SHARED) is None and post_item(record, SHARED) is None
