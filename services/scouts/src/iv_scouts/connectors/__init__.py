"""One small class per source. Each yields RawItems and reaches the web only through the tool layer."""

from __future__ import annotations

from .base import Connector, month_windows
from .github import GitHubConnector
from .hn import HNConnector
from .producthunt import ProductHuntConnector
from .yc import YCConnector

CONNECTORS: dict[str, type[Connector]] = {
    "hn": HNConnector,
    "github": GitHubConnector,
    "yc": YCConnector,
    "producthunt": ProductHuntConnector,
}

__all__ = [
    "CONNECTORS", "Connector", "GitHubConnector", "HNConnector", "ProductHuntConnector", "YCConnector", "month_windows",
]
