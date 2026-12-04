"""Whole runs against a mocked tool layer and knowledge base: slicing, failures, limits, the CLI."""

from __future__ import annotations

import asyncio
import dataclasses
import json
from typing import Any

import httpx
import pytest
from iv_scouts import run as cli
from iv_scouts.runner import ALL_SOURCES

NOV = ("1793491200", "1796083200")  # 2026-11-01 and 2026-12-01 as Unix seconds
DEC = ("1796083200", "1796428800")  # 2026-12-01 and 2026-12-05 (today is 2026-12-04)


def serve_hn(world) -> None:
    world.on("tags=show_hn", world.load("hn_show.json"))
    world.on("Launch+HN", world.load("hn_launch.json"))
    world.on("tags=comment", world.load("hn_comments.json"))


def serve_github(world) -> None:
    world.on("search/repositories", world.load("github_repos.json"))
    world.on("search/issues", world.load("github_issues.json"))


def serve_yc(world) -> None:
    world.on("batches/fall-2026.json", world.load("yc_batch.json"))


def empty_posts() -> dict[str, Any]:
    return {"data": {"posts": {"edges": [], "pageInfo": {"hasNextPage": False, "endCursor": None}}}}


# --------------------------------------------------------------------------- Hacker News


async def test_hn_run_slices_by_month_and_feeds_the_knowledge_base(world, scouts) -> None:
    serve_hn(world)

    summary = await scouts.run(["hn"], months=1, run_id="scout-test")

    filters = [world.query(url)["numericFilters"] for url in world.urls()]
    show = [f for f, url in zip(filters, world.urls(), strict=True) if "tags=show_hn" in url]
    assert show == [  # newest month first, each with the points floor from scouts.yaml
        f"created_at_i>={DEC[0]},created_at_i<{DEC[1]},points>=20",
        f"created_at_i>={NOV[0]},created_at_i<{NOV[1]},points>=20",
    ]
    launch = [world.query(url) for url in world.urls("Launch+HN")]
    assert [q["numericFilters"] for q in launch] == [
        f"created_at_i>={DEC[0]},created_at_i<{DEC[1]},points>=1",
        f"created_at_i>={NOV[0]},created_at_i<{NOV[1]},points>=1",
    ]
    assert launch[0]["query"] == '"Launch HN"' and launch[0]["tags"] == "story"
    assert launch[0]["restrictSearchableAttributes"] == "title"
    comments = [world.query(url) for url in world.urls("tags=comment")]
    assert [q["query"] for q in comments] == ['"I wish there was"', '"alternative to"', '"is there a tool"'] * 2
    assert all("search_by_date" in url and url.startswith("https://hn.algolia.com/api/v1/") for url in world.urls())
    assert len(world.fetches) == 10  # per month: Show HN, Launch HN and three complaint phrases

    # The same records come back for both months and for every phrase: each is kept once.
    assert sorted(item["external_id"] for item in world.raw) == [
        "48100001", "48100002", "48100003", "48100004", "48200001", "48300001",
    ]
    assert sorted(world.kinds("hn")) == ["complaint", "product", "product", "product", "product", "product"]
    assert summary.public() == {"items": 6, "by_source": {"hn": 6}, "errors": {}}
    assert world.ingests == 1 and summary.ingestion == {"run_id": "ing_1", "seen": 6, "added": 6}
    assert all(body["run_id"] == "scout-test" and body["agent"] == "scout.hn" and body["method"] == "GET" for body in world.fetches)

    # Every call to the tool layer is traced as a tool_call under the run id.
    calls = world.tool_calls("fetch")
    assert len(calls) == 10 and {record["run_id"] for record in calls} == {"scout-test"}
    assert calls[0]["agent"] == "scout.hn" and calls[0]["input"]["url"] == world.fetches[0]["url"]
    assert calls[0]["output"]["status"] == 200 and calls[0]["error"] is None
    assert len(world.tool_calls("kb.raw")) == 1 and len(world.tool_calls("kb.ingest")) == 1
    # Polite pacing: a pause before every request after the first.
    assert world.sleeps == [1.0] * 9


async def test_cached_pages_need_no_pause_and_batches_are_bounded(world, build, cfg) -> None:
    world.on("tags=show_hn", world.page(world.load("hn_show.json"), cache_hit=True))
    scouts = build(dataclasses.replace(cfg, batch_size=2))

    summary = await scouts.run(["hn"], months=0, pages_per_source=1, ingest=False)

    assert world.sleeps == [] and len(world.fetches) == 1  # the page budget ended the run after one fetch
    assert world.batches == [2, 2] and summary.items == 4 and world.ingests == 0


