"""Fixtures for the knowledge-base tests: in-memory fakes only, no network, Postgres, Qdrant, Redis or model."""

from __future__ import annotations

import warnings
from collections.abc import AsyncIterator, Callable
from datetime import date
from typing import Any

import fakeredis
import httpx
import pytest
from iv_kb.config import KBConfig, load_config
from iv_kb.index_qdrant import QdrantIndex
from iv_kb.kb import KnowledgeBase
from iv_kb.main import Runtime, build_app
from iv_kb.memory import HashEmbedder, MemoryIndex, MemoryRepository, OverlapReranker

from ivcommon.schemas import RawItem, TraceRecord
from ivcommon.trace import Tracer

LONG_TEXT = (
    "Freelancers waste hours every month chasing late invoices by email. Ledgerly sends polite reminders "
    "automatically, reconciles bank payments and shows who still owes you money. "
    + " ".join(f"detail{n}" for n in range(260))
)


def raw(source: str, external_id: str, title: str, url: str, **fields: Any) -> RawItem:
    return RawItem(source=source, external_id=external_id, title=title, url=url, **fields)


def sample_items() -> list[RawItem]:
    return [
        raw("hn", "hn-1", "Show HN: Ledgerly – invoicing for freelancers who hate spreadsheets",
            "https://www.ledgerly.app/?utm_source=hn", text=LONG_TEXT, published_at=date(2026, 3, 10),
            extra={"points": 120}),
        raw("yc", "yc-ledgerly", "Ledgerly", "https://www.ycombinator.com/companies/ledgerly",
            text="Ledgerly is accounts receivable software. It integrates with Stripe and QuickBooks.",
            published_at=date(2026, 1, 15), extra={"website": "https://ledgerly.app/", "team_size": 4}),
        raw("github", "gh-1", "acme/kubecost-lite", "https://github.com/acme/kubecost-lite",
            text="A lightweight Kubernetes cost dashboard for small platform teams.", tags=["Kubernetes", "FinOps"],
            published_at=date(2025, 6, 1), extra={"stars": 420, "homepage": "https://kubecost-lite.dev"}),
        raw("hn", "hn-2", "Show HN: Kubecost-lite – see what each namespace costs",
            "https://github.com/Acme/kubecost-lite/", text="We built this after our cloud bill doubled.",
            published_at=date(2025, 7, 4)),
        raw("producthunt", "ph-1", "StudyPal - flashcards for medical students",
            "https://www.producthunt.com/posts/studypal", text="Spaced repetition decks made from lecture slides.",
            published_at=date(2025, 11, 20), extra={"website": "https://studypal.io"}),
        raw("hn", "hn-3", "Ask HN: Why is chasing late invoices still so painful?",
            "https://news.ycombinator.com/item?id=4242", kind="complaint", published_at=date(2026, 5, 2),
            text="Every freelancer I know wastes a day a month on overdue invoices. Is there no good tool?"),
    ]


class RecordingTracer(Tracer):
    """Keeps trace records in a list instead of sending them to agentops and Redis."""

    def __init__(self) -> None:
        super().__init__("kb")
        self.records: list[TraceRecord] = []

    async def next_step(self, run_id: str) -> int:
        return len(self.records) + 1

    async def emit(self, record: TraceRecord) -> None:
        self.records.append(record)


@pytest.fixture(scope="session")
def config() -> KBConfig:
    return load_config()


@pytest.fixture
def items() -> list[RawItem]:
    """Six raw items: Ledgerly on hn + yc, kubecost-lite on github + hn, StudyPal, one complaint."""
    return sample_items()


@pytest.fixture
def make_kb(config: KBConfig) -> Callable[..., KnowledgeBase]:
    def build(index: Any = None) -> KnowledgeBase:
        return KnowledgeBase(
            MemoryRepository(), index or MemoryIndex(), HashEmbedder(config.dense_dim), OverlapReranker(), config
        )

    return build


@pytest.fixture
def kb(make_kb: Callable[..., KnowledgeBase]) -> KnowledgeBase:
    return make_kb()


@pytest.fixture(params=["memory", "qdrant-local"])
def any_index(request: pytest.FixtureRequest, config: KBConfig) -> Any:
    """The fake index and the real QdrantIndex code on qdrant-client's in-process local mode."""
    if request.param == "memory":
        return MemoryIndex()
    from qdrant_client import QdrantClient

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # local mode warns that payload indexes have no effect
        index = QdrantIndex(client=QdrantClient(":memory:"), collection=config.collection, dim=config.dense_dim)
        index.init()
    return index


@pytest.fixture
def runtime(kb: KnowledgeBase) -> Runtime:
    return Runtime(kb=kb, redis=fakeredis.FakeAsyncRedis(decode_responses=True), tracer=RecordingTracer())


@pytest.fixture
async def client(runtime: Runtime) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=build_app(runtime))
    async with httpx.AsyncClient(transport=transport, base_url="http://kb") as http:
        yield http
