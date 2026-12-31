# AGENTS.md

Instructions for AI coding agents working on puckdata.

## What this project is

`puckdata` is a **Python library** (not a service, not a web API) for gathering
hockey statistics across multiple leagues. It wraps free public data feeds,
normalizes responses into typed dataclasses, caches everything locally in
SQLite, and is designed to power downstream data projects.

There is no server component. The public surface is the flat function API in
`src/puckdata/__init__.py` (`pd.teams()`, `pd.games()`, `pd.sync()`, ...).

## League priorities

1. **NHL** and **PWHL** — priority leagues, implement first.
2. **AHL** (and similar HockeyTech-fed leagues) — after PWHL proves the pattern.
3. **KHL / NCAA** — only if a free, reliable data source exists.

## Architecture

```
src/puckdata/
├── config.py          # Settings dataclass + global configure()/settings()
├── core/
│   ├── http.py        # HttpClient: httpx + rate limiting + retries
│   ├── cache.py       # SQLite cache, TTLs, offline mode
│   ├── models.py      # Canonical dataclasses + ModelList
│   └── errors.py
├── nhl/client.py      # NHL provider (api-web.nhle.com + api.nhle.com/stats)
└── pwhl/              # PWHL provider (HockeyTech + Firebase) — planned
```

- League clients live under `src/puckdata/<league>/` and share the core
  machinery (`HttpClient`, `Cache`, `ModelList`).
- Provider-specific quirks stay inside the league client; the top-level API
  only exposes canonical models.
- Raw upstream payloads are preserved on every model in `.raw` — normalization
  can evolve without refetching.

## Hard constraints

- **Dependencies**: `httpx` is the only required runtime dependency. pandas
  (and later polars) support is optional via extras (`pip install
  puckdata[dataframe]`). Do not add dependencies without strong justification.
- **Data sources**: free public APIs only. Prefer official/league feeds.
  Avoid web scraping when an API exists. Unofficial endpoints (NHL api-web,
  HockeyTech) must be treated respectfully: identifying User-Agent,
  conservative request rates, honor `Retry-After`, exponential backoff.
- **Caching**: cache as much as possible locally. Completed/historical data is
  cached permanently; live data gets short TTLs. Bulk season download
  (`sync`) is a first-class feature — always route fetches through the cache.
- **Rate limits**: per-resource minimum intervals (`rate_limits` setting,
  `DEFAULT_MIN_INTERVAL` per provider). Never remove throttling; make it
  tuneable instead.
- **No network in tests**: all tests must run against recorded fixtures in
  `tests/fixtures/` via `httpx.MockTransport`. See `tests/conftest.py`.
- **Branching**: main branch is protected. All changes are commited to agent-named branches 
  and go through PRs with at least one human approval. CI runs tests and linters.

## Conventions

- **Docstrings**: full docstrings are the default expectation — usability is a
  first-class feature. Every public function/method gets a docstring covering
  parameters, return type, and behavior (caching, defaults, league support).
  Private helpers get one-line docstrings where the name isn't self-evident.
- **Return types**: functions return `ModelList` (a `list` subclass) of
  dataclasses. `ModelList.to_dataframe()` converts to pandas when the
  `dataframe` extra is installed. Keep the module-level `to_dataframe()` too.
- **Configuration**: user configuration is the default posture. Everything is
  overridable via `pd.configure(...)`; cache defaults to `~/.cache/puckdata`
  (or `$PUCKDATA_CACHE_DIR`). Settings are mutated in place so existing
  clients see changes.
- **Modes**: `offline=True` serves stale cache and raises `OfflineCacheMiss`
  on misses; `use_cache=False` is pure live mode (no disk reads/writes).
- **Models**: dataclasses in `core/models.py`. Normalize only stats that are
  genuinely equivalent across leagues; keep provider-specific fields in `.raw`
  rather than forcing false equivalence.
- **Seasons**: NHL-style season ids are `YYYYYYYY` (e.g. `20262027` for
  2026-27). `season` params take the start year (e.g. `2026`).
- **Errors**: raise from `core/errors.py` (`FetchError`, `OfflineCacheMiss`,
  `NotImplementedLeague`). Unimplemented leagues raise `NotImplementedError`
  at the top level.
- **Provider keys**: undocumented API keys/client codes (e.g. HockeyTech)
  belong in provider config/constants, never scattered through call sites.

## MoneyPuck (NHL advanced metrics)

MoneyPuck is a **separate optional provider** with different terms
(non-commercial use, attribution required). It must never be a hard
dependency of core NHL endpoints; expose it behind its own functions.

## Development

```bash
python -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/python -m pytest      # must pass with zero network access
.venv/bin/ruff check src tests  # lint
.venv/bin/ruff format src tests # format
```

- Add fixtures to `tests/fixtures/` (trimmed real responses) and route them in
  `tests/conftest.py` for any new endpoint.
- Keep code compact, idiomatic, and typed (`from __future__ import annotations`).
- Do not add comments unless needed; match existing style.