# --------------------------------------------------------------------------- GitHub


async def test_github_run_slices_by_created_month(world, scouts) -> None:
    serve_github(world)

    summary = await scouts.run(["github"], months=1)

    repo_queries = [world.query(url) for url in world.urls("search/repositories")]
    assert [q["q"] for q in repo_queries] == [
        "created:2026-12-01..2026-12-04 stars:>=50",
        "created:2026-11-01..2026-11-30 stars:>=50",
    ]
    assert all((q["sort"], q["order"], q["per_page"], q["page"]) == ("stars", "desc", "100", "1") for q in repo_queries)
    issue_queries = [world.query(url)["q"] for url in world.urls("search/issues")]
    assert issue_queries == [
        "is:issue label:enhancement reactions:>=5 created:2026-12-01..2026-12-04",
        'is:issue label:"feature request" reactions:>=3 created:2026-12-01..2026-12-04',
        "is:issue label:enhancement reactions:>=5 created:2026-11-01..2026-11-30",
        'is:issue label:"feature request" reactions:>=3 created:2026-11-01..2026-11-30',
    ]
    assert sorted(item["external_id"] for item in world.raw) == [
        "Acme-Labs/kubecost-lite", "acme-labs/kubecost-lite#42", "sam-rivers/plainbudget",
    ]
    assert sorted(world.kinds("github")) == ["complaint", "product", "product"]
    assert summary.public() == {"items": 3, "by_source": {"github": 3}, "errors": {}}
    assert world.sleeps == [2.5] * 5


async def test_github_never_asks_past_the_first_thousand_results(world, build, tune) -> None:
    serve_github(world)  # total_count 3717: far more than one query can return
    scouts = build(tune("github", repo_pages_per_month=25, issue_queries=[]))

    await scouts.run(["github"], months=0, ingest=False)

    pages = [int(world.query(url)["page"]) for url in world.urls("search/repositories")]
    assert pages == list(range(1, 11))  # 10 pages of 100, then the month is done


# --------------------------------------------------------------------------- YC and Product Hunt


async def test_yc_reads_the_batch_files_of_the_last_two_years(world, scouts) -> None:
    serve_yc(world)

    summary = await scouts.run(["yc"], months=24)

    assert [url.rsplit("/", 1)[1] for url in world.urls()] == [
        "winter-2027.json", "fall-2026.json", "summer-2026.json", "spring-2026.json", "winter-2026.json",
        "fall-2025.json", "summer-2025.json", "spring-2025.json", "winter-2025.json",
    ]
    assert all(url.startswith("https://yc-oss.github.io/api/batches/") for url in world.urls())  # never ycombinator.com
    assert [item["title"] for item in world.raw] == ["StudyPal", "Quietbox"]
    assert "partners" not in json.dumps(world.raw) and "Dana Example" not in json.dumps(world.raw)
    # A batch file that does not exist (404) is not an error.
    assert summary.public() == {"items": 2, "by_source": {"yc": 2}, "errors": {}}


async def test_producthunt_is_skipped_without_a_token(world, scouts) -> None:
    serve_yc(world)

    summary = await scouts.run(["producthunt", "yc"], months=1)

    assert summary.errors == {"producthunt": "skipped: no token"}
    assert summary.by_source == {"producthunt": 0, "yc": 2}
    assert world.urls("producthunt") == []  # nothing was sent to Product Hunt
    assert summary.all_failed is False

    alone = await scouts.run(["producthunt"], months=1)
    assert alone.errors == {"producthunt": "skipped: no token"} and alone.all_failed is False  # skipped is not failed
    assert world.ingests == 1  # only the run that collected something started an ingestion


async def test_producthunt_runs_when_the_tool_layer_has_a_token(world, scouts) -> None:
    world.token = True
    posts = world.load("producthunt_posts.json")
    world.on("api.producthunt.com", lambda body: posts if body["body"]["variables"]["after"] is None else empty_posts())

    summary = await scouts.run(["producthunt"], months=1)

    assert all(body["method"] == "POST" and body["url"] == "https://api.producthunt.com/v2/api/graphql" for body in world.fetches)
    variables = [body["body"]["variables"] for body in world.fetches]
    assert variables == [
        {"first": 20, "after": None, "postedAfter": "2026-12-01T00:00:00Z", "postedBefore": "2026-12-05T00:00:00Z"},
        {"first": 20, "after": "MjA=", "postedAfter": "2026-12-01T00:00:00Z", "postedBefore": "2026-12-05T00:00:00Z"},
        {"first": 20, "after": None, "postedAfter": "2026-11-01T00:00:00Z", "postedBefore": "2026-12-01T00:00:00Z"},
        {"first": 20, "after": "MjA=", "postedAfter": "2026-11-01T00:00:00Z", "postedBefore": "2026-12-01T00:00:00Z"},
    ]
    query = world.fetches[0]["body"]["query"]
    assert "posts(" in query and "makers" not in query and "user" not in query  # no personal fields are requested
    assert [item["title"] for item in world.raw] == ["Ledgerly", "TermHabit"]
    assert summary.public() == {"items": 2, "by_source": {"producthunt": 2}, "errors": {}}


