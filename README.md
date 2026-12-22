# vibe-context-mcp

Shared project memory for coding agents, stored per git branch and served over MCP.

**Status:** storage (Phase 1) and search (Phase 2) work. The MCP server, API key checks and deployment are not
built yet. Plan: `.project/plans/vibe-context-mcp.md`.

## Development

Needs [uv](https://docs.astral.sh/uv/) and a running Docker (tests start a throwaway Postgres and Qdrant).

```bash
uv sync
make gates   # lint, format, types, layer rules
make test    # all tests, coverage must stay at 90% or more
make eval    # search quality with the real model, about a minute; needs the private sample memory
```

Apply migrations to a database (settings are listed in `.env.example`):

```bash
DATABASE_URL=postgresql+asyncpg://... uv run alembic upgrade head
```

Run the worker that keeps the search index up to date (downloads the embedding model on first use):

```bash
uv run python -m app.worker
```

## Layout

Each layer imports only the layers to its right; `make gates` enforces this.

`api | worker` → `integrations` → `services` → `db` → `schemas` → `models` → `utils` → `core`

`api` is added in Phase 3. `integrations` implements the ports in `app/services/ports.py`. Services use repositories through a
unit of work (`app/db/uow.py`), raise errors from `app/core/errors.py`, and know nothing about HTTP or MCP.

How branches, sections and revisions work: [docs/memory-model.md](docs/memory-model.md). How search and
indexing work: [docs/search.md](docs/search.md).
