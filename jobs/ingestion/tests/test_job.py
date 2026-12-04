"""Ingestion job (M6i): the calls it makes, in order, and when it exits non-zero. HTTP is mocked with respx."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
import respx
from iv_kb import ingest_job
from iv_kb.config import KBConfig, load_config

from ivcommon import clients
from ivcommon.settings import settings

NOW = datetime(2026, 12, 4, 6, 0, tzinfo=UTC)
INGEST = f"{settings.kb_url}/ingest/run"
STATS = f"{settings.kb_url}/stats"
RECOMPUTE = f"{settings.analyst_url}/recompute"
DRIFT = f"{settings.agentops_url}/drift/run"


@pytest.fixture
def config() -> KBConfig:
    return load_config()


@pytest.fixture(autouse=True)
def fresh_http_client(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(clients, "_shared", None)  # the shared client must not outlive a test's event loop


def run_json(seen: int, added: int = 0, merged: int = 0, chunks: int = 0) -> dict[str, Any]:
    return {"run_id": f"ing_{seen}", "seen": seen, "added": added, "merged": merged, "dropped": 0, "chunks": chunks}


def stats_json(age_days: float = 1, product_cards: int = 1600, now: datetime = NOW) -> dict[str, Any]:
    return {"cards": product_cards + 200, "product_cards": product_cards, "chunks": 5000,
            "newest_fetched_at": (now - timedelta(days=age_days)).isoformat(), "index_version": "9"}


def mock_all(router: respx.MockRouter, *, runs: list[dict[str, Any]] | None = None,
             stats: dict[str, Any] | None = None) -> dict[str, respx.Route]:
    runs = runs or [run_json(200, added=150, merged=50, chunks=420), run_json(40, added=30, merged=8, chunks=90),
                    run_json(0)]
    return {
        "ingest": router.post(INGEST).mock(side_effect=[httpx.Response(200, json=run) for run in runs]),
        "recompute": router.post(RECOMPUTE).mock(return_value=httpx.Response(200, json={"niches": 12, "gaps": 30})),
        "drift": router.post(DRIFT).mock(return_value=httpx.Response(200, json={"status": "ok"})),
        "stats": router.get(STATS).mock(return_value=httpx.Response(200, json=stats or stats_json())),
    }


async def test_ingests_until_nothing_is_pending_then_recomputes_and_checks_drift(
    respx_mock: respx.MockRouter, config: KBConfig
) -> None:
    routes = mock_all(respx_mock)
    summary = await ingest_job.run(config, now=NOW)
    assert summary["ok"] is True and summary["errors"] == []
    assert summary["ingestion"] == {"rounds": 3, "seen": 240, "added": 180, "merged": 58, "dropped": 0, "chunks": 510}
    assert summary["recompute"] == {"niches": 12, "gaps": 30}
    assert summary["checks"] == {"fresh": True, "enough_product_cards": True}
    assert [call.request.url.path for call in respx_mock.calls] == [
        "/ingest/run", "/ingest/run", "/ingest/run", "/recompute", "/drift/run", "/stats"
    ]
    assert routes["ingest"].call_count == 3
    json.dumps(summary, default=str)  # the summary is printable as JSON


async def test_fails_when_the_newest_card_is_too_old(respx_mock: respx.MockRouter, config: KBConfig) -> None:
    mock_all(respx_mock, stats=stats_json(age_days=config.freshness_max_age_days + 1))
    summary = await ingest_job.run(config, now=NOW)
    assert summary["checks"] == {"fresh": False, "enough_product_cards": True}
    assert summary["ok"] is False


async def test_fails_when_there_are_too_few_product_cards(respx_mock: respx.MockRouter, config: KBConfig) -> None:
    mock_all(respx_mock, stats=stats_json(product_cards=config.min_product_cards - 1))
    summary = await ingest_job.run(config, now=NOW)
    assert summary["checks"] == {"fresh": True, "enough_product_cards": False}
    assert summary["ok"] is False


async def test_an_empty_knowledge_base_is_not_fresh(respx_mock: respx.MockRouter, config: KBConfig) -> None:
    mock_all(respx_mock, runs=[run_json(0)], stats={"cards": 0, "product_cards": 0, "newest_fetched_at": None})
    summary = await ingest_job.run(config, now=NOW)
    assert summary["checks"] == {"fresh": False, "enough_product_cards": False} and summary["ok"] is False


async def test_a_failed_step_is_reported_and_the_rest_still_runs(
    respx_mock: respx.MockRouter, config: KBConfig
) -> None:
    routes = mock_all(respx_mock)
    routes["recompute"].mock(return_value=httpx.Response(500, text="analyst broke"))
    summary = await ingest_job.run(config, now=NOW)
    assert summary["ok"] is False and summary["recompute"] is None
    assert len(summary["errors"]) == 1 and summary["errors"][0].startswith("recompute: ServiceError: 500")
    assert routes["drift"].called and routes["stats"].called
    assert summary["checks"] == {"fresh": True, "enough_product_cards": True}


async def test_the_number_of_rounds_is_bounded(respx_mock: respx.MockRouter, config: KBConfig) -> None:
    mock_all(respx_mock)
    respx_mock.post(INGEST).mock(return_value=httpx.Response(200, json=run_json(10, added=10)))
    summary = await ingest_job.run(replace(config, job_max_rounds=4), now=NOW)
    assert respx_mock.post(INGEST).call_count == 4
    assert summary["ok"] is False and "still pending after 4 rounds" in summary["errors"][0]


@pytest.mark.parametrize(("age_days", "code"), [(1, 0), (400, 1)])
def test_exit_code(age_days: int, code: int, capsys: pytest.CaptureFixture[str]) -> None:
    with respx.mock as router:
        mock_all(router, stats=stats_json(age_days=age_days, now=datetime.now(UTC)))
        assert ingest_job.main() == code
    printed = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert printed["ok"] is (code == 0) and printed["ingestion"]["rounds"] == 3