# --------------------------------------------------------------------------- nothing found, and failures


async def test_empty_sources_are_not_failures(world, scouts) -> None:
    world.token = True

    summary = await scouts.run(list(ALL_SOURCES), months=1)

    assert summary.public() == {"items": 0, "by_source": {"hn": 0, "github": 0, "yc": 0, "producthunt": 0}, "errors": {}}
    assert summary.all_failed is False and cli.report(summary) == 0
    assert world.raw == [] and world.batches == []  # nothing is posted to the knowledge base


async def test_one_source_failing_does_not_stop_the_others(world, scouts) -> None:
    serve_hn(world)
    serve_yc(world)
    world.on("api.github.com", world.blocked("robots_disallow"))

    summary = await scouts.run(["hn", "github", "yc", "producthunt"], months=1)

    assert summary.by_source == {"hn": 6, "github": 0, "yc": 2, "producthunt": 0}
    assert summary.errors == {"github": "robots_disallow", "producthunt": "skipped: no token"}
    assert len(world.urls("api.github.com")) == 1  # a refusal that would repeat ends the source at once
    assert summary.all_failed is False and cli.report(summary) == 0
    assert world.ingests == 1 and len(world.raw) == 8


async def test_http_errors_stop_a_source_after_three_in_a_row(world, scouts) -> None:
    serve_yc(world)
    world.on("api.github.com", world.status(500))

    summary = await scouts.run(["github", "yc"], months=24)

    assert len(world.urls("api.github.com")) == 3  # run.max_consecutive_errors
    assert summary.errors == {"github": "stopped after 3 failed requests in a row: http_500; 3 of 3 requests failed (http_500)"}
    assert summary.by_source == {"github": 0, "yc": 2} and summary.all_failed is False


async def test_every_source_failing_gives_a_non_zero_exit(world, scouts, capsys) -> None:
    world.on("", world.blocked("upstream_error"))

    summary = await scouts.run(["hn", "github", "yc", "producthunt"], months=1)

    assert set(summary.errors) == {"hn", "github", "yc", "producthunt"}
    assert summary.all_failed is True and world.ingests == 0
    assert cli.report(summary) == 1
    line = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert line["failed"] is True and line["items"] == 0 and line["ingestion"] is None


async def test_knowledge_base_refusing_items_fails_the_source(world, scouts) -> None:
    serve_yc(world)
    world.kb_status = 500

    summary = await scouts.run(["yc"], months=24)

    assert summary.by_source == {"yc": 0} and summary.errors["yc"].startswith("kb: 500")
    assert summary.all_failed is True and world.ingests == 0


# --------------------------------------------------------------------------- timeouts and limits


async def test_tool_timeout_on_one_slice_is_recorded_and_the_source_goes_on(world, scouts) -> None:
    serve_hn(world)
    world.on("%22alternative+to%22", world.blocked("timeout"))  # the tool layer reports that the upstream timed out

    summary = await scouts.run(["hn"], months=1)

    assert summary.by_source == {"hn": 6}
    assert summary.errors == {"hn": "2 of 10 requests failed (timeout)"}
    assert summary.all_failed is False
    failed = [record for record in world.tool_calls("fetch") if record["error"]]
    assert len(failed) == 2 and all("timeout" in record["error"] for record in failed)


async def test_tool_layer_that_does_not_answer_fails_only_that_source(world, scouts) -> None:
    serve_github(world)
    world.on("hn.algolia.com", httpx.ReadTimeout("the tool layer did not answer"))

    summary = await scouts.run(["hn", "github"], months=1)

    assert summary.by_source == {"hn": 0, "github": 3}
    assert summary.errors == {"hn": "stopped after 3 failed requests in a row: tool_timeout; 3 of 3 requests failed (tool_timeout)"}
    assert len(world.urls("hn.algolia.com")) == 3 and summary.all_failed is False


