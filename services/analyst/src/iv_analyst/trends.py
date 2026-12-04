"""Monthly series per niche, the trend slope and its label."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Sequence
from datetime import date
from typing import Literal

from ivcommon.schemas import NichePoint

from .config import AnalystConfig

TrendLabel = Literal["rising", "flat", "saturated"]


def month_key(day: date) -> str:
    return f"{day.year:04d}-{day.month:02d}"


def shift_month(month: str, delta: int) -> str:
    year, number = int(month[:4]), int(month[5:7])
    index = year * 12 + (number - 1) + delta
    return f"{index // 12:04d}-{index % 12 + 1:02d}"


def month_range(start: str, end: str) -> list[str]:
    months: list[str] = []
    current = start
    while current <= end:
        months.append(current)
        current = shift_month(current, 1)
    return months


def build_series(launch_dates: Iterable[date], mention_dates: Iterable[date], end_month: str) -> list[NichePoint]:
    """One point per month from the niche's first card to `end_month`, with empty months as zeros."""
    launches = Counter(month_key(day) for day in launch_dates)
    mentions = Counter(month_key(day) for day in mention_dates)
    months = sorted({*launches, *mentions})
    if not months:
        return []
    return [
        NichePoint(month=month, launches=launches.get(month, 0), mentions=mentions.get(month, 0))
        for month in month_range(months[0], max(end_month, months[-1]))
    ]


def window_launches(series: Sequence[NichePoint], end_month: str, months: int) -> list[int]:
    """Launches in the `months` months that end at `end_month`. Months outside the series count as zero."""
    by_month = {point.month: point.launches for point in series}
    return [by_month.get(shift_month(end_month, -offset), 0) for offset in range(months - 1, -1, -1)]


def slope(values: Sequence[float]) -> float:
    """Least-squares slope of the values against 0, 1, 2, ..."""
    n = len(values)
    if n < 2:
        return 0.0
    mean_x = (n - 1) / 2
    mean_y = sum(values) / n
    covariance = sum((x - mean_x) * (y - mean_y) for x, y in enumerate(values))
    variance = sum((x - mean_x) ** 2 for x in range(n))
    return covariance / variance


def normalised_slope(values: Sequence[float]) -> float:
    """Slope divided by the mean, so niches of different sizes are comparable. 0.05 means +5% of the mean per month."""
    mean = sum(values) / len(values) if values else 0.0
    return slope(values) / mean if mean > 0 else 0.0


def trend_label(trend_slope: float, launches_in_window: int, size: int, mean_size: float, cfg: AnalystConfig) -> TrendLabel:
    if trend_slope >= cfg.rising_min_slope and launches_in_window >= cfg.rising_min_launches:
        return "rising"
    large = size >= max(cfg.saturated_min_size, cfg.saturated_size_factor * mean_size)
    if large and trend_slope <= cfg.saturated_max_slope:
        return "saturated"
    return "flat"
