"""Test fixtures: recorded API responses replayed via httpx.MockTransport.

No test in this suite may make a real network call. The ``nhl_client``
fixture builds an NHLClient whose HTTP layer serves trimmed JSON fixtures
from ``tests/fixtures/`` and records every request path in ``calls`` so
tests can assert cache hits avoid refetching.
"""

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from puckdata.config import Settings
from puckdata.core.cache import Cache
from puckdata.core.http import HttpClient
from puckdata.nhl.client import STATS_BASE, WEB_BASE, NHLClient

FIXTURES = Path(__file__).parent / "fixtures"


def _load(name: str) -> Any:
    return json.loads((FIXTURES / f"{name}.json").read_text())


def _route(path: str) -> tuple[int, Any]:
    """Map a request path to a fixture. Returns (status, body)."""
    if path.startswith("/v1/"):
        if "/gamecenter/" in path and path.endswith("/boxscore"):
            return 200, _load("boxscore")
        if "/gamecenter/" in path and path.endswith("/play-by-play"):
            return 200, _load("play-by-play")
        if "/player/" in path and "/game-log/" in path:
            return 200, _load("game-log")
        if path.startswith("/v1/standings/"):
            return 200, _load("standings")
        if path.startswith("/v1/score/"):
            return 200, _load("score")
        if path.startswith("/v1/club-schedule-season/"):
            return 200, _load("club-schedule-season")
        if path.startswith("/v1/roster/"):
            return 200, _load("roster")
    elif path.startswith("/stats/rest/en/"):
        if path.endswith("/skater/summary"):
            return 200, _load("skater-summary")
        if path.endswith("/goalie/summary"):
            return 200, _load("goalie-summary")
        if path.endswith("/team"):
            return 200, _load("team")
    return 404, {"message": f"no fixture for {path}"}


@pytest.fixture
def nhl(tmp_path):
    """(NHLClient, calls) backed entirely by fixture data."""
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        status, body = _route(request.url.path)
        return httpx.Response(status, json=body)

    settings = Settings(cache_dir=tmp_path, min_request_interval=0, retries=0)
    transport = httpx.MockTransport(handler)
    client = NHLClient(
        settings=settings,
        cache=Cache(settings),
        web=HttpClient(
            WEB_BASE, settings, client=httpx.Client(transport=transport, base_url=WEB_BASE)
        ),
        stats=HttpClient(
            STATS_BASE,
            settings,
            client=httpx.Client(transport=transport, base_url=STATS_BASE),
        ),
    )
    return client, calls