async def test_source_that_runs_too_long_is_stopped(world, build, cfg) -> None:
    serve_hn(world)

    async def hang(_: dict[str, Any]) -> dict[str, Any]:
        await asyncio.sleep(30)
        return {}

    world.on("yc-oss.github.io", hang)
    scouts = build(dataclasses.replace(cfg, source_timeout_s=0.5))

    summary = await scouts.run(["yc", "hn"], months=0)

    assert summary.errors == {"yc": "timed out after 0.5s"}
    assert summary.by_source == {"yc": 0, "hn": 6} and summary.all_failed is False


async def test_rate_limited_answer_is_retried_after_a_wait(world, scouts) -> None:
    answers = iter([world.blocked("rate_limited"), world.blocked("rate_limited"), world.load("yc_batch.json")])
    world.on("batches/fall-2026.json", lambda _: next(answers))

    summary = await scouts.run(["yc"], months=12, pages_per_source=2)

    assert world.urls() == ["https://yc-oss.github.io/api/batches/winter-2027.json"] + ["https://yc-oss.github.io/api/batches/fall-2026.json"] * 3
    assert world.sleeps == [1.0, 3.0, 3.0]  # the pause between pages, then tools.rate_limit_wait_s twice
    assert summary.public() == {"items": 2, "by_source": {"yc": 2}, "errors": {}}


async def test_budget_refusal_stops_the_source_and_keeps_what_it_has(world, scouts) -> None:
    refusal = httpx.Response(409, json={"detail": "budget_exceeded", "exceeded": ["pages"]})
    answers = iter([world.load("github_repos.json"), refusal])
    world.on("api.github.com", lambda _: next(answers))

    summary = await scouts.run(["github"], months=24, run_id="run_9")

    assert len(world.fetches) == 2  # no third request after the refusal
    assert summary.errors == {"github": "budget_exceeded"} and summary.by_source == {"github": 2}
    assert summary.all_failed is False


async def test_max_pages_bounds_the_requests_of_each_source(world, scouts) -> None:
    serve_hn(world)
    serve_github(world)

    summary = await scouts.run(["hn", "github"], months=24, pages_per_source=3)

    assert len(world.urls("hn.algolia.com")) == 3 and len(world.urls("api.github.com")) == 3
    assert summary.errors == {}

    world.fetches.clear()
    await scouts.run(["hn", "github", "yc"], months=24, pages_total=8)  # shared out: 3, 3, 2
    counts = [len(world.urls(host)) for host in ("hn.algolia.com", "api.github.com", "yc-oss.github.io")]
    assert counts == [3, 3, 2]


# --------------------------------------------------------------------------- the CLI


def test_cli_arguments() -> None:
    args = cli.parse_args(["--source", "hn", "--months", "24", "--max-pages", "40"])
    assert (args.source, args.months, args.max_pages, args.no_ingest) == ("hn", 24, 40, False)
    assert cli.parse_args([]).source == "all" and cli.parse_args([]).months is None
    for source in ("hn", "github", "yc", "producthunt", "all"):
        assert cli.parse_args(["--source", source]).source == source
    with pytest.raises(SystemExit):
        cli.parse_args(["--source", "reddit"])


async def test_cli_run_collects_from_all_sources(world, scouts, capsys) -> None:
    serve_hn(world)
    serve_github(world)
    serve_yc(world)

    summary = await cli.execute(cli.parse_args(["--source", "all", "--months", "1", "--max-pages", "50"]), scouts)

    assert cli.report(summary) == 0
    line = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert line["items"] == 11 and line["by_source"] == {"hn": 6, "github": 3, "yc": 2, "producthunt": 0}
    assert line["errors"] == {"producthunt": "skipped: no token"} and line["failed"] is False
    assert line["ingestion"]["run_id"] == "ing_1"
    assert all(body["run_id"].startswith("scout-") for body in world.fetches)  # a run id is made up when none is given

    world.ingests = 0
    await cli.execute(cli.parse_args(["--source", "yc", "--no-ingest", "--run-id", "nightly-1"]), scouts)
    assert world.ingests == 0 and world.fetches[-1]["run_id"] == "nightly-1"


def test_cli_main_exit_code_is_non_zero_only_when_every_source_failed(world, build, cfg, monkeypatch, capsys) -> None:
    serve_yc(world)
    monkeypatch.setattr(cli, "Scouts", lambda *_: build(cfg))  # main() builds its own Scouts from scouts.yaml

    assert cli.main(["--source", "yc", "--months", "24"]) == 0
    assert json.loads(capsys.readouterr().out.strip().splitlines()[-1])["by_source"] == {"yc": 2}

    world.on("", world.blocked("upstream_error"))
    assert cli.main(["--source", "yc", "--months", "24"]) == 1
    assert cli.main(["--source", "producthunt"]) == 0  # skipped for lack of a token: nothing was tried, nothing failed
