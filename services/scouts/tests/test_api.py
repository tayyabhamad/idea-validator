"""POST /scout: the on-demand search about one idea."""

from __future__ import annotations

ASK_HN = {
    "hits": [
        {
            "objectID": "48400001",
            "title": "Ask HN: Why is chasing late invoices still so painful?",
            "story_text": "Every freelancer I know wastes a day a month on overdue invoices.",
            "author": "asker_al",
            "points": 77,
            "num_comments": 51,
            "created_at_i": 1795019400,
            "_tags": ["story", "author_asker_al", "story_48400001", "ask_hn"],
        },
        {
            "objectID": "48100001",
            "title": "Show HN: Ledgerly – invoice reminders for freelancers",
            "url": "https://ledgerly.app",
            "author": "pat_builds",
            "points": 212,
            "num_comments": 57,
            "created_at_i": 1793715611,
            "_tags": ["story", "author_pat_builds", "story_48100001", "show_hn"],
        },
    ],
    "nbPages": 1,
}


async def test_health_and_ready(api) -> None:
    assert (await api.get("/health")).json() == {"status": "ok", "service": "scouts"}
    assert (await api.get("/ready")).status_code == 200


async def test_scout_searches_by_keywords_and_reports_per_source(api, world) -> None:
    world.on("tags=%28show_hn%2Cask_hn%29", ASK_HN)
    world.on("tags=comment", world.load("hn_comments.json"))
    world.on("search/repositories", world.load("github_repos.json"))
    body = {"query": "invoice reminders for freelancers", "sources": ["hn", "github", "yc"], "max_pages": 6,
            "run_id": "run_42", "parent_step": 11}

    response = await api.post("/scout", json=body)

    assert response.status_code == 200
    assert response.json() == {
        "items": 5,
        "by_source": {"hn": 3, "github": 2, "yc": 0},
        "errors": {"yc": "skipped: no keyword search for this source"},
    }
    stories, comments = (world.query(url) for url in world.urls("hn.algolia.com"))
    assert world.urls("hn.algolia.com")[0].startswith("https://hn.algolia.com/api/v1/search?")  # relevance search
    assert stories["query"] == comments["query"] == "invoice reminders for freelancers"
    assert stories["tags"] == "(show_hn,ask_hn)" and comments["tags"] == "comment"
    assert stories["numericFilters"] == "created_at_i>=1733011200"  # the last 24 months, from 2024-12-01
    repos = [world.query(url) for url in world.urls("api.github.com")]
    assert repos[0]["q"] == "invoice reminders for freelancers in:name,description,topics stars:>=5 created:>=2024-12-01"
    assert len(repos) == 2  # six pages over three sources: two each
    assert world.urls("yc-oss.github.io") == []

    kinds = {item["external_id"]: item["kind"] for item in world.raw}
    assert kinds == {
        "48400001": "complaint", "48100001": "product", "48300001": "complaint",
        "Acme-Labs/kubecost-lite": "product", "sam-rivers/plainbudget": "product",
    }
    assert "asker_al" not in str(world.raw) and "pat_builds" not in str(world.raw)
    assert world.ingests == 1
    # The run id and the parent step travel with every call, so the trace hangs together.
    assert all(fetch["run_id"] == "run_42" for fetch in world.fetches)
    calls = world.tool_calls("fetch")
    assert len(calls) == 4 and all(c["run_id"] == "run_42" and c["parent_step"] == 11 for c in calls)
    assert {c["agent"] for c in calls} == {"scout.hn", "scout.github"}


async def test_scout_defaults_and_unknown_sources(api, world) -> None:
    response = await api.post("/scout", json={"query": "  habit tracker  "})
    assert response.json() == {"items": 0, "by_source": {"hn": 0, "github": 0}, "errors": {}}  # on_demand.sources
    assert len(world.fetches) <= 6  # on_demand.max_pages

    response = await api.post("/scout", json={"query": "x", "sources": ["hn", "reddit"], "max_pages": 2})
    assert response.status_code == 200
    assert response.json()["errors"] == {"reddit": "unknown source"} and response.json()["by_source"] == {"hn": 0, "reddit": 0}


async def test_scout_without_a_query_is_a_bounded_bulk_collection(api, world) -> None:
    world.on("batches/fall-2026.json", world.load("yc_batch.json"))
    response = await api.post("/scout", json={"sources": ["yc", "producthunt"], "max_pages": 4, "run_id": "run_7"})
    assert response.json() == {"items": 2, "by_source": {"yc": 2, "producthunt": 0}, "errors": {"producthunt": "skipped: no token"}}
    assert len(world.urls("yc-oss.github.io")) == 2  # half of the four pages


async def test_scout_reports_a_failing_source_and_still_answers(api, world) -> None:
    world.on("hn.algolia.com", world.blocked("timeout"))
    world.on("search/repositories", world.load("github_repos.json"))
    response = await api.post("/scout", json={"query": "kubernetes cost", "sources": ["hn", "github"], "max_pages": 4})
    assert response.status_code == 200
    body = response.json()
    assert body["by_source"] == {"hn": 0, "github": 2} and body["items"] == 2
    assert body["errors"] == {"hn": "2 of 2 requests failed (timeout)"}


async def test_scout_rejects_a_bad_body(api) -> None:
    assert (await api.post("/scout", json={"max_pages": 100000})).status_code == 422
    assert (await api.post("/scout", json={"sources": "hn"})).status_code == 422
