"""Drift reports: built from the knowledge base, the analyst and recent verdicts, compared with the last one."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from iv_agentops.config import ConfigError, DriftThresholds, OpsConfig, load_config, parse_config
from iv_agentops.drift import compare, kb_section, niche_section
from iv_agentops.index import InMemoryTraceIndex
from iv_agentops.service import OpsService

from ivcommon.schemas import TraceRecord
from ivcommon.settings import settings

NOW = datetime(2026, 12, 4, 6, 10, tzinfo=UTC)
STATS_URL = f"{settings.kb_url}/stats"
NICHES_URL = f"{settings.analyst_url}/niches"
VerdictRun = Callable[..., list[TraceRecord]]


def stats(**changes: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "cards": 1000, "product_cards": 800, "chunks": 4000,
        "by_source": {"hn": 500, "github": 300, "yc": 200},
        "newest_fetched_at": "2026-12-04T00:10:00Z", "oldest_fetched_at": "2026-11-01T00:00:00Z",
        "index_version": "kb-7",
    }
    return {**base, **changes}


def niches(sizes: list[int]) -> list[dict[str, Any]]:
    labels = ("rising", "flat", "saturated")
    return [
        {"id": f"n{number}", "name": f"Niche {number}", "size": size, "trend_label": labels[number % 3], "top_terms": []}
        for number, size in enumerate(sizes)
    ]


def serve(router: respx.MockRouter, kb: Any, analyst: Any) -> None:
    for url, body in ((STATS_URL, kb), (NICHES_URL, analyst)):
        answer = body if isinstance(body, httpx.Response) else httpx.Response(200, json=body)
        router.get(url).mock(return_value=answer)


async def many_verdicts(ops: OpsService, build: VerdictRun, labels: str, start: int = 0) -> None:
    names = {"G": "GO", "P": "PIVOT", "N": "NO-GO"}
    for number, letter in enumerate(labels, start):
        await ops.ingest(build(f"v{number}", names[letter], at=number * 10))


async def test_first_report_has_the_three_sections_and_is_saved_as_json(
    ops: OpsService, upstream: respx.MockRouter, verdict_run: VerdictRun
) -> None:
    serve(upstream, stats(), niches([300, 200, 100]))
    await many_verdicts(ops, verdict_run, "GGGPN")

    report = await ops.run_drift()

    assert (report["id"], report["status"], report["flags"], report["previous"]) == ("drift-20261204T061000Z", "ok", [], None)
    assert report["kb"] == {
        "cards": 1000, "product_cards": 800, "chunks": 4000,
        "by_source": {"github": 300, "hn": 500, "yc": 200},
        "source_share": {"github": 0.3, "hn": 0.5, "yc": 0.2},
        "newest_fetched_at": "2026-12-04T00:10:00+00:00", "freshness_days": 0.25, "index_version": "kb-7",
    }
    assert report["niches"] == {
        "count": 3, "cards_in_niches": 600, "coverage": 0.75, "by_trend": {"flat": 1, "rising": 1, "saturated": 1},
    }
    assert report["verdicts"] == {
        "runs": 5, "total": 5, "counts": {"GO": 3, "PIVOT": 1, "NO-GO": 1}, "share": {"GO": 0.6, "PIVOT": 0.2, "NO-GO": 0.2},
    }
    assert report["errors"] == {} and report["thresholds"]["verdict_share_shift"] == 0.2
    saved = ops.store.dir.parent / "eval" / "results" / "drift-20261204T061000Z.json"  # <trace_dir>/../eval/results
    assert report["saved_to"] == str(saved)
    on_disk = json.loads(saved.read_text(encoding="utf-8"))
    assert on_disk == {key: value for key, value in report.items() if key != "saved_to"}


async def test_a_second_report_flags_what_shifted_past_its_threshold(
    ops: OpsService, upstream: respx.MockRouter, verdict_run: VerdictRun
) -> None:
    serve(upstream, stats(), niches([300, 200, 100, 40]))
    await many_verdicts(ops, verdict_run, "GGGGGGPPNN")  # 60% GO
    first = await ops.run_drift()
    assert first["flags"] == []

    # A week later: a fifth of the cards are gone, HN dominates, half the niches vanished, verdicts turned negative.
    ops.clock = lambda: NOW + timedelta(days=9)
    serve(upstream, stats(cards=800, product_cards=640, by_source={"hn": 640, "github": 120, "yc": 40}), niches([200, 100]))
    await many_verdicts(ops, verdict_run, "NNNNNNNNPG", start=100)  # the ten newest runs: 80% NO-GO
    ops.config = OpsConfig(drift=DriftThresholds(recent_runs=10))
    second = await ops.run_drift()

    assert second["status"] == "shift" and second["previous"] == {"id": first["id"], "created_at": first["created_at"]}
    flags = {flag["metric"]: flag for flag in second["flags"]}
    assert list(flags) == [
        "kb.freshness_days", "kb.cards", "kb.source_share.hn", "niches.count", "niches.coverage",
        "verdicts.share.GO", "verdicts.share.NO-GO",
    ]
    assert flags["kb.freshness_days"]["current"] == 9.25 and flags["kb.freshness_days"]["threshold"] == 7
    assert (flags["kb.cards"]["previous"], flags["kb.cards"]["current"]) == (1000, 800)
    assert (flags["kb.source_share.hn"]["previous"], flags["kb.source_share.hn"]["current"]) == (0.5, 0.8)
    assert "hn went from 50% to 80%" in flags["kb.source_share.hn"]["message"]
    assert (flags["niches.count"]["previous"], flags["niches.count"]["current"]) == (4, 2)
    assert (flags["niches.coverage"]["previous"], flags["niches.coverage"]["current"]) == (0.8, 0.4688)
    assert (flags["verdicts.share.GO"]["previous"], flags["verdicts.share.GO"]["current"]) == (0.6, 0.1)
    assert (flags["verdicts.share.NO-GO"]["previous"], flags["verdicts.share.NO-GO"]["current"]) == (0.2, 0.8)
    # github fell from 30% to 15% and PIVOT from 20% to 10%: inside their thresholds, so not flagged
    assert "kb.source_share.github" not in flags and "verdicts.share.PIVOT" not in flags


async def test_unchanged_inputs_give_no_flag(ops: OpsService, upstream: respx.MockRouter, verdict_run: VerdictRun) -> None:
    serve(upstream, stats(), niches([300, 200, 100]))
    await many_verdicts(ops, verdict_run, "GGGPN")
    await ops.run_drift()
    ops.clock = lambda: NOW + timedelta(hours=1)

    again = await ops.run_drift()

    assert again["status"] == "ok" and again["flags"] == [] and again["previous"]["id"] == "drift-20261204T061000Z"


async def test_a_source_that_does_not_answer_is_named_and_not_compared(ops: OpsService, upstream: respx.MockRouter) -> None:
    serve(upstream, stats(), niches([300, 200, 100, 40]))
    await ops.run_drift()
    ops.clock = lambda: NOW + timedelta(hours=1)
    serve(upstream, stats(), httpx.Response(500, json={"detail": "boom"}))

    report = await ops.run_drift()

    assert report["status"] == "incomplete" and report["niches"] is None and report["flags"] == []
    assert list(report["errors"]) == ["analyst"] and report["errors"]["analyst"].startswith("500")
    assert report["kb"]["cards"] == 1000  # the part that could be read is still reported


async def test_endpoints_run_a_report_and_return_the_latest(
    client: httpx.AsyncClient, ops: OpsService, upstream: respx.MockRouter
) -> None:
    serve(upstream, stats(newest_fetched_at="2026-11-20T06:10:00Z"), niches([300]))
    assert (await client.get("/drift/latest")).status_code == 404

    ran = await client.post("/drift/run")

    assert ran.status_code == 200 and ran.json()["status"] == "shift"  # 14 days since the newest fetch
    assert [flag["metric"] for flag in ran.json()["flags"]] == ["kb.freshness_days"]
    latest = await client.get("/drift/latest")
    assert latest.status_code == 200 and latest.json() == ran.json()
    assert isinstance(ops.index, InMemoryTraceIndex) and ops.index.drift == [ran.json()]
    assert 'iv_ops_drift_reports_total{status="shift"}' in (await client.get("/metrics")).text


async def test_the_latest_report_survives_a_restart(ops: OpsService, upstream: respx.MockRouter) -> None:
    serve(upstream, stats(), niches([300, 200]))
    report = await ops.run_drift()

    restarted = OpsService(trace_dir=ops.store.dir, index=InMemoryTraceIndex(), config=OpsConfig(), clock=ops.clock)
    latest = await restarted.latest_drift()

    assert latest == {key: value for key, value in report.items() if key != "saved_to"}


async def test_the_report_goes_to_the_trace_volume_when_the_results_folder_cannot_be_written(
    ops: OpsService, upstream: respx.MockRouter
) -> None:
    serve(upstream, stats(), niches([300]))
    blocked = ops.store.dir.parent / "eval"
    blocked.parent.mkdir(parents=True)
    blocked.write_text("a file where the folder should be", encoding="utf-8")

    report = await ops.run_drift()

    assert report["saved_to"] == str(ops.store.dir / "drift" / f"{report['id']}.json")
    assert Path(report["saved_to"]).is_file() and list(ops.store.everything()) == []  # not mistaken for a trace


# --------------------------------------------------------------------------- the comparison on its own

LIMITS = DriftThresholds()


def snapshot(**sections: Any) -> dict[str, Any]:
    kb = kb_section(stats(**sections.get("kb", {})), NOW)
    return {
        "kb": kb,
        "niches": niche_section(niches(sections.get("niches", [300, 200, 100])), kb["product_cards"]),
        "verdicts": sections.get("verdicts", {"total": 10, "share": {"GO": 0.5, "PIVOT": 0.3, "NO-GO": 0.2}}),
    }


def metrics(current: dict[str, Any], previous: dict[str, Any] | None, limits: DriftThresholds = LIMITS) -> list[str]:
    return [flag["metric"] for flag in compare(current, previous, limits)]


def test_a_value_exactly_at_its_threshold_is_not_a_shift() -> None:
    base = snapshot()
    at_limit = snapshot(kb={"cards": 900, "by_source": {"hn": 650, "github": 150, "yc": 200}})  # -10%, hn +15 points

    assert metrics(at_limit, base) == []
    assert metrics(snapshot(kb={"cards": 899}), base) == ["kb.cards"]
    assert metrics(snapshot(kb={"by_source": {"hn": 660, "github": 140, "yc": 200}}), base) == [
        "kb.source_share.github", "kb.source_share.hn",
    ]
    assert metrics(snapshot(kb={"cards": 5000}), base) == []  # growth is not a drop


def test_freshness_needs_no_previous_report() -> None:
    stale = snapshot(kb={"newest_fetched_at": "2026-11-26T06:00:00Z"})

    assert metrics(stale, None) == ["kb.freshness_days"]
    assert metrics(snapshot(), None) == []
    assert metrics(snapshot(kb={"newest_fetched_at": None}), None) == []  # an empty knowledge base has no age


def test_verdicts_are_compared_only_with_enough_of_them() -> None:
    base = snapshot()
    flipped = {"total": 10, "share": {"GO": 0.1, "PIVOT": 0.3, "NO-GO": 0.6}}

    assert metrics(snapshot(verdicts=flipped), base) == ["verdicts.share.GO", "verdicts.share.NO-GO"]
    assert metrics(snapshot(verdicts={**flipped, "total": 4}), base) == []
    assert metrics(snapshot(verdicts=flipped), snapshot(verdicts={"total": 2, "share": {"GO": 1.0}})) == []
    assert metrics(snapshot(verdicts=flipped), base, DriftThresholds(verdict_share_shift=0.45)) == []


def test_a_missing_section_is_skipped_on_either_side() -> None:
    base, changed = snapshot(), snapshot(niches=[300])

    assert metrics(changed, base) == ["niches.count", "niches.coverage"]
    assert metrics({**changed, "niches": None}, base) == []
    assert metrics(changed, {**base, "niches": None}) == []


def test_niche_coverage_without_product_cards_is_unknown() -> None:
    assert niche_section(niches([10, 20]), None)["coverage"] is None
    assert niche_section(niches([900, 200]), 800)["coverage"] == 1.0  # never more than every card
    assert niche_section(["not a niche"], 800) == {"count": 0, "cards_in_niches": 0, "coverage": 0.0, "by_trend": {}}


# --------------------------------------------------------------------------- thresholds are configuration


def test_thresholds_come_from_agentops_yaml() -> None:
    config = load_config()

    assert config.version == "o1" and config.refresh_seconds == 5 and config.recent_runs == 20
    assert config.drift == DriftThresholds(
        recent_runs=200, min_verdicts=5, freshness_max_days=7, card_count_drop=0.10, source_share_shift=0.15,
        niche_count_shift=0.25, niche_coverage_shift=0.10, verdict_share_shift=0.20,
    )


def test_config_values_are_checked() -> None:
    assert parse_config({"drift": {"min_verdicts": 3}}).drift.min_verdicts == 3
    with pytest.raises(ConfigError, match="unknown drift threshold"):
        parse_config({"drift": {"verdict_shift": 0.2}})
    with pytest.raises(ConfigError, match="at least 1"):
        parse_config({"dashboard": {"refresh_seconds": 0}})
    with pytest.raises(ConfigError, match="must be a mapping"):
        parse_config({"drift": [1, 2]})
    with pytest.raises(ConfigError):
        parse_config({"drift": {"min_verdicts": "many"}})
