# vibe-context-mcp

Shared project memory for coding agents, stored per git branch and served over MCP.

**Status:** the storage core works (Phase 1). Search, the MCP server, API key checks and deployment are not
built yet. Plan: `.project/plans/vibe-context-mcp.md`.

## Development

Needs [uv](https://docs.astral.sh/uv/) and a running Docker (tests start a throwaway Postgres).

```bash
uv sync
make gates   # lint, format, types, layer rules
make test    # all tests, coverage must stay at 90% or more
```

Apply migrations to a database (settings are listed in `.env.example`):

```bash
DATABASE_URL=postgresql+asyncpg://... uv run alembic upgrade head
```

## Layout

Each layer imports only the layers to its right; `make gates` enforces this.

`api | worker` → `integrations` → `services` → `db` → `schemas` → `models` → `utils` → `core`

`api`, `worker` and `integrations` are added with the phases that need them. Services use repositories through a
unit of work (`app/db/uow.py`), raise errors from `app/core/errors.py`, and know nothing about HTTP or MCP.

How branches, sections and revisions work: [docs/memory-model.md](docs/memory-model.md).
