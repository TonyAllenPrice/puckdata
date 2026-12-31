"""Season helpers shared across league providers."""

from __future__ import annotations

import datetime as dt


def season_id(season: int | None = None) -> str:
    """Convert a season start year (e.g. 2025) to an NHL-style season id (20252026)."""
    if season is None:
        season = current_season_start()
    return f"{season}{season + 1}"


def current_season_start() -> int:
    """Start year of the current hockey season (seasons begin in September)."""
    today = dt.date.today()
    return today.year if today.month >= 9 else today.year - 1
