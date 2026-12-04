"""Scouts service (M4): POST /scout, an on-demand search about one idea."""

from __future__ import annotations

from pydantic import Field

from ivcommon.schemas import Model
from ivcommon.service import create_app

from .runner import ALL_SOURCES, Scouts


class ScoutRequest(Model):
    """Body of POST /scout (docs/architecture.md section 3). Not in ivcommon.schemas, so it lives here."""

    query: str | None = Field(default=None, max_length=500)
    sources: list[str] = Field(default_factory=list)
    max_pages: int = Field(default=0, ge=0, le=500)  # tool fetches in total, shared out over the sources; 0 = default
    run_id: str = ""
    months: int | None = Field(default=None, ge=0, le=60)
    parent_step: int | None = None


class ScoutResponse(Model):
    items: int = 0
    by_source: dict[str, int] = Field(default_factory=dict)
    errors: dict[str, str] = Field(default_factory=dict)


_scouts: Scouts | None = None


def scouts() -> Scouts:
    """Built on first use from scouts.yaml. A changed ConfigMap needs a rollout."""
    global _scouts
    if _scouts is None:
        _scouts = Scouts()
    return _scouts


def set_scouts(value: Scouts | None) -> None:
    global _scouts
    _scouts = value


async def _ready() -> bool:
    scouts()
    return True


app = create_app("scouts", ready=_ready)


@app.post("/scout", response_model=ScoutResponse)
async def post_scout(request: ScoutRequest) -> ScoutResponse:
    """With a query: keyword search on the sources that can search. Without: a bounded bulk collection."""
    runner = scouts()
    query = (request.query or "").strip() or None
    sources = request.sources or (list(runner.cfg.on_demand_sources) if query else list(ALL_SOURCES))
    summary = await runner.run(
        sources,
        months=request.months,
        pages_total=request.max_pages or runner.cfg.on_demand_max_pages,
        query=query,
        run_id=request.run_id,
        parent_step=request.parent_step,
        on_demand=True,
    )
    return ScoutResponse(**summary.public())
